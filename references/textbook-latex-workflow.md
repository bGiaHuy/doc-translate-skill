# Quy trình Dịch Giáo trình / Sách học thuật sang LaTeX Book A4

Dùng quy trình này khi người dùng muốn chuyển slide, PDF, DOCX hoặc ghi chú khóa học (Markdown) thành **sách / giáo trình A4 định dạng LaTeX** dễ đọc và in ấn.

## 1. Xác định biến thể xuất bản

- **Bản đầy đủ nguyên văn (Verbatim / Full):** Dịch đầy đủ từng ý, từng ví dụ, giữ nguyên tranh ảnh/biểu đồ gốc (có thể vẽ thêm sơ đồ vector TikZ cho dễ hiểu nhưng **không được cắt bỏ** ý hoặc hình nào của bản gốc).
- **Bản rút gọn (Compact):** Khi người dùng muốn nén giáo trình (ví dụ từ 5 buổi xuống 3 ngày), **phải tạo file mới riêng biệt** và tuyệt đối không chỉnh sửa đè lên bản đầy đủ trước đó.

## 2. Quy tắc biên soạn chống AI slop

1. Khóa `work/glossary.json` và thực hiện đủ vòng lặp **Draft theo đoạn → Đối chiếu nguồn MQM (Reflection) → Tinh chỉnh & `check-translation`** theo [semantic-reflection-workflow.md](semantic-reflection-workflow.md) trước khi chạy `sanitize` để tránh câu văn dịch máy cứng/khó hiểu.
2. Bám sát nguồn gốc do con người viết (giáo trình, tài liệu chính thức, bài giảng gốc) — tránh viết lại bằng văn phong sáo rỗng, chung chung kiểu chatbot.
2. Giữ nguyên thuật ngữ chuyên môn tiếng Anh trong ngoặc khi cần (ví dụ: *xác suất có điều kiện (conditional probability)*) để sinh viên dễ tra cứu.
3. Gõ toàn bộ công thức bằng LaTeX (`$...$`, `\[...\]`, `align*`) thay vì dán ký tự Unicode rời rạc hay ảnh công thức mờ.
4. Gom toàn bộ **Tài liệu tham khảo (References)** xuống chương/phụ lục cuối sách thay vì rải rác làm đứt mạch đọc.

## 3. Quy tắc dàn trang tránh lỗi kinh điển

- **Không sinh trang trắng giữa các chương:** `templates/textbook-book.tex` dùng `\documentclass[a4paper,11pt,oneside,openany]{book}` và `tcolorbox` có tùy chọn `breakable`.
- **Không để bảng đứng lẻ một mình cả trang:**
  - Tránh dùng float `[p]` cho bảng ngắn/trung bình.
  - Đặt bảng trực tiếp ngay sau đoạn dẫn nhập hoặc bọc trong `tabularx{\textwidth}{...}` kết hợp `booktabs` (`\toprule`, `\midrule`, `\bottomrule`).
- **Hộp học thuật có sẵn:** `tdef`, `tthm`, `texample`, `tnote` (đều hỗ trợ ngắt trang tự nhiên nhờ `breakable`).
- **Trang bìa riêng:** Dùng `titlepage` kèm `\thispagestyle{empty}` để không dính header/số trang. Nếu có ảnh bìa riêng, chèn ảnh và tắt viền lề dư thừa.

## 4. Quy trình CLI

```bash
python scripts/cli.py ingest ./sources --out-dir ./work --extract-images --dpi 150
# Agent sinh các chunk chương vào ./work/chunks/
python scripts/cli.py sanitize ./work/chunks/ch01.tex --in-place --assets-root ./work
python scripts/cli.py validate-tex ./work/chunks/ch01.tex --mode textbook --assets-root ./work
python scripts/cli.py assemble --chunks-dir ./work/chunks --mode textbook \
  --title "Tên giáo trình" --subtitle "Phụ đề" --author "Tác giả / Nhóm" --out ./work/book.tex
python scripts/cli.py compile ./work/book.tex --engine auto
python scripts/cli.py verify ./work/book.pdf --aspect-ratio a4 --min-toc 1
python scripts/cli.py render ./work/book.pdf --out-dir ./work/preview --pages sample --dpi 150
```

Kiểm tra trực quan từng PNG mẫu để xác nhận không có trang trắng, không có bảng đứng cô lập, tiếng Việt hiển thị đúng dấu và mục lục nhảy đúng trang.
