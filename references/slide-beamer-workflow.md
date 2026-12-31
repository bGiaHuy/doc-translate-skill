# Quy trình Dịch Slide 1-1 sang LaTeX Beamer 16:9

Dùng quy trình này khi người dùng đưa một hoặc nhiều file slide (`.ppt`, `.pptx`, `.pdf`) và yêu cầu **dịch giữ nguyên từng slide (1-1)** sang PDF trình chiếu hiện đại tỷ lệ `16:9`.

## 1. Nhập dữ liệu & chuẩn bị ảnh PNG

Chạy lệnh `ingest` trên file hoặc thư mục đầu vào:

```bash
python scripts/cli.py ingest ./input_slides --out-dir ./work --extract-images --dpi 150 --batch-size 10
```

Lệnh này thực hiện tự động:
- Sắp xếp tự nhiên (`Ch01`, `PS02`, ..., `PS10`) và loại bỏ file trùng lặp tuyệt đối theo `SHA-256` (ví dụ `PS03-new (1).ppt` trùng byte với `PS03-new.ppt`).
- Chuyển đổi `.ppt` / `.pptx` / `.docx` sang PDF qua LibreOffice headless.
- Ghép toàn bộ file duy nhất thành `./work/original_merged.pdf` kèm bookmark TOC cấp 1 cho từng bộ slide.
- Xuất từng slide thành ảnh PNG (`pages/dXX_pYYY.png`) để agent đọc trực tiếp bằng vision.
- Trích xuất hình raster gốc (`images/fig_dXX_pYYY_ZZ.<ext>`, lọc bỏ icon nhỏ `< 80px`, khử trùng theo SHA-256).
- Ghi `./work/manifest.json` chia sẵn các lô (`batches`) để xử lý song song hoặc tuần tự.

## 2. Đọc ảnh & sinh LaTeX theo batch

Với mỗi batch trong `manifest.json`:
1. Đọc trực tiếp **toàn bộ ảnh PNG** của batch bằng `read_file` (không dùng `get_text()` để tránh vỡ công thức MathType/Symbol).
2. Xuất đúng file `./work/chunks/<batch_id>.tex` với hợp đồng **1-1 nghiêm ngặt**:
   - Đúng `N` khối `\begin{frame}...\end{frame}` cho `N` ảnh trong batch.
   - Đặt `\slidebadge{Ch. X \textperiodcentered\ Slide i/M}` ngay trước mỗi frame.
   - Không chứa `\documentclass`, `\begin{document}`, `\section`, `\chapter`, `\begin{figure}`, `\begin{table}`, `\verb|`, `\begin{lstlisting}` hoặc markdown fence ```` ``` ````.

## 3. Quy tắc bố cục 16:9

- **Mở đầu chương / mục tiêu học tập:** dùng hộp `\begin{sdef}[Mục tiêu học tập]...\end{sdef}`.
- **Slide có biểu đồ/đồ thị kèm chữ:** chia 2 cột:
  ```latex
  \begin{columns}[T,onlytextwidth]
  \column{0.50\textwidth}
  ...nội dung và công thức...
  \column{0.46\textwidth}
  \centering
  \includegraphics[width=\linewidth,height=0.58\textheight,keepaspectratio]{images/fig_...}\par\vspace{3pt}
  {\scriptsize\color{muted} Chú thích ngắn gọn.}
  \end{columns}
  ```
- **Slide chỉ có 1 đồ thị lớn:** căn giữa trong `\begin{center}...\end{center}` với `width=0.80\textwidth,height=0.62\textheight,keepaspectratio`.
- **Xử lý ảnh công thức:** Nếu một file `fig_...` chỉ là một dòng công thức bị cắt thành ảnh mờ, **không chèn ảnh** — hãy gõ lại bằng LaTeX math sắc nét.
- **Chống tràn khung dọc:** Dùng `\small` hoặc `\footnotesize` và `\setlength{\itemsep}{2pt}`; với slide dày chữ/bảng, thêm `[shrink=5]` đến `[shrink=15]` vào `\begin{frame}[shrink=10]{Tiêu đề}{Phụ đề}`.
- **Hiệu chỉnh lỗi đánh máy rõ ràng ở slide gốc:** Ví dụ khoảng tin cậy bị gõ nhầm cả hai dấu `-` (`22.9 - 1.645 \le \mu \le 22.9 - 1.645`), sửa thành dấu `+` ở cận trên và ghi ngắn `*(đã hiệu chỉnh dấu)*`.

## 4. Hộp học thuật và bảng

- Hộp có sẵn trong `templates/beamer-16x9.tex`: `sdef` (định nghĩa), `sthm` (định lý/công thức), `sex` (ví dụ), `snote` (lưu ý / lệnh Excel).
- Bảng dùng `tabularx` với `\toprule`, `\midrule`, `\bottomrule` và các kiểu cột có sẵn `C` (giữa), `L` (trái), `R` (phải).

## 5. Hoàn tất & kiểm định

Trước bước `sanitize`, khóa `work/glossary.json` và chạy vòng lặp **Đối chiếu nguồn MQM (Reflection) + `check-translation`** theo [semantic-reflection-workflow.md](semantic-reflection-workflow.md) để đảm bảo câu chữ tiếng Việt tự nhiên, giữ đúng thuật ngữ và không sót số liệu.

Chạy `sanitize` + `validate-tex --mode beamer --expected-frames N` cho mọi chunk, sau đó `assemble`, `compile`, `verify --aspect-ratio 16:9` (kiểm tra `expected_pages = 1 + số_slide_gốc`, hoặc `+1` nếu có slide tổng quan) và `render --pages sample` để kiểm tra bằng mắt.
