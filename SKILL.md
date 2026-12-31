---
name: doc-translate-skill
description: >
  Use this skill when the user asks to translate, convert, merge, or typeset
  academic papers, slide decks, or documents (PPT, PPTX, PDF, DOCX, Markdown,
  or folder exports) into natural, publication-grade Vietnamese — either 1-to-1
  redesigned 16:9 LaTeX Beamer slides, structured A4 LaTeX textbooks/curricula,
  or layout-preserved paper translations. Enforces a 4-stage TEaR/MQM semantic
  reflection loop (glossary lock -> discourse-aware draft -> source-vs-target
  review -> targeted refinement + check-translation) to eliminate stiff
  translationese, preserves exact math formulas (reading rendered PNGs via
  vision), keeps original plots/diagrams, and verifies PDFs with PyMuPDF.
license: MIT
compatibility: >
  Requires Python 3.10+ and PyMuPDF. Optional LibreOffice (for PPT/PPTX/DOCX
  conversion) and Tectonic, XeLaTeX, or LuaLaTeX (for PDF compilation).
metadata:
  author: bGiaHuy
  version: "0.2.0"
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
- **Bài báo khoa học (Paper Translation):** khi dịch paper nghiên cứu giữ bố cục gốc hoặc đọc chuyên sâu — bắt buộc chọn `audience_mode: "researcher"` trong `glossary.json` để giữ thuật ngữ CS/AI quen thuộc thay vì dịch cứng khó hiểu.
- **Đối chiếu ngữ nghĩa & chống văn dịch máy (BẮT BUỘC cho mọi chế độ):** luôn đọc và tuân thủ [references/semantic-reflection-workflow.md](references/semantic-reflection-workflow.md) (TEaR / MQM / Glossary).
- **Xử lý lỗi biên dịch & Kiểm định chất lượng:** luôn đọc [references/quality-and-pitfalls.md](references/quality-and-pitfalls.md) trước bước `sanitize` / `compile` / `verify`.

## Quy tắc bắt buộc

1. **Vòng lặp 4 bước ngữ nghĩa (Glossary → Draft → MQM Reflection → Refine):** Không bao giờ dịch 1 lượt rồi xuất thẳng PDF. Trước khi dịch phải khóa `work/glossary.json`; sau khi dịch nháp theo trọn đoạn (không word-by-word), **bắt buộc** có lượt đọc đối chiếu song song **nguồn gốc (EN) ↔ bản dịch (VI)** theo 4 trục MQM (*Accuracy, Fluency/De-translationese, Terminology, Coherence*), ghi `work/reviews/<chunk_id>_mqm.json`, sửa hết lỗi `critical`/`major` và chạy `check-translation` đạt `"ok": true`.
2. **Trung thực với bản gốc (chống AI slop):** Không tự ý tóm lược, bịa thêm số liệu hay bỏ sót khái niệm/ví dụ/chú thích. Trong chế độ **verbatim**, giữ nguyên toàn bộ nội dung và hình minh họa. Nếu tạo bản **compact**, phải lưu thành file mới và giữ nguyên bản gốc không sửa.
3. **Không tin `get_text()` với công thức toán / MathType:** File `.ppt`/`.pptx`/`.pdf` học thuật thường vỡ ký hiệu MathType khi trích xuất text. Luôn chạy `ingest` để kết xuất từng trang thành PNG và đọc trực tiếp bằng vision (`read_file`).
4. **Tỷ lệ 1-1 nghiêm ngặt ở chế độ slide:** Mỗi trang gốc tương ứng đúng 1 `\begin{frame}...\end{frame}` (`validate-tex --expected-frames N`).
5. **Dọn sạch & kiểm định trước khi bàn giao:** Luôn chạy đủ chuỗi `check-translation` -> `sanitize` -> `validate-tex` -> `assemble` -> `compile` -> `verify` -> `render --pages sample` và mở các ảnh PNG mẫu bằng `read_file` để soi trực quan.
6. **Bố cục sạch:** Không để trang trắng (`oneside,openany` cho sách), không cô lập 1 bảng đứng lẻ cả trang, gom toàn bộ tài liệu tham khảo (References) về cuối giáo trình.

## Quy trình CLI (`doctranslate` / `python scripts/cli.py`)

Kiểm tra môi trường trước khi chạy (cài đặt bằng `pip install -e .` hoặc `pip install -r requirements.txt`):

```bash
python scripts/cli.py doctor
```

Chuỗi lệnh chuẩn:

```bash
# 1. Loại trùng SHA-256, convert Office -> PDF, ghép PDF có bookmark, xuất PNG + manifest.json
python scripts/cli.py ingest ./slides --out-dir ./work --extract-images --dpi 150 --batch-size 10

# 2. (Agent lập ./work/glossary.json, dịch nháp theo đoạn -> ./work/chunks/dXX_bYY.tex,
#     rồi đọc đối chiếu nguồn MQM và lưu ./work/reviews/dXX_bYY_mqm.json)

# 2b. Kiểm tra bảo toàn số liệu, glossary, cụm translationese, câu quá dài và cổng MQM
python scripts/cli.py check-translation --source ./work/source_d01_b01.txt \
  --target ./work/chunks/d01_b01.tex --glossary ./work/glossary.json \
  --review-log ./work/reviews/d01_b01_mqm.json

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
- `check-translation` trả về `"ok": true` (mọi lỗi `critical`/`major` trong nhật ký MQM đã đánh dấu `resolved: true`, không thiếu thuật ngữ `glossary.json`).
- `verify` trả về `"ok": true`, `blank_pages: []`, `pua_chars: 0`, đúng tỷ lệ khung (`16:9` cho slide, `a4` cho giáo trình) và đúng số trang kỳ vọng.
- Đã kiểm tra trực quan các ảnh PNG mẫu (trang bìa, nội dung chữ + công thức, trang có bảng/biểu đồ, trang cuối) không tràn lề, không đè chữ, chú thích nằm gọn dưới hình.
- Ghi rõ mọi lỗi nhỏ ở slide gốc đã hiệu chỉnh (nếu có) và gắn kèm đường dẫn tới cả bản PDF gốc đã ghép lẫn bản PDF tiếng Việt mới.
