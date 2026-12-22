# Kiểm định Chất lượng & Các Lỗi Kinh Điển

Tổng hợp các lỗi thực tế đã gặp khi dịch hàng trăm trang slide/giáo trình sang LaTeX PDF và cách `scripts/cli.py` tự động xử lý hoặc phát hiện.

## 1. Các phép làm sạch tự động (`sanitize`)

| Lỗi thường gặp | Nguyên nhân | Cách `sanitize` xử lý |
| --- | --- | --- |
| Ký tự ô vuông / mất chữ (`U+F000..U+F0FF`) | Font `Symbol` / MathType PUA sót lại khi copy text | Xóa sạch mọi ký tự trong dải `U+F000..U+F0FF`, xóa zero-width space `\u200b`, chuẩn hóa NBSP `\u00a0`. |
| Lỗi `Missing character` với `≤`, `→`, `✓`, `⚠️` | Unicode toán/emoji nằm ngoài chế độ toán | Thay bằng LaTeX (`$\le$`, `$\rightarrow$`, `$\checkmark$`, `[OK]`, `[!]`, `[X]`) **chỉ bên ngoài** khối math (`$...$`, `$$...$$`, `\[...\]`, `align`, `equation`) để không phá công thức hợp lệ. |
| Chú thích bám ngang cạnh phải dưới cùng của ảnh | `\includegraphics{...}` đi ngay trước dòng `{\scriptsize ...}` thiếu `\par` hoặc `\\` | Tự động chèn `\par\vspace{3pt}` sau `\includegraphics[...]{...}` khi dòng kế tiếp là text chú thích. |
| Lỗi biên dịch `! Paragraph ended` / sai tiêu đề `tcolorbox` | Tiêu đề tùy chọn chứa ngoặc vuông toán học như `\begin{sdef}[Phân phối đều trên $[a, b]$]` | Bọc vùng math chứa `[`/`]` trong dấu ngoặc nhọn: `\begin{sdef}[Phân phối đều trên {$[a, b]$}]`. |
| Rò rỉ markdown fence ```` ```latex ```` | LLM trả về code block thay vì text LaTeX thuần | Tự động cắt bỏ fence đầu/cuối trước khi sanitize và validate. |

## 2. Xử lý biên dịch trên Windows (`compile`)

- **Cảnh báo `Fontconfig error` trên stderr của `tectonic.exe`:** Khi chạy trong PowerShell với `2>&1 | Tee-Object`, stderr có thể khiến PowerShell báo exit code `1` dù Tectonic biên dịch thành công. `scripts/cli.py compile` gọi `subprocess.run(..., capture_output=True)` nên luôn trả về mã thoát thật và đếm rõ số `Overfull \hbox`, `Overfull \vbox` và lỗi `! `.
- **Đường dẫn Tectonic:** Truyền `--tectonic-path <path>` hoặc đặt biến môi trường `TECTONIC_PATH` nếu `tectonic` chưa nằm trong `PATH`. Nếu có `xelatex` hoặc `lualatex`, lệnh `compile --engine auto` sẽ tự động chạy 2 lượt để cập nhật mục lục và số trang.
- **Font tiếng Việt:** Mặc định template dùng `Segoe UI` (sẵn có trên Windows) và `Consolas`. Trên Linux/macOS, truyền `--font "Noto Sans"` hoặc `--font "DejaVu Sans"` khi gọi `assemble`.

## 3. Kiểm tra PDF tự động (`verify`)

Các chỉ số bắt buộc kiểm tra:
- `ok`: `true`
- `blank_pages`: `[]` (không có trang trắng không chữ/không ảnh)
- `pua_chars`: `0` (không còn ký tự font Symbol lỗi)
- `ratio`: `~1.778` cho `16:9` (±0.03), `~0.707` cho `a4` (±0.03)
- `toc_count`: `>=` số chương/bộ slide gốc
- `pages`: ở chế độ slide 1-1, bằng đúng `1 (bìa) + [1 (tổng quan nếu có)] + tổng số slide gốc`

## 4. Checklist soi ảnh trực quan (`render --pages sample`)

Mở tất cả PNG mẫu bằng `read_file` và kiểm tra:
- Trang bìa: tiêu đề tiếng Việt đầy đủ dấu, không cắt lề, không dính header/footer thừa.
- Slide/trang công thức: phân số, căn, tích phân, sigma, dấu `≤`/`≥`/`≠`/`≈`, chỉ số trên/dưới rõ nét.
- Slide 2 cột có biểu đồ: ảnh không méo tỷ lệ, chú thích căn giữa ngay **bên dưới** ảnh (không dính cạnh phải đáy ảnh).
- Bảng biểu: không tràn mép phải, tiêu đề cột rõ ràng, không rớt lẻ 1 dòng mồ côi.
- Chân trang: badge chương/slide và số trang `X / Y` đúng thứ tự.
