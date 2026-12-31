---
name: doc-translate-skill
description: >
  Use this skill when the user asks to translate, convert, merge, or typeset
  academic documents, papers, textbooks, or lecture notes (PDF, DOCX, PPT/PPTX,
  or folder exports) into crisp Vietnamese LaTeX PDFs — faithfully cloning the
  original geometry, margins, column layout, typography, and color palette
  without fixed templates. Snapshots composite figures/plots directly from the
  source PDF, translates in parallel batches with Batch 1 early calibration,
  and runs atomic build + 1-1 flagged page verification with PyMuPDF.
license: MIT
compatibility: >
  Requires Python 3.10+ and PyMuPDF. Optional LibreOffice (for PPT/PPTX/DOCX
  conversion) and Tectonic, XeLaTeX, or LuaLaTeX (for PDF compilation).
metadata:
  author: bGiaHuy
  version: "0.3.0"
---

# Document LaTeX PDF Translation Skill (Style-Matched, 1-1 Verified)

Translate and typeset academic papers, textbooks, or lecture notes into Vietnamese **LaTeX PDFs** by cloning the source document's exact geometry, typography, and palette (no fixed templates), compiling and verifying 1-1 page parity atomically (`build`).

## References

- **Style cloning & geometry profiling:** [references/style-cloning-workflow.md](references/style-cloning-workflow.md)
- **LaTeX typesetting & parallel batch workflow:** [references/textbook-latex-workflow.md](references/textbook-latex-workflow.md)
- **Quality checks, float-drift fixes & pitfalls:** [references/quality-and-pitfalls.md](references/quality-and-pitfalls.md)

## Mandatory Rules

1. **Direct Style Cloning (No Fixed Templates):**
   - Run `ingest` to measure `style_profile` (page size, **left/right/top/bottom margins**, columns, `columnsep`, body font size, **`leading_ratio`**, font family, color palette, `is_scanned`, and OS-installed Vietnamese fonts).
   - Run `init-template` to generate `./work/template_matched.tex` from `style_profile`, then inspect 2–3 source PNGs via `read_file` to match title block, headers, and footers.
2. **Fidelity & Zero Untranslated Leakage:** Never summarize, invent numbers, or drop paragraphs/captions. Leave no untranslated English body paragraphs (only references, URLs, and parenthetical technical terms remain in English).
3. **Vision Over `get_text()` for Math & Scans:** Always read page PNGs in `./work/pages/` with `read_file` whenever formulas/MathType or scanned pages are present.
4. **Snapshot Composite Figures (No Redrawing, No Fragment Splitting):**
   - `ingest --extract-images` auto-clusters adjacent subfigures and snapshots each cluster at 250 DPI from the source PDF (preserving overlaid labels like `(a)/(b)` and avoiding transparent `SMask` black backgrounds).
   - Use `crop-figure <pdf> --page P --bbox x0,y0,x1,y1 --out ./work/images/...png` for vector plots or custom regions.
   - Retype pure math-formula images or text tables cleanly in LaTeX math / `tabular` and translate labels.
5. **Batch 1 Early Calibration + Parallel Batch Translation:**
   - **Calibrate early:** After translating Batch 1 (first 5–8 pages), immediately run `build --chunks ./work/chunks/d01_b01.tex --source ./work/original_merged.pdf --source-pages 1-8 --compare-pages flagged` to lock margins, font size, leading, and figure placement before scaling out.
   - **Parallel batches:** For multi-batch documents, translate remaining batches in parallel; mark page boundaries (`% === PAGE i ===`) and pass the trailing paragraph of the prior boundary page (read-only context) so cross-page sentences translate seamlessly.
6. **Strict 1-1 Page Parity & Flagged Verification (`build` + `--compare-pages flagged`):**
   - Page `i` of the translated PDF must match page `i` of the source (same total pages, same `Hình k` ↔ `Figure k` and `Bảng m` ↔ `Table m`, no floats drifting across pages or into References).
   - `build` runs `sanitize` → `validate-tex` → `assemble` → `compile` → `verify` → `compare --pages flagged` atomically, catching page/caption mismatches, char-density drift, **text-on-image overlap**, **margin overflow**, **untranslated English**, `undefined_refs` (`??`), PUA chars, and scanned PDFs.
   - Visually inspect all flagged side-by-side composites (`./work/compare/compare_p*.png`) via `read_file`. If any page drifts or has defects, fix LaTeX and re-run `build` until `ok: true` and all flagged pages are clean.

## 5-Stage CLI Pipeline (`doctranslate` / `python scripts/cli.py`)

Check environment and installed Vietnamese fonts:

```bash
python scripts/cli.py doctor
```

Standard sequence:

```bash
# 1. Ingest: deduplicate, convert, profile style (margins/cols/leading/fonts/palette/scan), cluster-snapshot figures, batch pages
python scripts/cli.py ingest ./input.pdf --out-dir ./work --extract-images --dpi 150 --batch-size 8

# 2. Generate style-matched template dynamically (auto-detects OS fonts)
python scripts/cli.py init-template ./work/manifest.json --out ./work/template_matched.tex --doc-class auto

# (Optional) Snapshot vector plot or custom figure region using normalized 0..1 bbox
python scripts/cli.py crop-figure ./work/original_merged.pdf --page 6 --bbox 0.08,0.06,0.92,0.38 --out ./work/images/fig6.png --dpi 250

# 3. Translate Batch 1 (pages 1-8) -> early calibration build & 1-1 compare
python scripts/cli.py build --chunks ./work/chunks/d01_b01.tex \
  --template ./work/template_matched.tex --mode article --out ./work/cal_b01.tex \
  --source ./work/original_merged.pdf --source-pages 1-8 --compare-pages flagged

# 4. Translate remaining batches in parallel -> chunks/d01_b02.tex ... d01_bNN.tex (peek prior boundary paragraph)

# 5. Full atomic build: sanitize -> validate -> assemble -> compile -> verify -> compare 1-1 (flagged)
python scripts/cli.py build --chunks-dir ./work/chunks \
  --template ./work/template_matched.tex --mode article --out ./work/output.tex \
  --title "Document Title" --author "Author" \
  --source ./work/original_merged.pdf --compare-out-dir ./work/compare --compare-pages flagged
```

## Completion Criteria

Report completion only when:
- `build` returns `"ok": true`:
  - `compile`: `exit_code: 0`, `undefined_refs: []`.
  - `verify`: `blank_pages: []`, `overflow_pages: []`, `overlap_pages: []`, `untranslated_pages: []`, `pua_chars: 0`.
  - `compare`: `source_pages == translated_pages`, `mismatched_pages: []`.
- All flagged side-by-side composites (`./work/compare/compare_p*.png`) have been visually verified via `read_file` with 1-1 same-page content parity, zero overflow, and zero overlap.
- Deliver clickable links to both the source PDF and the translated Vietnamese PDF.
