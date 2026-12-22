"""PDF verification and PNG rendering utilities using PyMuPDF."""

from __future__ import annotations

from pathlib import Path

import pymupdf

ASPECT_TARGETS = {
    "16:9": (16.0 / 9.0, 0.03),
    "4:3": (4.0 / 3.0, 0.03),
    "a4": (210.0 / 297.0, 0.03),
}


def verify_pdf(
    pdf_path: Path,
    expected_pages: int | None = None,
    aspect_ratio: str = "any",
    min_toc: int = 0,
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
        pua_chars = 0
        images = 0
        for idx, page in enumerate(doc, start=1):
            text = page.get_text()
            page_imgs = page.get_images()
            images += len(page_imgs)
            if not text.strip() and not page_imgs:
                blank_pages.append(idx)
            pua_chars += sum(1 for ch in text if 0xF000 <= ord(ch) <= 0xF0FF)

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
