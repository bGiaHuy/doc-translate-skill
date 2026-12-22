---
name: doc-translate-skill
description: >
  Use this skill when the user asks to translate, convert, merge, or typeset
  academic slide decks or documents (PPT, PPTX, PDF, DOCX, Markdown, or folder
  exports) into crisp Vietnamese LaTeX PDFs — either 1-to-1 redesigned 16:9
  LaTeX Beamer slides or structured A4 LaTeX textbooks/curricula. Preserves
  exact math formulas (reading rendered PNGs via vision instead of garbled
  MathType text extraction), keeps original plots and diagrams, prevents AI
  slop/omissions, and verifies output PDFs automatically with PyMuPDF.
license: MIT
compatibility: >
  Requires Python 3.10+ and PyMuPDF. Optional LibreOffice (for PPT/PPTX/DOCX
  conversion) and Tectonic, XeLaTeX, or LuaLaTeX (for PDF compilation).
metadata:
  author: bGiaHuy
  version: "0.1.0"
---

# Document & Slide LaTeX Translation Skill

Dịch và dàn trang lại bộ slide hoặc giáo trình học thuật sang **LaTeX PDF** sắc nét, trung thực với bản gốc và kiểm định tự động trước khi bàn giao.

## Chọn chế độ xử lý

Xác định rõ đầu ra trước khi bắt đầu (hỏi ngắn gọn nếu người dùng chưa nêu rõ muốn **slide 1-1** hay **giáo trình**):

- **Slide 1-1 (Beamer 16:9):** khi nguồn là slide bài giảng (`.ppt`, `.pptx`, `.pdf`) và người dùng muốn dịch giữ nguyên **1 slide gốc = 1 slide dịch**, thiết kế lại hiện đại, giữ đồ thị gốc.
  - Đọc [references/slide-beamer-workflow.md](references/slide-beamer-workflow.md).
  - Template: [templates/beamer-16x9.tex](templates/beamer-16x9.tex).
- **Giáo trình / Sách học thuật (LaTeX Book A4):** khi người dùng muốn gộp thành sách, tài liệu đọc, bản dịch nguyên văn (verbatim) hoặc bản rút gọn (compact) theo buổi/chương.
  - Đọc [references/textbook-latex-workflow.md](references/textbook-latex-workflow.md).
  - Template: [templates/textbook-book.tex](templates/textbook-book.tex).
- **Xử lý lỗi biên dịch & Kiểm định chất lượng:** luôn đọc [references/quality-and-pitfalls.md](references/quality-and-pitfalls.md) trước bước `sanitize` / `compile` / `verify`.

## Quy tắc bắt buộc

1. **Trung thực với bản gốc (chống AI slop):** Không tự ý tóm lược, bịa thêm số liệu hay bỏ sót khái niệm/ví dụ/chú thích. Trong chế độ **verbatim**, giữ nguyên toàn bộ nội dung và hình minh họa. Nếu tạo bản **compact**, phải lưu thành file mới và giữ nguyên bản gốc không sửa.
2. **Không tin `get_text()` với công thức toán / MathType:** File `.ppt`/`.pptx`/`.pdf` học thuật thường vỡ ký hiệu MathType khi trích xuất text. Luôn chạy `ingest` để kết xuất từng trang thành PNG và đọc trực tiếp bằng vision (`read_file`).
3. **Tỷ lệ 1-1 nghiêm ngặt ở chế độ slide:** Mỗi trang gốc tương ứng đúng 1 `\begin{frame}...\end{frame}` (`validate-tex --expected-frames N`).
4. **Dọn sạch & kiểm định trước khi bàn giao:** Luôn chạy đủ chuỗi `sanitize` -> `validate-tex` -> `assemble` -> `compile` -> `verify` -> `render --pages sample` và mở các ảnh PNG mẫu bằng `read_file` để soi trực quan.
5. **Bố cục sạch:** Không để trang trắng (`oneside,openany` cho sách), không cô lập 1 bảng đứng lẻ cả trang, gom toàn bộ tài liệu tham khảo (References) về cuối giáo trình.

## Quy trình CLI (`doctranslate` / `python scripts/cli.py`)

Kiểm tra môi trường trước khi chạy (cài đặt bằng `pip install -e .` hoặc `pip install -r requirements.txt`):

```bash
python scripts/cli.py doctor
```

Chuỗi lệnh chuẩn:

```bash
# 1. Loại trùng SHA-256, convert Office -> PDF, ghép PDF có bookmark, xuất PNG + manifest.json
python scripts/cli.py ingest ./slides --out-dir ./work --extract-images --dpi 150 --batch-size 10

# 2. (Agent đọc ảnh PNG trong ./work/pages/ theo từng batch và sinh ./work/chunks/dXX_bYY.tex)

# 3. Làm sạch ký tự PUA, Unicode ngoài math mode, ngắt dòng chú thích ảnh, bảo vệ ngoặc [...] tcolorbox
python scripts/cli.py sanitize ./work/chunks/d01_b01.tex --in-place --assets-root ./work

# 4. Kiểm tra cân bằng môi trường LaTeX, thẻ cấm, đường dẫn ảnh và số frame 1-1
python scripts/cli.py validate-tex ./work/chunks/d01_b01.tex --mode beamer --expected-frames 10 --assets-root ./work

# 5. Ghép vào template master
python scripts/cli.py assemble --chunks-dir ./work/chunks --manifest ./work/manifest.json \
  --mode beamer --title "Tên môn học" --subtitle "Bộ slide tiếng Việt 16:9" \
  --author "Đơn vị" --out ./work/output.tex

# 6. Biên dịch PDF (tectonic / xelatex / lualatex)
python scripts/cli.py compile ./work/output.tex --engine auto

# 7. Kiểm định số trang, tỷ lệ khung, TOC, trang trắng, ký tự lỗi font PUA
python scripts/cli.py verify ./work/output.pdf --aspect-ratio 16:9 --min-toc 1

# 8. Kết xuất trang mẫu để soi trực quan bằng read_file
python scripts/cli.py render ./work/output.pdf --out-dir ./work/preview --pages sample --dpi 150
```

## Tiêu chuẩn hoàn tất

Chỉ báo hoàn thành cho người dùng khi:
- `verify` trả về `"ok": true`, `blank_pages: []`, `pua_chars: 0`, đúng tỷ lệ khung (`16:9` cho slide, `a4` cho giáo trình) và đúng số trang kỳ vọng.
- Đã kiểm tra trực quan các ảnh PNG mẫu (trang bìa, nội dung chữ + công thức, trang có bảng/biểu đồ, trang cuối) không tràn lề, không đè chữ, chú thích nằm gọn dưới hình.
- Ghi rõ mọi lỗi nhỏ ở slide gốc đã hiệu chỉnh (nếu có) và gắn kèm đường dẫn tới cả bản PDF gốc đã ghép lẫn bản PDF tiếng Việt mới.
