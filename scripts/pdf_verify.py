"""PDF verification and PNG rendering utilities using PyMuPDF."""

from __future__ import annotations

import re
from pathlib import Path

import pymupdf

ASPECT_TARGETS = {
    "16:9": (16.0 / 9.0, 0.03),
    "4:3": (4.0 / 3.0, 0.03),
    "a4": (210.0 / 297.0, 0.03),
    "letter": (612.0 / 792.0, 0.03),
}

_FIGURE_COLON_RE = re.compile(
    r"^\s*(?:figure|fig\.?|hình)\s+(\d+)\s*:",
    re.IGNORECASE,
)
_TABLE_COLON_RE = re.compile(
    r"^\s*(?:table|tab\.?|bảng)\s+(\d+)\s*:",
    re.IGNORECASE,
)
_FIGURE_CAPTION_RE = re.compile(
    r"^\s*(?:figure|fig\.?|hình)\s+(\d+)(?:\s*[:.\-–—]|$)",
    re.IGNORECASE,
)
_TABLE_CAPTION_RE = re.compile(
    r"^\s*(?:table|tab\.?|bảng)\s+(\d+)(?:\s*[:.\-–—]|$)",
    re.IGNORECASE,
)
_VI_DIACRITIC_RE = re.compile(
    r"[àáảãạăằắẳẵặâầấẩẫậđèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵ]",
    re.IGNORECASE,
)
_REF_HEADING_RE = re.compile(
    r"^\s*(?:tài\s+liệu\s+tham\s+khảo|references|bibliography)\s*$",
    re.IGNORECASE | re.MULTILINE,
)
_EN_STOPWORDS = frozenset(
    {
        "the",
        "and",
        "of",
        "in",
        "to",
        "for",
        "with",
        "that",
        "this",
        "are",
        "is",
        "we",
        "our",
        "from",
        "by",
        "as",
        "on",
        "be",
        "can",
        "which",
        "these",
        "their",
        "however",
        "results",
        "method",
        "using",
        "also",
        "between",
    }
)


def _check_page_layout_defects(
    page: pymupdf.Page,
    in_references: bool = False,
    check_untranslated: bool = True,
) -> dict:
    """Check a rendered PDF page for margin overflow, text-image overlap, and untranslated English."""
    pw, ph = float(page.rect.width), float(page.rect.height)
    page_area = max(1.0, pw * ph)

    # Collect non-background, non-tiny image rectangles (shrunk slightly to avoid touching captions)
    img_rects: list[pymupdf.Rect] = []
    for info in page.get_image_info(xrefs=True):
        bbox = info.get("bbox")
        if not bbox:
            continue
        r = pymupdf.Rect(bbox) & page.rect
        if r.width < 24.0 or r.height < 24.0:
            continue
        if (r.width * r.height) / page_area >= 0.80:
            continue
        shrunk = pymupdf.Rect(r.x0 + 3.0, r.y0 + 3.0, r.x1 - 3.0, r.y1 - 3.0)
        if not shrunk.is_empty:
            img_rects.append(shrunk)

    overflow_count = 0
    overlap_count = 0
    untranslated_snippets: list[str] = []
    found_ref_heading = in_references

    text_dict = page.get_text("dict")
    for block in text_dict.get("blocks", []):
        if block.get("type") != 0:
            continue
        block_lines = block.get("lines", [])
        block_texts: list[str] = []
        for line in block_lines:
            line_text = "".join(str(s.get("text", "")) for s in line.get("spans", [])).strip()
            if not line_text:
                continue
            block_texts.append(line_text)
            lb = line.get("bbox", (0, 0, 0, 0))
            lr = pymupdf.Rect(lb)
            # Margin/edge overflow check
            if lr.x0 < 2.0 or lr.x1 > pw - 2.0 or lr.y0 < 2.0 or lr.y1 > ph - 2.0:
                overflow_count += 1
            # Text overlapping embedded image check
            if img_rects and len(line_text) >= 4:
                l_area = max(1.0, lr.width * lr.height)
                for ir in img_rects:
                    inter = lr & ir
                    if not inter.is_empty and (inter.width * inter.height) / l_area >= 0.30:
                        overlap_count += 1
                        break

        full_block = " ".join(block_texts).strip()
        if not full_block:
            continue
        if _REF_HEADING_RE.match(full_block):
            found_ref_heading = True
            continue

        if check_untranslated and not found_ref_heading:
            # Strip URLs before checking English stopwords
            no_url = re.sub(r"https?://\S+|www\.\S+", " ", full_block)
            words = re.findall(r"[A-Za-zÀ-ỹ]+", no_url)
            if len(words) >= 18 and not _VI_DIACRITIC_RE.search(no_url):
                stop_hits = sum(1 for w in words if w.lower() in _EN_STOPWORDS)
                if stop_hits >= 4 and (stop_hits / len(words)) >= 0.14:
                    untranslated_snippets.append(full_block[:90])

    return {
        "overflow_count": overflow_count,
        "overlap_count": overlap_count,
        "untranslated_blocks": untranslated_snippets,
        "in_references": found_ref_heading,
    }


