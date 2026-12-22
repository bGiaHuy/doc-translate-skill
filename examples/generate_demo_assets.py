"""Compile original Vietnamese demos and export visual proof PNGs into docs/images/."""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.pdf_verify import render_pdf_pages, verify_pdf  # noqa: E402
from scripts.tex_tools import assemble_master_tex, compile_tex, sanitize_tex  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Build demo PDFs and render README proof PNGs.")
    parser.add_argument("--tectonic-path", default=None)
    parser.add_argument("--font", default="Segoe UI")
    parser.add_argument("--dpi", type=int, default=150)
    args = parser.parse_args()

    build_dir = REPO_ROOT / "examples" / "build"
    chunks_dir = build_dir / "chunks"
    docs_img_dir = REPO_ROOT / "docs" / "images"
    chunks_dir.mkdir(parents=True, exist_ok=True)
    docs_img_dir.mkdir(parents=True, exist_ok=True)

    # 1. Beamer 16:9 demo
    slide_raw = (REPO_ROOT / "examples" / "demo_slides.tex").read_text(encoding="utf-8")
    slide_clean, _ = sanitize_tex(slide_raw)
    slide_chunk = chunks_dir / "demo_slides_clean.tex"
    slide_chunk.write_text(slide_clean, encoding="utf-8")

    slides_tex = assemble_master_tex(
        template_path=REPO_ROOT / "templates" / "beamer-16x9.tex",
        chunks=[("Hồi quy & Tối ưu hóa", [slide_chunk])],
        out_tex=build_dir / "demo_slides_master.tex",
        title="Học máy Cơ bản",
        subtitle="Minh họa Slide Beamer 16:9 (doc-translate-skill)",
        author="DEMO HỌC THUẬT • DOC-TRANSLATE-SKILL",
        font=args.font,
        mode="beamer",
    )
    cmp_slides = compile_tex(slides_tex, engine="auto", tectonic_path=args.tectonic_path)
    if not cmp_slides["ok"]:
        raise RuntimeError(f"Slide compile failed: {cmp_slides['errors']}")
    ver_slides = verify_pdf(Path(cmp_slides["pdf_path"]), expected_pages=2, aspect_ratio="16:9", min_toc=1)
    if not ver_slides["ok"]:
        raise RuntimeError(f"Slide verify failed: {ver_slides['failures']}")
    rendered_slides = render_pdf_pages(
        Path(cmp_slides["pdf_path"]), build_dir / "pngs", page_spec="all", dpi=args.dpi, prefix="slide"
    )
    shutil.copy2(rendered_slides[0], docs_img_dir / "demo-slide-cover.png")
    shutil.copy2(rendered_slides[1], docs_img_dir / "demo-slide-content.png")

    # 2. Textbook A4 demo
    book_raw = (REPO_ROOT / "examples" / "demo_textbook.tex").read_text(encoding="utf-8")
    book_clean, _ = sanitize_tex(book_raw)
    book_chunk = chunks_dir / "demo_textbook_clean.tex"
    book_chunk.write_text(book_clean, encoding="utf-8")

    book_tex = assemble_master_tex(
        template_path=REPO_ROOT / "templates" / "textbook-book.tex",
        chunks=[("Tối ưu hóa Lồi trong Học máy", [book_chunk])],
        out_tex=build_dir / "demo_textbook_master.tex",
        title="Tối ưu hóa Cơ bản",
        subtitle="Minh họa Giáo trình LaTeX A4 (doc-translate-skill)",
        author="DEMO HỌC THUẬT • DOC-TRANSLATE-SKILL",
        font=args.font,
        mode="textbook",
    )
    cmp_book = compile_tex(book_tex, engine="auto", tectonic_path=args.tectonic_path)
    if not cmp_book["ok"]:
        raise RuntimeError(f"Textbook compile failed: {cmp_book['errors']}")
    ver_book = verify_pdf(Path(cmp_book["pdf_path"]), aspect_ratio="a4", min_toc=1)
    if not ver_book["ok"]:
        raise RuntimeError(f"Textbook verify failed: {ver_book['failures']}")
    # Render chapter content page (page 3: 1=titlepage, 2=TOC, 3=chapter 1)
    content_page_num = 3 if ver_book["pages"] >= 3 else ver_book["pages"]
    rendered_book = render_pdf_pages(
        Path(cmp_book["pdf_path"]),
        build_dir / "pngs",
        page_spec=str(content_page_num),
        dpi=args.dpi,
        prefix="book",
    )
    shutil.copy2(rendered_book[0], docs_img_dir / "demo-textbook-page.png")

    print(f"SLIDES: {ver_slides['pages']} pages | ratio={ver_slides['ratio']} | toc={ver_slides['toc_count']} | blanks={ver_slides['blank_pages']} | pua={ver_slides['pua_chars']} | overfull=({cmp_slides['overfull_hbox']},{cmp_slides['overfull_vbox']})")
    print(f"BOOK:   {ver_book['pages']} pages | ratio={ver_book['ratio']} | toc={ver_book['toc_count']} | blanks={ver_book['blank_pages']} | pua={ver_book['pua_chars']} | overfull=({cmp_book['overfull_hbox']},{cmp_book['overfull_vbox']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
