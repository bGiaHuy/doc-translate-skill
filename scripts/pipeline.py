"""Ingestion pipeline: deduplication, LibreOffice conversion, PDF merge, PNG render."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import statistics
import subprocess
import tempfile
from collections import Counter
from pathlib import Path
from typing import Iterable

import pymupdf

SUPPORTED_EXTS = {".pdf", ".ppt", ".pptx", ".docx"}
CONVERT_EXTS = {".ppt", ".pptx", ".docx"}

_FONT_PREFERENCES = {
    "serif": (
        "Liberation Serif",
        "Noto Serif",
        "TeX Gyre Termes",
        "DejaVu Serif",
        "Times New Roman",
        "Georgia",
    ),
    "sans-serif": (
        "Liberation Sans",
        "Noto Sans",
        "DejaVu Sans",
        "Segoe UI",
        "Arial",
        "Helvetica",
    ),
    "monospace": (
        "DejaVu Sans Mono",
        "Noto Sans Mono",
        "Liberation Mono",
        "Consolas",
        "Courier New",
    ),
}


def detect_system_fonts() -> dict[str, str]:
    """Detect installed Vietnamese-capable fonts per family across Linux, macOS, and Windows."""
    available: set[str] = set()
    fc_list = shutil.which("fc-list")
    if fc_list:
        try:
            res = subprocess.run(
                [fc_list, ":", "family"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=10,
            )
            if res.returncode == 0:
                for line in res.stdout.splitlines():
                    for part in line.split(","):
                        name = part.strip()
                        if name:
                            available.add(name.lower())
        except Exception:
            pass

    resolved: dict[str, str] = {}
    for family, prefs in _FONT_PREFERENCES.items():
        chosen = prefs[0]
        if available:
            for cand in prefs:
                if cand.lower() in available:
                    chosen = cand
                    break
        resolved[family] = chosen
    return resolved


def _percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    k = (len(s) - 1) * p
    f = int(k)
    c = min(f + 1, len(s) - 1)
    if f == c:
        return s[f]
    return s[f] + (s[c] - s[f]) * (k - f)

_MONO_HINTS = ("mono", "courier", "consolas", "menlo", "inconsolata", "code", "cmtt")
_SANS_HINTS = (
    "sans",
    "arial",
    "helvetica",
    "calibri",
    "segoe",
    "roboto",
    "lato",
    "inter",
    "verdana",
    "tahoma",
    "trebuchet",
    "gothic",
    "futura",
    "avenir",
    "gill",
    "cmss",
    "nimbusans",
    "nimbussans",
    "liberation sans",
    "dejavusans",
    "notosans",
)
_SERIF_HINTS = (
    "serif",
    "times",
    "garamond",
    "palatino",
    "cambria",
    "georgia",
    "libertine",
    "charter",
    "minion",
    "baskerville",
    "bookman",
    "century",
    "cmr",
    "lmroman",
    "nimbusrom",
    "c059",
    "termes",
    "pagella",
)


def _clean_font_name(raw_name: str) -> str:
    if "+" in raw_name:
        prefix, rest = raw_name.split("+", 1)
        if len(prefix) == 6 and prefix.isalpha() and prefix.isupper():
            return rest
    return raw_name


def _classify_font_family(font_name: str) -> str:
    low = font_name.lower()
    if any(h in low for h in _MONO_HINTS):
        return "monospace"
    if any(h in low for h in _SANS_HINTS):
        return "sans-serif"
    if any(h in low for h in _SERIF_HINTS):
        return "serif"
    return "unknown"


def _int_color_to_hex(color_int: int) -> str:
    r = (color_int >> 16) & 0xFF
    g = (color_int >> 8) & 0xFF
    b = color_int & 0xFF
    return f"#{r:02X}{g:02X}{b:02X}"


def _rgb_tuple_to_hex(rgb: tuple[float, ...] | list[float] | None) -> str | None:
    if not rgb or len(rgb) < 3:
        return None
    r = max(0, min(255, int(round(rgb[0] * 255))))
    g = max(0, min(255, int(round(rgb[1] * 255))))
    b = max(0, min(255, int(round(rgb[2] * 255))))
    return f"#{r:02X}{g:02X}{b:02X}"


def _is_neutral_hex(hex_color: str) -> bool:
    r = int(hex_color[1:3], 16)
    g = int(hex_color[3:5], 16)
    b = int(hex_color[5:7], 16)
    return max(r, g, b) - min(r, g, b) <= 18


def _guess_page_size(width_pt: float, height_pt: float) -> tuple[str, str]:
    ratio = width_pt / height_pt if height_pt else 0.0
    if abs(width_pt - 595.3) <= 14 and abs(height_pt - 841.9) <= 14:
        return "a4", "a4paper"
    if abs(width_pt - 841.9) <= 14 and abs(height_pt - 595.3) <= 14:
        return "a4-landscape", "a4paper,landscape"
    if abs(width_pt - 612.0) <= 14 and abs(height_pt - 792.0) <= 14:
        return "letter", "letterpaper"
    if abs(width_pt - 792.0) <= 14 and abs(height_pt - 612.0) <= 14:
        return "letter-landscape", "letterpaper,landscape"
    if width_pt > height_pt:
        if abs(ratio - (16.0 / 9.0)) <= 0.04:
            return "16:9", "aspectratio=169"
        if abs(ratio - (16.0 / 10.0)) <= 0.04:
            return "16:10", "aspectratio=1610"
        if abs(ratio - (4.0 / 3.0)) <= 0.04:
            return "4:3", "aspectratio=43"
    return "custom", f"paperwidth={width_pt:.1f}pt,paperheight={height_pt:.1f}pt"


def inspect_pdf_style(pdf_path: Path, sample_pages: int = 8) -> dict:
    """Extract page geometry, typography, color palette, and column layout from a source PDF."""
    pdf_path = Path(pdf_path).resolve()
    if not pdf_path.exists():
        raise FileNotFoundError(f"PDF not found: {pdf_path}")

    font_chars: Counter[str] = Counter()
    size_chars: Counter[float] = Counter()
    text_color_chars: Counter[str] = Counter()
    accent_fill_counts: Counter[str] = Counter()
    bg_candidates: Counter[str] = Counter()
    two_col_votes = 0
    sampled_indices: list[int] = []
    left_edges: list[float] = []
    right_edges: list[float] = []
    top_edges: list[float] = []
    bottom_edges: list[float] = []
    col_gaps: list[float] = []
    line_spacings: list[float] = []
    pages_with_images = 0
    sampled_char_counts: list[int] = []

    with pymupdf.open(pdf_path) as doc:
        total_pages = len(doc)
        if total_pages == 0:
            return {"ok": False, "error": "PDF has 0 pages"}

        rect0 = doc[0].rect
        width_pt = round(rect0.width, 1)
        height_pt = round(rect0.height, 1)
        ratio = round(width_pt / height_pt, 3) if height_pt else 0.0
        orientation = (
            "landscape"
            if width_pt > height_pt * 1.05
            else ("portrait" if height_pt > width_pt * 1.05 else "square")
        )
        size_guess, latex_paper = _guess_page_size(width_pt, height_pt)

        if total_pages <= sample_pages:
            sampled_indices = list(range(total_pages))
        else:
            step = max(1, (total_pages - 1) // max(1, sample_pages - 1))
            sampled_indices = sorted(
                set([0, 1, total_pages - 1] + list(range(0, total_pages, step)))
            )[:sample_pages]

        for p_idx in sampled_indices:
            page = doc[p_idx]
            pw, ph = page.rect.width, page.rect.height
            page_area = max(1.0, pw * ph)
            if page.get_images():
                pages_with_images += 1

            left_blocks = 0
            right_blocks = 0
            left_col_x1s: list[float] = []
            right_col_x0s: list[float] = []
            page_chars = 0
            text_dict = page.get_text("dict")
            for block in text_dict.get("blocks", []):
                if block.get("type") != 0:
                    continue
                bbox = block.get("bbox", (0, 0, 0, 0))
                x0, y0, x1, y1 = float(bbox[0]), float(bbox[1]), float(bbox[2]), float(bbox[3])
                bw = x1 - x0
                bh = y1 - y0
                # Skip vertical margin stamps (e.g. rotated arXiv ID along the left edge)
                is_vertical_stamp = bh > bw * 2.5 and (x1 < pw * 0.12 or x0 > pw * 0.88)

                block_lines = block.get("lines", [])
                prev_y0: float | None = None
                block_char_count = 0
                for line in block_lines:
                    l_dir = line.get("dir", (1.0, 0.0))
                    is_horiz = abs(float(l_dir[0])) >= abs(float(l_dir[1]))
                    lb = line.get("bbox", (0, 0, 0, 0))
                    if is_horiz and not is_vertical_stamp:
                        ly0 = float(lb[1])
                        if prev_y0 is not None:
                            dy = ly0 - prev_y0
                            if 6.0 <= dy <= 36.0:
                                line_spacings.append(dy)
                        prev_y0 = ly0
                    for span in line.get("spans", []):
                        txt = span.get("text", "").strip()
                        if not txt:
                            continue
                        n_chars = len(txt)
                        page_chars += n_chars
                        block_char_count += n_chars
                        if not is_vertical_stamp:
                            fname = _clean_font_name(str(span.get("font", "")))
                            fsize = round(float(span.get("size", 0.0)), 1)
                            fcolor = _int_color_to_hex(int(span.get("color", 0)))
                            font_chars[fname] += n_chars
                            size_chars[fsize] += n_chars
                            text_color_chars[fcolor] += n_chars

                if not is_vertical_stamp and block_char_count >= 15 and bw > 20:
                    if x0 >= 0 and x1 <= pw:
                        left_edges.append(x0)
                        right_edges.append(pw - x1)
                    if y0 >= 0 and y1 <= ph:
                        top_edges.append(y0)
                        bottom_edges.append(ph - y1)
                    if bw < pw * 0.48:
                        if x1 <= pw * 0.53:
                            left_blocks += 1
                            left_col_x1s.append(x1)
                        elif x0 >= pw * 0.47:
                            right_blocks += 1
                            right_col_x0s.append(x0)

            sampled_char_counts.append(page_chars)
            if left_blocks >= 2 and right_blocks >= 2:
                two_col_votes += 1
                if left_col_x1s and right_col_x0s:
                    gap = _percentile(right_col_x0s, 0.15) - _percentile(left_col_x1s, 0.85)
                    if 8.0 <= gap <= 54.0:
                        col_gaps.append(gap)

            for d in page.get_drawings():
                d_rect = d.get("rect")
                fill_hex = _rgb_tuple_to_hex(d.get("fill"))
                stroke_hex = _rgb_tuple_to_hex(d.get("color"))
                if d_rect is not None and fill_hex:
                    area = max(0.0, d_rect.width * d_rect.height)
                    if area >= page_area * 0.85:
                        bg_candidates[fill_hex] += 1
                    elif fill_hex not in ("#FFFFFF", "#000000") and not _is_neutral_hex(fill_hex):
                        accent_fill_counts[fill_hex] += 1
                if stroke_hex and stroke_hex not in ("#FFFFFF", "#000000") and not _is_neutral_hex(stroke_hex):
                    accent_fill_counts[stroke_hex] += 1

    total_chars = max(1, sum(font_chars.values()))
    top_fonts = [
        {
            "font": f,
            "family": _classify_font_family(f),
            "chars": c,
            "share": round(c / total_chars, 3),
        }
        for f, c in font_chars.most_common(8)
    ]
    dominant_font = top_fonts[0]["font"] if top_fonts else ""
    dominant_family = top_fonts[0]["family"] if top_fonts else "unknown"
    body_size = size_chars.most_common(1)[0][0] if size_chars else 11.0
    heading_sizes = sorted(
        {s for s, _ in size_chars.most_common(12) if s >= body_size + 1.5},
        reverse=True,
    )[:5]

    body_text_color = text_color_chars.most_common(1)[0][0] if text_color_chars else "#000000"
    accent_text_colors = [
        c for c, _ in text_color_chars.most_common(10)
        if c != body_text_color and c != "#FFFFFF" and not _is_neutral_hex(c)
    ][:5]
    background_color = bg_candidates.most_common(1)[0][0] if bg_candidates else "#FFFFFF"
    accent_fill_colors = [c for c, _ in accent_fill_counts.most_common(6)]

    layout_columns = 2 if two_col_votes >= max(1, len(sampled_indices) // 2) else 1
    installed_fonts = detect_system_fonts()
    vi_font_suggestion = (
        installed_fonts["serif"]
        if dominant_family == "serif"
        else (installed_fonts["monospace"] if dominant_family == "monospace" else installed_fonts["sans-serif"])
    )

    def _clamp(val: float, lo: float, hi: float, default: float) -> float:
        if val <= 0:
            return default
        return round(max(lo, min(hi, val)), 1)

    margin_left = _clamp(_percentile(left_edges, 0.05), 18.0, width_pt * 0.3, 54.0)
    margin_right = _clamp(_percentile(right_edges, 0.05), 18.0, width_pt * 0.3, 54.0)
    margin_top = _clamp(_percentile(top_edges, 0.05), 18.0, height_pt * 0.3, 54.0)
    margin_bottom = _clamp(_percentile(bottom_edges, 0.05), 18.0, height_pt * 0.3, 54.0)
    columnsep_pt = round(statistics.median(col_gaps), 1) if col_gaps else (24.0 if layout_columns == 2 else 0.0)

    valid_spacings = [dy for dy in line_spacings if body_size * 0.9 <= dy <= body_size * 1.9]
    line_height_pt = round(statistics.median(valid_spacings), 1) if valid_spacings else round(body_size * 1.2, 1)
    leading_ratio = round(line_height_pt / max(1.0, body_size), 2)

    avg_chars = sum(sampled_char_counts) / max(1, len(sampled_char_counts))
    is_scanned = avg_chars < 30.0 and pages_with_images >= max(1, len(sampled_indices) // 2)

    return {
        "ok": True,
        "source_pdf": str(pdf_path),
        "sampled_pages": [i + 1 for i in sampled_indices],
        "is_scanned": is_scanned,
        "geometry": {
            "width_pt": width_pt,
            "height_pt": height_pt,
            "ratio": ratio,
            "orientation": orientation,
            "page_size_guess": size_guess,
            "latex_paper_option": latex_paper,
            "layout_columns": layout_columns,
            "margin_left_pt": margin_left,
            "margin_right_pt": margin_right,
            "margin_top_pt": margin_top,
            "margin_bottom_pt": margin_bottom,
            "columnsep_pt": columnsep_pt,
        },
        "typography": {
            "dominant_font": dominant_font,
            "dominant_family": dominant_family,
            "body_font_size_pt": body_size,
            "line_height_pt": line_height_pt,
            "leading_ratio": leading_ratio,
            "heading_font_sizes_pt": heading_sizes,
            "vietnamese_font_suggestion": vi_font_suggestion,
            "installed_fonts": installed_fonts,
            "top_fonts": top_fonts,
        },
        "palette": {
            "background": background_color,
            "body_text": body_text_color,
            "accent_text": accent_text_colors,
            "accent_fills": accent_fill_colors,
        },
    }


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def natural_sort_key(text: str) -> list[int | str]:
    parts = re.split(r"(\d+)", text.lower())
    return [int(p) if p.isdigit() else p for p in parts]


def find_soffice() -> str | None:
    for name in ("soffice", "soffice.com", "libreoffice"):
        found = shutil.which(name)
        if found:
            return found
    win_candidates = [
        r"C:\Program Files\LibreOffice\program\soffice.com",
        r"C:\Program Files\LibreOffice\program\soffice.exe",
        r"C:\Program Files (x86)\LibreOffice\program\soffice.com",
    ]
    for cand in win_candidates:
        if os.path.exists(cand):
            return cand
    return None


def convert_to_pdf(
    src: Path,
    out_dir: Path,
    soffice_path: str | None = None,
    timeout: int = 180,
) -> Path:
    src = Path(src).resolve()
    out_dir = Path(out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    if src.suffix.lower() == ".pdf":
        target = out_dir / src.name
        if src != target:
            shutil.copy2(src, target)
        return target

    soffice = soffice_path or find_soffice()
    if not soffice:
        raise RuntimeError(
            "LibreOffice (soffice) not found. Install LibreOffice to convert "
            f"{src.suffix} files to PDF."
        )

    with tempfile.TemporaryDirectory(prefix="lo_profile_") as tmp_prof:
        profile_uri = Path(tmp_prof).resolve().as_uri()
        cmd = [
            soffice,
            "--headless",
            f"-env:UserInstallation={profile_uri}",
            "--convert-to",
            "pdf",
            "--outdir",
            str(out_dir),
            str(src),
        ]
        res = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
        expected = out_dir / f"{src.stem}.pdf"
        if res.returncode != 0 or not expected.exists():
            raise RuntimeError(
                f"LibreOffice conversion failed for {src.name} "
                f"(exit={res.returncode}): {res.stderr.strip() or res.stdout.strip()}"
            )
        return expected


def collect_source_files(inputs: Iterable[Path], recursive: bool = False) -> list[Path]:
    found: list[Path] = []
    for raw in inputs:
        p = Path(raw).resolve()
        if not p.exists():
            raise FileNotFoundError(f"Input path does not exist: {p}")
        if p.is_file():
            if p.suffix.lower() in SUPPORTED_EXTS:
                found.append(p)
        elif p.is_dir():
            it = p.rglob("*") if recursive else p.iterdir()
            for child in it:
                if child.is_file() and child.suffix.lower() in SUPPORTED_EXTS:
                    found.append(child.resolve())
    return sorted(set(found), key=lambda x: natural_sort_key(x.name))


def deduplicate_files(files: list[Path]) -> tuple[list[Path], list[dict]]:
    seen: dict[str, Path] = {}
    unique: list[Path] = []
    skipped: list[dict] = []
    for path in files:
        digest = sha256_file(path)
        if digest in seen:
            skipped.append(
                {
                    "file": str(path),
                    "duplicate_of": str(seen[digest]),
                    "sha256": digest[:12],
                }
            )
        else:
            seen[digest] = path
            unique.append(path)
    return unique, skipped


def merge_pdfs(pdf_paths: list[tuple[str, Path]], out_pdf: Path) -> dict:
    out_pdf = Path(out_pdf).resolve()
    out_pdf.parent.mkdir(parents=True, exist_ok=True)
    merged = pymupdf.open()
    toc: list[list] = []
    current_page = 1
    decks_info: list[dict] = []

    for title, pdf_path in pdf_paths:
        with pymupdf.open(pdf_path) as doc:
            page_count = len(doc)
            merged.insert_pdf(doc)
            toc.append([1, title, current_page])
            decks_info.append(
                {
                    "title": title,
                    "source_pdf": str(pdf_path),
                    "start_page": current_page,
                    "end_page": current_page + page_count - 1,
                    "pages": page_count,
                }
            )
            current_page += page_count

    merged.set_toc(toc)
    merged.save(out_pdf, garbage=3, deflate=True)
    total_pages = len(merged)
    merged.close()
    return {
        "output": str(out_pdf),
        "pages": total_pages,
        "decks": decks_info,
        "toc_count": len(toc),
    }


def crop_pdf_region(
    pdf_path: Path,
    page_num: int,
    bbox: tuple[float, float, float, float],
    out_path: Path,
    dpi: int = 250,
    normalized: bool | None = None,
) -> dict:
    """Snapshot a region of a PDF page (composite subfigures, vector plots, or diagrams) to crisp PNG."""
    pdf_path = Path(pdf_path).resolve()
    if not pdf_path.exists():
        raise FileNotFoundError(f"PDF not found: {pdf_path}")
    out_path = Path(out_path).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    with pymupdf.open(pdf_path) as doc:
        if page_num < 1 or page_num > len(doc):
            raise ValueError(f"Page {page_num} out of range (1..{len(doc)}).")
        page = doc[page_num - 1]
        pw, ph = page.rect.width, page.rect.height
        x0, y0, x1, y1 = bbox
        is_norm = normalized if normalized is not None else all(0.0 <= v <= 1.0 for v in bbox)
        if is_norm:
            rect = pymupdf.Rect(x0 * pw, y0 * ph, x1 * pw, y1 * ph)
        else:
            rect = pymupdf.Rect(x0, y0, x1, y1)
        rect = rect & page.rect
        if rect.is_empty or rect.width < 2 or rect.height < 2:
            raise ValueError(f"Invalid or empty crop bbox: {bbox}")
        pix = page.get_pixmap(clip=rect, dpi=dpi)
        pix.save(out_path)
        return {
            "ok": True,
            "output": str(out_path),
            "page": page_num,
            "width_px": pix.width,
            "height_px": pix.height,
            "bbox_norm": [
                round(rect.x0 / pw, 4),
                round(rect.y0 / ph, 4),
                round(rect.x1 / pw, 4),
                round(rect.y1 / ph, 4),
            ],
        }


def _cluster_image_rects(
    items: list[tuple[pymupdf.Rect, int, bool]],
    gap_pt: float = 28.0,
) -> list[list[tuple[pymupdf.Rect, int, bool]]]:
    """Group nearby/touching subfigure rectangles on a page into composite figure clusters."""
    if not items:
        return []
    n = len(items)
    visited = [False] * n
    clusters: list[list[tuple[pymupdf.Rect, int, bool]]] = []

    def _near(a: pymupdf.Rect, b: pymupdf.Rect) -> bool:
        expanded = pymupdf.Rect(a.x0 - gap_pt, a.y0 - gap_pt, a.x1 + gap_pt, a.y1 + gap_pt)
        return expanded.intersects(b)

    for i in range(n):
        if visited[i]:
            continue
        queue = [i]
        visited[i] = True
        group: list[tuple[pymupdf.Rect, int, bool]] = []
        while queue:
            cur = queue.pop()
            group.append(items[cur])
            for j in range(n):
                if not visited[j] and _near(items[cur][0], items[j][0]):
                    visited[j] = True
                    queue.append(j)
        clusters.append(group)

    clusters.sort(key=lambda g: (min(r.y0 for r, _, _ in g), min(r.x0 for r, _, _ in g)))
    return clusters


def _extract_page_images(
    doc: pymupdf.Document,
    page: pymupdf.Page,
    images_dir: Path,
    deck_idx: int,
    page_num: int,
    min_img_px: int,
    seen_hashes: dict[str, str],
    snapshot_dpi: int = 250,
) -> tuple[list[str], list[dict]]:
    pw, ph = max(1.0, page.rect.width), max(1.0, page.rect.height)
    smask_map: dict[int, bool] = {}
    for info in page.get_images(full=True):
        smask_map[int(info[0])] = int(info[1]) > 0

    placed: list[tuple[pymupdf.Rect, int, bool]] = []
    for info in page.get_image_info(xrefs=True):
        xref = int(info.get("xref", 0))
        w = int(info.get("width", 0))
        h = int(info.get("height", 0))
        if xref <= 0 or w < min_img_px or h < min_img_px:
            continue
        bbox = info.get("bbox")
        if not bbox:
            continue
        rect = pymupdf.Rect(bbox) & page.rect
        if rect.is_empty or rect.width < 12 or rect.height < 12:
            continue
        placed.append((rect, xref, smask_map.get(xref, False)))

    saved_rels: list[str] = []
    fig_boxes: list[dict] = []

    if placed:
        clusters = _cluster_image_rects(placed, gap_pt=28.0)
        for c_idx, group in enumerate(clusters, start=1):
            union = pymupdf.Rect(
                min(r.x0 for r, _, _ in group),
                min(r.y0 for r, _, _ in group),
                max(r.x1 for r, _, _ in group),
                max(r.y1 for r, _, _ in group),
            )
            is_grouped = len(group) >= 2
            has_smask = any(sm for _, _, sm in group)

            if is_grouped or has_smask:
                # Snapshot composite cluster (or transparent SMask image) directly from the PDF page
                pad = 6.0 if is_grouped else 1.0
                clip = pymupdf.Rect(
                    max(0.0, union.x0 - pad),
                    max(0.0, union.y0 - pad),
                    min(pw, union.x1 + pad),
                    min(ph, union.y1 + pad),
                )
                pix = page.get_pixmap(clip=clip, dpi=snapshot_dpi)
                data = pix.tobytes("png")
                ext = "png"
            else:
                xref = group[0][1]
                base = doc.extract_image(xref)
                if not base:
                    continue
                data = base["image"]
                ext = base.get("ext", "png")

            digest = hashlib.sha256(data).hexdigest()
            if digest in seen_hashes:
                rel = seen_hashes[digest]
            else:
                tag = f"g{c_idx:02d}" if is_grouped else f"{c_idx:02d}"
                fname = f"fig_d{deck_idx:02d}_p{page_num:03d}_{tag}.{ext}"
                out_path = images_dir / fname
                out_path.write_bytes(data)
                rel = f"images/{fname}"
                seen_hashes[digest] = rel

            saved_rels.append(rel)
            fig_boxes.append(
                {
                    "path": rel,
                    "bbox_norm": [
                        round(union.x0 / pw, 4),
                        round(union.y0 / ph, 4),
                        round(union.x1 / pw, 4),
                        round(union.y1 / ph, 4),
                    ],
                    "grouped": is_grouped,
                    "subimages": len(group),
                }
            )
        return saved_rels, fig_boxes

    # Fallback if image_info had no placed rects
    for img_idx, img_info in enumerate(page.get_images(full=True), start=1):
        xref = img_info[0]
        base = doc.extract_image(xref)
        if not base:
            continue
        w = int(base.get("width", 0))
        h = int(base.get("height", 0))
        if w < min_img_px or h < min_img_px:
            continue
        data = base["image"]
        ext = base.get("ext", "png")
        digest = hashlib.sha256(data).hexdigest()
        if digest in seen_hashes:
            rel = seen_hashes[digest]
        else:
            fname = f"fig_d{deck_idx:02d}_p{page_num:03d}_{img_idx:02d}.{ext}"
            out_path = images_dir / fname
            out_path.write_bytes(data)
            rel = f"images/{fname}"
            seen_hashes[digest] = rel
        saved_rels.append(rel)
        fig_boxes.append({"path": rel, "bbox_norm": None, "grouped": False, "subimages": 1})
    return saved_rels, fig_boxes


def ingest_sources(
    inputs: list[Path],
    out_dir: Path,
    merge_pdf: Path | None = None,
    dpi: int = 150,
    batch_size: int = 10,
    extract_images: bool = False,
    min_img_px: int = 80,
    recursive: bool = False,
    soffice_path: str | None = None,
) -> dict:
    if batch_size < 1:
        raise ValueError("batch_size must be >= 1")
    out_dir = Path(out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    converted_dir = out_dir / "converted"
    pages_dir = out_dir / "pages"
    pages_dir.mkdir(parents=True, exist_ok=True)
    images_dir = out_dir / "images"
    if extract_images:
        images_dir.mkdir(parents=True, exist_ok=True)

    raw_files = collect_source_files(inputs, recursive=recursive)
    if not raw_files:
        raise FileNotFoundError(
            f"No supported files ({', '.join(sorted(SUPPORTED_EXTS))}) found."
        )

    unique_files, skipped_dups = deduplicate_files(raw_files)

    pdf_entries: list[tuple[str, Path]] = []
    for src in unique_files:
        if src.suffix.lower() in CONVERT_EXTS:
            pdf_path = convert_to_pdf(src, converted_dir, soffice_path=soffice_path)
        else:
            pdf_path = src
        pdf_entries.append((src.stem, pdf_path))

    merged_target = (
        Path(merge_pdf).resolve() if merge_pdf else out_dir / "original_merged.pdf"
    )
    merge_info = merge_pdfs(pdf_entries, merged_target)

    decks_manifest: list[dict] = []
    batches: list[dict] = []
    seen_img_hashes: dict[str, str] = {}
    total_pages = 0

    for d_idx, ((title, pdf_path), src_file) in enumerate(
        zip(pdf_entries, unique_files), start=1
    ):
        with pymupdf.open(pdf_path) as doc:
            deck_pages: list[dict] = []
            for p_idx in range(len(doc)):
                page_num = p_idx + 1
                page = doc[p_idx]
                png_name = f"d{d_idx:02d}_p{page_num:03d}.png"
                png_path = pages_dir / png_name
                page.get_pixmap(dpi=dpi).save(png_path)

                figs: list[str] = []
                fig_boxes: list[dict] = []
                if extract_images:
                    figs, fig_boxes = _extract_page_images(
                        doc,
                        page,
                        images_dir,
                        d_idx,
                        page_num,
                        min_img_px,
                        seen_img_hashes,
                    )

                deck_pages.append(
                    {
                        "page_num": page_num,
                        "png": f"pages/{png_name}",
                        "png_abs": str(png_path),
                        "figs": figs,
                        "fig_boxes": fig_boxes,
                        "has_visual": bool(figs) or len(page.get_images()) > 0,
                    }
                )
            total_pages += len(deck_pages)
            decks_manifest.append(
                {
                    "deck_index": d_idx,
                    "title": title,
                    "source_file": str(src_file),
                    "pdf_path": str(pdf_path),
                    "page_count": len(deck_pages),
                }
            )
            for b_num, start in enumerate(range(0, len(deck_pages), batch_size), start=1):
                chunk = deck_pages[start : start + batch_size]
                s_start = chunk[0]["page_num"]
                s_end = chunk[-1]["page_num"]
                batches.append(
                    {
                        "id": f"d{d_idx:02d}_b{b_num:02d}",
                        "deck_index": d_idx,
                        "title": title,
                        "page_range": f"{s_start}-{s_end}",
                        "pages": chunk,
                    }
                )

    style_profile = inspect_pdf_style(Path(merge_info["output"]))

    manifest = {
        "summary": {
            "source_files": len(raw_files),
            "unique_decks": len(unique_files),
            "duplicates_skipped": len(skipped_dups),
            "total_pages": total_pages,
            "total_batches": len(batches),
            "extracted_images": len(seen_img_hashes),
            "dpi": dpi,
            "batch_size": batch_size,
            "merged_pdf": merge_info["output"],
            "toc_count": merge_info["toc_count"],
        },
        "style_profile": style_profile,
        "duplicates_skipped": skipped_dups,
        "decks": decks_manifest,
        "batches": batches,
    }

    manifest_path = out_dir / "manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    manifest["manifest_path"] = str(manifest_path)
    return manifest