def verify_pdf(
    pdf_path: Path,
    expected_pages: int | None = None,
    aspect_ratio: str = "any",
    min_toc: int = 0,
    check_layout: bool = True,
    check_untranslated: bool = True,
) -> dict:
    pdf_path = Path(pdf_path).resolve()
    if not pdf_path.exists():
        raise FileNotFoundError(f"PDF not found: {pdf_path}")

    with pymupdf.open(pdf_path) as doc:
        pages = len(doc)
        toc_count = len(doc.get_toc())
        width_pt = 0.0
        height_pt = 0.0
        ratio = 0.0
        if pages > 0:
            rect = doc[0].rect
            width_pt = round(rect.width, 1)
            height_pt = round(rect.height, 1)
            ratio = round(rect.width / rect.height, 3) if rect.height else 0.0

        blank_pages: list[int] = []
        overflow_pages: list[int] = []
        overlap_pages: list[int] = []
        untranslated_pages: list[int] = []
        pua_chars = 0
        images = 0
        in_refs = False
        for idx, page in enumerate(doc, start=1):
            text = page.get_text()
            page_imgs = page.get_images()
            images += len(page_imgs)
            if not text.strip() and not page_imgs:
                blank_pages.append(idx)
            pua_chars += sum(1 for ch in text if 0xF000 <= ord(ch) <= 0xF0FF)
            if check_layout or check_untranslated:
                defects = _check_page_layout_defects(
                    page,
                    in_references=in_refs,
                    check_untranslated=check_untranslated,
                )
                in_refs = defects["in_references"]
                if check_layout and defects["overflow_count"] > 0:
                    overflow_pages.append(idx)
                if check_layout and defects["overlap_count"] > 0:
                    overlap_pages.append(idx)
                if check_untranslated and defects["untranslated_blocks"]:
                    untranslated_pages.append(idx)

    failures: list[str] = []
    if expected_pages is not None and pages != expected_pages:
        failures.append(f"Expected {expected_pages} pages, got {pages}.")
    if aspect_ratio != "any":
        if aspect_ratio not in ASPECT_TARGETS:
            raise ValueError(f"Unsupported aspect ratio preset: {aspect_ratio}")
        target, tol = ASPECT_TARGETS[aspect_ratio]
        if abs(ratio - target) > tol:
            failures.append(
                f"Aspect ratio mismatch for {aspect_ratio}: expected ~{target:.3f}, got {ratio:.3f}."
            )
    if toc_count < min_toc:
        failures.append(f"Expected at least {min_toc} TOC entries, got {toc_count}.")
    if blank_pages:
        failures.append(f"Blank pages detected: {blank_pages}")
    if pua_chars > 0:
        failures.append(f"PUA garbled font characters detected: {pua_chars}")
    if overflow_pages:
        failures.append(f"Margin/edge text overflow detected on pages: {overflow_pages}")
    if overlap_pages:
        failures.append(f"Text-on-image overlap detected on pages: {overlap_pages}")
    if untranslated_pages:
        failures.append(f"Untranslated English text detected on pages: {untranslated_pages}")

    return {
        "ok": len(failures) == 0,
        "path": str(pdf_path),
        "pages": pages,
        "width_pt": width_pt,
        "height_pt": height_pt,
        "ratio": ratio,
        "toc_count": toc_count,
        "images": images,
        "blank_pages": blank_pages,
        "overflow_pages": overflow_pages,
        "overlap_pages": overlap_pages,
        "untranslated_pages": untranslated_pages,
        "pua_chars": pua_chars,
        "failures": failures,
    }


