# Style Cloning Workflow

`doc-translate-skill` uses **no fixed templates**. It measures the source PDF's exact geometry, typography, and color palette, then generates a clean `./work/template_matched.tex` tailored to that document.

## 1. Automated Style Profiling (`ingest` / `inspect-style`)

`ingest` writes `style_profile` into `./work/manifest.json` (or run `python scripts/cli.py inspect-style <source.pdf>`):
- `is_scanned`: flags image-only scanned PDFs lacking a text layer.
- `geometry`: `width_pt`, `height_pt`, `ratio`, `orientation`, `page_size_guess` (`a4`, `letter`, `custom`), `layout_columns` (`1` or `2`), **`margin_left_pt`, `margin_right_pt`, `margin_top_pt`, `margin_bottom_pt`**, and **`columnsep_pt`** (auto-filters rotated margin stamps such as vertical arXiv IDs).
- `typography`: `dominant_font`, `dominant_family` (`serif` / `sans-serif` / `monospace`), `body_font_size_pt`, **`line_height_pt`, `leading_ratio`**, `heading_font_sizes_pt`, `installed_fonts` (OS-detected via `fc-list` with cross-platform fallback), and `vietnamese_font_suggestion`.
- `palette`: `background`, `body_text`, `accent_text`, `accent_fills`.

## 2. Dynamic Template Generation (`init-template`)

```bash
python scripts/cli.py init-template ./work/manifest.json --out ./work/template_matched.tex --doc-class auto
```

Inspect 2–3 source PNGs in `./work/pages/` (page 1, a body page, a figure/table page) via `read_file` and refine visual details in `template_matched.tex` if needed:
- **Title block / cover:** For 2-column papers with a centered title/author block on page 1, use `\twocolumn[...]` after `\begin{document}`; for books with a cover page, match the cover layout.
- **Headers & footers:** Match page-number placement or use `\pagestyle{empty}` if the source has none (e.g., AAAI papers).
- **Section headings (`titlesec`):** Match alignment, numbering (`\setcounter{secnumdepth}{0}` if unnumbered), size, and color.
- **Theorems / callouts:** If the source uses plain bold/italic `amsthm` styling, keep it plain — never add colorful boxes to minimalist black-and-white documents.

## 3. Batch 1 Calibration

After translating Batch 1 (first 5–8 pages), run `cli.py build --chunks ./work/chunks/d01_b01.tex --source ./work/original_merged.pdf --source-pages 1-8 --compare-pages flagged` to verify margins, leading, and column fit before running remaining batches in parallel.
