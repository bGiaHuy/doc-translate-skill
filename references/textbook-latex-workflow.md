# Academic Document LaTeX Typesetting Workflow

Use this workflow for academic papers, textbooks, reports, and lecture notes (`.pdf`, `.docx`, `.ppt`, `.pptx`) translated into Vietnamese LaTeX PDFs matching the original layout.

## 1. Ingest & Generate Style-Matched Template

```bash
python scripts/cli.py ingest ./sources --out-dir ./work --extract-images --dpi 150 --batch-size 8
python scripts/cli.py init-template ./work/manifest.json --out ./work/template_matched.tex --doc-class auto
```

- Review `style_profile` in `./work/manifest.json` and 2–3 sample PNGs in `./work/pages/`, then refine title/header/footer in `./work/template_matched.tex` (see [style-cloning-workflow.md](style-cloning-workflow.md)).
- Use `--mode article` for papers/single documents (never injects `\chapter`) and `--mode book` for multi-chapter books.

## 2. Figures, Plots & Tables

- **Composite subfigures & raster images:** `ingest --extract-images` auto-groups adjacent subfigures and snapshots each cluster at 250 DPI (`images/fig_dXX_pYYY_gZZ.png`), keeping overlaid labels (`(a)/(b)`) intact and preventing black `SMask` backgrounds. Include via `\includegraphics{...}` and translate only the caption (`\caption` / `\captionof{figure}`).
- **Vector plots / unextracted diagrams:** Snapshot directly from the source PDF with normalized `0..1` coordinates:
  ```bash
  python scripts/cli.py crop-figure ./work/original_merged.pdf --page 5 --bbox 0.08,0.06,0.92,0.35 --out ./work/images/fig4.png --dpi 250
  ```
- **Math & tables:** Typeset all formulas in LaTeX (`$...$`, `equation`, `align`) and tables with `tabular`/`tabularx` + `booktabs`, translating headers and text cells to Vietnamese.

## 3. Batch 1 Early Calibration & Parallel Batch Translation

1. **Translate Batch 1 (`d01_b01.tex`) first** and immediately run an atomic calibration build against pages 1–8:
   ```bash
   python scripts/cli.py build --chunks ./work/chunks/d01_b01.tex \
     --template ./work/template_matched.tex --mode article --out ./work/cal_b01.tex \
     --source ./work/original_merged.pdf --source-pages 1-8 --compare-pages flagged
   ```
   Inspect `./work/compare/compare_p*.png`. Once margins, leading, and page flow align with pages 1–8, freeze `template_matched.tex`.
2. **Translate remaining batches in parallel** (`d01_b02.tex` ... `d01_bNN.tex`):
   - Insert `% === PAGE i ===` markers to track 1-1 page alignment.
   - Give batch `k` read-only visibility of the trailing paragraph from batch `k-1`'s last page so cross-page sentences translate smoothly without duplication.
   - Do **not** force `\clearpage` on every body page (avoids jagged bottom gaps); use `\FloatBarrier` before major sections and **always** place `\FloatBarrier\clearpage` before Acknowledgments/References to prevent floats leaking into References.

## 4. Pinning Figures & Tables Against Float Drift

- **Single-column figures/tables:** Prefer inline `\begin{center}...\captionof{figure}{...}\end{center}` (or `[!t]`/`[!b]`/`[H]`) at the exact page/column position of the original.
- **Full-width two-column floats (`figure*`, `table*`):** LaTeX places starred floats at the top of the **next** page after declaration, so place `\begin{figure*}[!t]` / `\begin{table*}[!t]` in the lower half of page `i-1` to land precisely at the top of page `i`.
- **Vietnamese text expansion:** If Vietnamese runs ~10–15% longer, gently tune `\linespread{0.96}`–`0.98`, figure height, or `\textfloatsep` — **never** delete source content.

## 5. Full Atomic Build & Flagged Visual Verification

```bash
python scripts/cli.py build --chunks-dir ./work/chunks \
  --template ./work/template_matched.tex --mode article --out ./work/output.tex \
  --title "Document Title" --author "Author" \
  --source ./work/original_merged.pdf --compare-out-dir ./work/compare --compare-pages flagged
```

Open all flagged composites (`./work/compare/compare_p*.png`) via `read_file`. Fix any drifted page in LaTeX and re-run `build` until `"ok": true` and every flagged page is visually verified.