def parse_page_spec(spec: str, total_pages: int) -> list[int]:
    if total_pages <= 0:
        return []
    spec = spec.strip().lower()
    if spec == "sample":
        candidates = [
            1,
            2,
            max(1, total_pages // 4),
            max(1, total_pages // 2),
            max(1, (3 * total_pages) // 4),
            total_pages,
        ]
        ordered: list[int] = []
        for c in candidates:
            if 1 <= c <= total_pages and c not in ordered:
                ordered.append(c)
        return ordered
    if spec == "all":
        return list(range(1, total_pages + 1))

    result: list[int] = []
    for part in spec.split(","):
        tok = part.strip()
        if not tok:
            continue
        if "-" in tok and not tok.startswith("-"):
            a_str, b_str = tok.split("-", 1)
            start = int(a_str.strip())
            end = int(b_str.strip())
            step = 1 if end >= start else -1
            for p in range(start, end + step, step):
                if 1 <= p <= total_pages and p not in result:
                    result.append(p)
        else:
            p = int(tok)
            if p < 0:
                p = total_pages + 1 + p
            if 1 <= p <= total_pages and p not in result:
                result.append(p)
    return result


def render_pdf_pages(
    pdf_path: Path,
    out_dir: Path,
    page_spec: str = "sample",
    dpi: int = 150,
    prefix: str = "page",
) -> list[Path]:
    pdf_path = Path(pdf_path).resolve()
    out_dir = Path(out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    saved: list[Path] = []
    with pymupdf.open(pdf_path) as doc:
        indices = parse_page_spec(page_spec, len(doc))
        for page_num in indices:
            out_path = out_dir / f"{prefix}_p{page_num}.png"
            doc[page_num - 1].get_pixmap(dpi=dpi).save(out_path)
            saved.append(out_path)
    return saved


def _extract_caption_numbers(text: str) -> tuple[list[int], list[int]]:
    figs: set[int] = set()
    tabs: set[int] = set()
    for line in text.splitlines():
        m_fig = _FIGURE_CAPTION_RE.match(line)
        if m_fig:
            figs.add(int(m_fig.group(1)))
        m_tab = _TABLE_CAPTION_RE.match(line)
        if m_tab:
            tabs.add(int(m_tab.group(1)))
    return sorted(figs), sorted(tabs)


def _extract_page_caption_numbers(page: pymupdf.Page) -> tuple[list[int], list[int]]:
    """Extract Figure/Table caption numbers from page text blocks, avoiding wrapped inline mentions."""
    figs: set[int] = set()
    tabs: set[int] = set()
    for block in page.get_text("blocks"):
        if len(block) < 7 or block[6] != 0:
            continue
        block_text = (block[4] or "").strip()
        if not block_text:
            continue
        # Check normalized block start first (handles PDFs where 'Figure\n8:' is split across lines).
        flat_start = re.sub(r"\s+", " ", block_text)[:80]
        m_fig0 = _FIGURE_CAPTION_RE.match(flat_start)
        if m_fig0:
            figs.add(int(m_fig0.group(1)))
        m_tab0 = _TABLE_CAPTION_RE.match(flat_start)
        if m_tab0:
            tabs.add(int(m_tab0.group(1)))

        lines = block_text.splitlines()
        for idx, line in enumerate(lines):
            if idx == 0:
                continue
            # Colon-delimited captions (e.g. "Figure 1:", "Hình 1:") are unambiguous on any line.
            m_fig = _FIGURE_COLON_RE.match(line)
            if m_fig:
                figs.add(int(m_fig.group(1)))
            m_tab = _TABLE_COLON_RE.match(line)
            if m_tab:
                tabs.add(int(m_tab.group(1)))
    return sorted(figs), sorted(tabs)


def _count_significant_images(page: pymupdf.Page, min_px: int = 40) -> int:
    seen_xrefs: set[int] = set()
    for info in page.get_images(full=True):
        xref = int(info[0])
        width = int(info[2])
        height = int(info[3])
        if width >= min_px and height >= min_px:
            seen_xrefs.add(xref)
    return len(seen_xrefs)


def _page_metrics(page: pymupdf.Page, min_img_px: int = 40) -> dict:
    text = page.get_text("text") or ""
    non_ws_chars = len(re.sub(r"\s+", "", text))
    figures, tables = _extract_page_caption_numbers(page)
    images = _count_significant_images(page, min_px=min_img_px)
    is_blank = non_ws_chars == 0 and len(page.get_images()) == 0
    return {
        "chars": non_ws_chars,
        "figures": figures,
        "tables": tables,
        "images": images,
        "is_blank": is_blank,
    }


def render_side_by_side_pages(
    source_pdf: Path,
    translated_pdf: Path,
    out_dir: Path,
    page_spec: str = "all",
    dpi: int = 120,
    prefix: str = "compare",
    source_page_indices: list[int] | None = None,
    explicit_pages: list[int] | None = None,
) -> list[Path]:
    """Render side-by-side PNG composites ([Original | Translated]) for visual page-parity verification."""
    source_pdf = Path(source_pdf).resolve()
    translated_pdf = Path(translated_pdf).resolve()
    if not source_pdf.exists():
        raise FileNotFoundError(f"Source PDF not found: {source_pdf}")
    if not translated_pdf.exists():
        raise FileNotFoundError(f"Translated PDF not found: {translated_pdf}")

    out_dir = Path(out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    saved: list[Path] = []

    header_h = 26.0
    gap = 12.0
    margin = 10.0

    with pymupdf.open(source_pdf) as src_doc, pymupdf.open(translated_pdf) as tr_doc:
        src_map = source_page_indices if source_page_indices is not None else list(range(1, len(src_doc) + 1))
        src_total = len(src_map)
        tr_total = len(tr_doc)
        max_pages = max(src_total, tr_total)
        if explicit_pages is not None:
            indices = [p for p in explicit_pages if 1 <= p <= max_pages]
        else:
            indices = parse_page_spec(page_spec, max_pages)

        for page_num in indices:
            has_src = page_num <= src_total
            has_tr = page_num <= tr_total
            src_real_p = src_map[page_num - 1] if has_src else page_num
            if has_src:
                w1, h1 = src_doc[src_real_p - 1].rect.width, src_doc[src_real_p - 1].rect.height
            else:
                w1, h1 = tr_doc[page_num - 1].rect.width, tr_doc[page_num - 1].rect.height
            if has_tr:
                w2, h2 = tr_doc[page_num - 1].rect.width, tr_doc[page_num - 1].rect.height
            else:
                w2, h2 = w1, h1

            page_h = max(h1, h2)
            total_w = margin + w1 + gap + w2 + margin
            total_h = margin + header_h + page_h + margin

            with pymupdf.open() as comp_doc:
                comp_page = comp_doc.new_page(width=total_w, height=total_h)
                comp_page.draw_rect(
                    pymupdf.Rect(0, 0, total_w, total_h),
                    color=None,
                    fill=(0.93, 0.93, 0.93),
                )

                left_rect = pymupdf.Rect(margin, margin + header_h, margin + w1, margin + header_h + h1)
                right_rect = pymupdf.Rect(
                    margin + w1 + gap,
                    margin + header_h,
                    margin + w1 + gap + w2,
                    margin + header_h + h2,
                )

                for rect in (left_rect, right_rect):
                    comp_page.draw_rect(rect, color=(0.72, 0.72, 0.72), fill=(1.0, 1.0, 1.0), width=0.8)

                if has_src:
                    comp_page.show_pdf_page(left_rect, src_doc, src_real_p - 1)
                    left_label = f"ORIGINAL  p.{src_real_p}/{len(src_doc)}"
                else:
                    comp_page.insert_textbox(
                        left_rect,
                        f"\n\nMISSING ORIGINAL PAGE {page_num}",
                        fontsize=16,
                        align=pymupdf.TEXT_ALIGN_CENTER,
                        color=(0.75, 0.1, 0.1),
                    )
                    left_label = f"ORIGINAL  p.{page_num}/{src_total} (MISSING)"

                if has_tr:
                    comp_page.show_pdf_page(right_rect, tr_doc, page_num - 1)
                    right_label = f"TRANSLATED  p.{page_num}/{tr_total}"
                else:
                    comp_page.insert_textbox(
                        right_rect,
                        f"\n\nMISSING TRANSLATED PAGE {page_num}",
                        fontsize=16,
                        align=pymupdf.TEXT_ALIGN_CENTER,
                        color=(0.75, 0.1, 0.1),
                    )
                    right_label = f"TRANSLATED  p.{page_num}/{tr_total} (MISSING)"

                comp_page.insert_text(
                    (left_rect.x0 + 4, margin + 17),
                    left_label,
                    fontsize=11,
                    color=(0.15, 0.15, 0.15),
                )
                comp_page.insert_text(
                    (right_rect.x0 + 4, margin + 17),
                    right_label,
                    fontsize=11,
                    color=(0.15, 0.15, 0.15),
                )

                out_path = out_dir / f"{prefix}_p{page_num:03d}.png"
                comp_page.get_pixmap(dpi=dpi).save(out_path)
                saved.append(out_path)

    return saved


def compare_pdfs(
    source_pdf: Path,
    translated_pdf: Path,
    out_dir: Path | None = None,
    page_spec: str = "flagged",
    dpi: int = 120,
    ratio_tol: float = 0.04,
    min_char_ratio: float = 0.55,
    max_char_ratio: float = 1.85,
    min_text_chars: int = 250,
    min_img_px: int = 40,
    source_page_range: str | None = None,
    check_layout: bool = True,
    check_untranslated: bool = True,
) -> dict:
    """Compare source and translated PDFs page-by-page for 1-to-1 content and layout parity."""
    source_pdf = Path(source_pdf).resolve()
    translated_pdf = Path(translated_pdf).resolve()
    if not source_pdf.exists():
        raise FileNotFoundError(f"Source PDF not found: {source_pdf}")
    if not translated_pdf.exists():
        raise FileNotFoundError(f"Translated PDF not found: {translated_pdf}")

    failures: list[str] = []
    page_reports: list[dict] = []
    mismatched_pages: list[int] = []
    flagged_pages: list[int] = []

    with pymupdf.open(source_pdf) as src_doc, pymupdf.open(translated_pdf) as tr_doc:
        src_map = (
            parse_page_spec(source_page_range, len(src_doc))
            if source_page_range
            else list(range(1, len(src_doc) + 1))
        )
        src_pages = len(src_map)
        tr_pages = len(tr_doc)

        src_ratio = 0.0
        tr_ratio = 0.0
        if src_pages > 0:
            r0 = src_doc[src_map[0] - 1].rect
            if r0.height:
                src_ratio = round(r0.width / r0.height, 3)
        if tr_pages > 0 and tr_doc[0].rect.height:
            tr_ratio = round(tr_doc[0].rect.width / tr_doc[0].rect.height, 3)

        if src_pages != tr_pages:
            failures.append(
                f"Page count mismatch: source has {src_pages} pages, translated has {tr_pages} pages."
            )
        if src_ratio and tr_ratio and abs(src_ratio - tr_ratio) > ratio_tol:
            failures.append(
                f"Aspect ratio mismatch: source={src_ratio:.3f}, translated={tr_ratio:.3f} (tol={ratio_tol})."
            )

        # Detect scanned source PDF (near-zero text layer + images)
        src_metrics_list = [
            _page_metrics(src_doc[p - 1], min_img_px=min_img_px) for p in src_map
        ]
        avg_src_chars = sum(m["chars"] for m in src_metrics_list) / max(1, len(src_metrics_list))
        src_img_pages = sum(1 for m in src_metrics_list if m["images"] > 0)
        source_is_scanned = (
            avg_src_chars < 30.0 and src_img_pages >= max(1, len(src_metrics_list) // 2)
        )

        max_pages = max(src_pages, tr_pages)
        in_refs = False
        for page_num in range(1, max_pages + 1):
            p_issues: list[str] = []
            p_warnings: list[str] = []

            if page_num > src_pages:
                p_issues.append(f"Extra translated page {page_num} (source only has {src_pages} pages).")
                mismatched_pages.append(page_num)
                flagged_pages.append(page_num)
                page_reports.append(
                    {
                        "page": page_num,
                        "ok": False,
                        "flagged": True,
                        "issues": p_issues,
                        "warnings": p_warnings,
                    }
                )
                continue

            if page_num > tr_pages:
                p_issues.append(f"Missing translated page {page_num} (translated only has {tr_pages} pages).")
                mismatched_pages.append(page_num)
                flagged_pages.append(page_num)
                page_reports.append(
                    {
                        "page": page_num,
                        "ok": False,
                        "flagged": True,
                        "issues": p_issues,
                        "warnings": p_warnings,
                    }
                )
                continue

            s_m = src_metrics_list[page_num - 1]
            tr_page = tr_doc[page_num - 1]
            t_m = _page_metrics(tr_page, min_img_px=min_img_px)

            if s_m["is_blank"] != t_m["is_blank"]:
                p_issues.append(
                    f"Blank-page mismatch on page {page_num}: source_blank={s_m['is_blank']}, translated_blank={t_m['is_blank']}."
                )

            char_ratio: float | None = None
            if not source_is_scanned:
                if s_m["figures"] != t_m["figures"]:
                    p_issues.append(
                        f"Figure caption mismatch on page {page_num}: source={s_m['figures']}, translated={t_m['figures']}."
                    )
                if s_m["tables"] != t_m["tables"]:
                    p_issues.append(
                        f"Table caption mismatch on page {page_num}: source={s_m['tables']}, translated={t_m['tables']}."
                    )
                if s_m["chars"] > 0:
                    char_ratio = round(t_m["chars"] / s_m["chars"], 2)
                    if s_m["chars"] >= min_text_chars and (
                        char_ratio < min_char_ratio or char_ratio > max_char_ratio
                    ):
                        p_issues.append(
                            f"Text density drift on page {page_num}: translated/source char ratio={char_ratio} "
                            f"(source={s_m['chars']}, translated={t_m['chars']}, allowed={min_char_ratio}..{max_char_ratio})."
                        )

            # Check translated-side layout & translation quality defects
            defects = _check_page_layout_defects(
                tr_page,
                in_references=in_refs,
                check_untranslated=check_untranslated,
            )
            in_refs = defects["in_references"]
            if check_layout and defects["overflow_count"] > 0:
                p_issues.append(
                    f"Margin/edge text overflow on page {page_num} ({defects['overflow_count']} line(s))."
                )
            if check_layout and defects["overlap_count"] > 0:
                p_issues.append(
                    f"Text-on-image overlap on page {page_num} ({defects['overlap_count']} line(s))."
                )
            if check_untranslated and defects["untranslated_blocks"]:
                p_issues.append(
                    f"Untranslated English paragraph detected on page {page_num}: '{defects['untranslated_blocks'][0]}...'"
                )

            if (s_m["images"] > 0) != (t_m["images"] > 0) and not source_is_scanned:
                p_warnings.append(
                    f"Image presence differs on page {page_num}: source_images={s_m['images']}, translated_images={t_m['images']}."
                )

            page_ok = len(p_issues) == 0
            if not page_ok:
                mismatched_pages.append(page_num)
                failures.extend(p_issues)

            has_visual = (
                s_m["images"] > 0
                or t_m["images"] > 0
                or bool(s_m["figures"])
                or bool(t_m["figures"])
                or bool(s_m["tables"])
                or bool(t_m["tables"])
                or source_is_scanned
            )
            is_flagged = (not page_ok) or has_visual or page_num in (1, max_pages)
            if is_flagged:
                flagged_pages.append(page_num)

            page_reports.append(
                {
                    "page": page_num,
                    "source_page": src_map[page_num - 1],
                    "ok": page_ok,
                    "has_visual": has_visual,
                    "flagged": is_flagged,
                    "source": s_m,
                    "translated": t_m,
                    "char_ratio": char_ratio,
                    "defects": {
                        "overflow_count": defects["overflow_count"],
                        "overlap_count": defects["overlap_count"],
                        "untranslated_count": len(defects["untranslated_blocks"]),
                    },
                    "issues": p_issues,
                    "warnings": p_warnings,
                }
            )

    rendered: list[str] = []
    if out_dir is not None:
        use_flagged = page_spec.strip().lower() == "flagged"
        saved = render_side_by_side_pages(
            source_pdf=source_pdf,
            translated_pdf=translated_pdf,
            out_dir=out_dir,
            page_spec="all" if use_flagged else page_spec,
            dpi=dpi,
            source_page_indices=src_map,
            explicit_pages=flagged_pages if use_flagged else None,
        )
        rendered = [str(p) for p in saved]

    return {
        "ok": len(failures) == 0,
        "source_pdf": str(source_pdf),
        "translated_pdf": str(translated_pdf),
        "source_pages": src_pages,
        "translated_pages": tr_pages,
        "source_is_scanned": source_is_scanned,
        "source_ratio": src_ratio,
        "translated_ratio": tr_ratio,
        "mismatched_pages": mismatched_pages,
        "flagged_pages": flagged_pages,
        "failures": failures,
        "pages": page_reports,
        "rendered": rendered,
    }
