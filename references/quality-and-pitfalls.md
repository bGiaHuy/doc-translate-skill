# Quality Verification, Float-Drift Fixes & Common Pitfalls

Reference for automated checks and fixes built into `scripts/cli.py` (executed atomically by `cli.py build`).

## 1. Sanitization & Syntax Validation (`sanitize` & `validate-tex`)

Both accept multiple files or a whole directory (`./work/chunks/`) and run automatically inside `cli.py build`:

| Pitfall | Cause | Automated Handling |
| --- | --- | --- |
| Missing/box glyphs (`U+F000..U+F0FF`) | Leftover Symbol/MathType PUA chars | Strips `U+F000..U+F0FF`, removes `\u200b`, normalizes `\u00a0`. |
| `Missing character` for `≤`, `→`, `✓`, `⚠️` | Unicode math/emoji outside math mode | Converts to LaTeX (`$\le$`, `$\rightarrow$`, `$\checkmark$`, `[OK]`) **outside** math spans only. |
| Plain text caption stuck beside image | `\includegraphics{...}` followed directly by plain text line | Inserts `\par\vspace{3pt}` while excluding `\caption`, `\captionof`, and `\label`. |
| Brackets `[...]` breaking `tcolorbox` title | Optional title contains `$[a, b]$` | Wraps math brackets in braces `{$[a, b]$}` (idempotent). |
| Unclosed environments / missing images | Missing `\end{figure*}`, `\end{table}`, `\end{minipage}` | `validate-tex` checks balanced environments, image file existence, and forbids `\chapter` in `article` mode. |

## 2. Compilation (`compile`)

- `compile --engine auto` prefers `tectonic`, then `xelatex` / `lualatex` (2 passes for TOC/refs).
- Reports `overfull_hbox`, `overfull_vbox`, `Missing character`, and **`undefined_refs`** (`Reference '...' undefined` / `Citation '...' undefined`) to catch `??` in the PDF.
- System Vietnamese fonts are auto-detected (`doctor` lists `installed_fonts`); no hardcoded Windows fonts.

## 3. Automated 1-1 Verification & Smart Flagging (`verify` / `compare` / `build`)

`build` runs `verify` + `compare --pages flagged` immediately after compilation:
- **Page-by-page parity:** Checks `source_pages == translated_pages`, aspect ratio, exact `Figure k` ↔ `Hình k` and `Table m` ↔ `Bảng m` on each page `i`, and `char_ratio` (`0.55..1.85`).
- **Margin overflow (`overflow_pages`):** Flags any text line extending within `< 2pt` of page edges.
- **Text-on-image overlap (`overlap_pages`):** Flags text lines intersecting embedded image bboxes (`>= 30%` of line area).
- **Untranslated English (`untranslated_pages`):** Flags body blocks (`>= 18` words) with zero Vietnamese diacritics and high English stopword density (automatically skips *References* / *Tài liệu tham khảo* and URLs).
- **Scanned PDFs (`source_is_scanned`):** Auto-detected when source averages `< 30` chars/page with images; skips text-based `char_ratio`/caption checks and flags all pages for visual verification.
- **Smart 2-tier flagging (`flagged_pages`):** A page is flagged for side-by-side PNG rendering (`[ORIGINAL | TRANSLATED]`) if it has:
  1. Visual content (`has_visual`: images, figures, tables, or scanned source), OR
  2. Any automated issue (`mismatched_pages`, overflow, overlap, untranslated text), OR
  3. Anchor position (page 1 or last page).

## 4. Fixing Float / Page Drift

1. **Block floats from entering References:** Load `placeins` and put `\FloatBarrier\clearpage` before Acknowledgments/References.
2. **Pin single-column floats:** Use `\begin{center}...\includegraphics{...}\captionof{figure}{...}\end{center}` or `[H]` (`float` package).
3. **Time 2-column starred floats (`figure*`/`table*`):** Declare them in the lower half of page `i-1` so they land at the top of page `i`.
4. **Compensate for Vietnamese expansion:** Tune `\linespread{0.96}`–`0.98`, figure height, or `\textfloatsep`; never drop source content.

## 5. Flagged Side-by-Side Visual Checklist (`./work/compare/compare_p*.png`)

Inspect flagged composites in batches (5–8 images per turn) via `read_file`:
- Same-page content parity (exact sections, `Hình k`, `Bảng m` on page `i`; zero floats stranded in References).
- Zero margin overflow, zero text-on-image overlap, crisp math/tables, captions cleanly positioned.
- Typography, margins, column layout, palette, and headers/footers faithfully match the original.
