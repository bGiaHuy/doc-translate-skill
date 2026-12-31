# doc-translate-skill

**AI Agent Skill & Python CLI (`doctranslate`) dành cho sinh viên, giảng viên, kỹ sư và đội ngũ làm học liệu — dịch bộ slide (`.ppt`, `.pptx`, `.pdf`) và tài liệu học thuật sang LaTeX PDF sắc nét (slide Beamer 16:9 đối chiếu 1-1 hoặc giáo trình A4) mà không vỡ công thức toán, không mất bố cục và không sinh nội dung AI slop.**

![Version](https://img.shields.io/badge/version-0.2.0-1B365D)
![Python](https://img.shields.io/badge/python-3.10%2B-3776AB)
![Tests](https://img.shields.io/badge/pytest-18%2F18%20passed-2E7D32)
![License](https://img.shields.io/badge/license-MIT-D97706)
![Platforms](https://img.shields.io/badge/platforms-Windows%20%7C%20macOS%20%7C%20Linux-0F5257)

- **Trạng thái dự án:** `v0.2.0` (chưa phát hành bản GitHub Release đóng gói sẵn — cài trực tiếp từ mã nguồn hoặc qua `npx skills add`).
- **Nền tảng hỗ trợ:** Windows, macOS, Linux (Python `3.10+`).
- **Giấy phép:** [MIT](LICENSE).
- **Cài nhanh từ nguồn:** `git clone https://github.com/bGiaHuy/doc-translate-skill.git` hoặc `npx skills add bGiaHuy/doc-translate-skill`.

---

## Bằng chứng trực quan

Ba ảnh dưới đây được kết xuất trực tiếp bằng lệnh `python examples/generate_demo_assets.py` từ hai tài liệu mẫu gốc không bản quyền trong thư mục [`examples/`](examples/) (`Tectonic` + `PyMuPDF`, `150 DPI`, `0` lỗi `Overfull`, `0` trang trắng, `0` ký tự lỗi font `PUA`):

| Trang bìa Slide Beamer 16:9 (`demo-slide-cover.png`) | Slide nội dung 2 cột + công thức & TikZ (`demo-slide-content.png`) |
| :---: | :---: |
| ![Trang bìa slide Beamer 16:9 minh họa bởi doc-translate-skill](docs/images/demo-slide-cover.png) | ![Slide nội dung 2 cột với hộp định lý, công thức LaTeX và biểu đồ TikZ](docs/images/demo-slide-content.png) |
| *`templates/beamer-16x9.tex`: tỷ lệ `1.778` (`16:9`), `2` trang, `1` mục lục bookmark, `overfull=(0,0)`.* | *Hộp `sthm`/`sdef` sắc nét, công thức OLS/MSE bằng LaTeX và chú thích căn giữa ngay dưới biểu đồ.* |

| Trang nội dung Giáo trình LaTeX A4 (`demo-textbook-page.png`) |
| :---: |
| ![Trang giáo trình LaTeX A4 minh họa định nghĩa, định lý, bảng booktabs và lưu ý](docs/images/demo-textbook-page.png) |
| *`templates/textbook-book.tex`: tỷ lệ `0.707` (`A4`), `4` trang (bìa, mục lục, chương 1), `oneside,openany` không sinh trang trắng, `overfull=(0,0)`.* |

---

## Giới thiệu ngắn

Khi dịch tài liệu học thuật bằng công cụ thông thường hoặc trích xuất chữ thuần túy bằng `get_text()`, các file `.ppt`/`.pptx`/`.pdf` chứa công thức **MathType / Symbol** rất dễ bị vỡ ký tự (`U+F000..U+F0FF`), xáo trộn bố cục, rớt bảng hoặc bị mô hình AI tóm lược sai lệch so với bản gốc.

**`doc-translate-skill`** kết hợp quy trình hướng dẫn chuẩn cho AI Agent ([`SKILL.md`](SKILL.md)) với bộ CLI Python gọn nhẹ (`doctranslate`) để đọc trực tiếp ảnh từng trang bằng vision, bảo toàn tỷ lệ **1 slide gốc = 1 slide dịch**, tự động làm sạch và kiểm định mã LaTeX trước khi xuất PDF.

---

## Tính năng chính

- **2 chế độ xuất bản chuẩn học thuật:** Slide trình chiếu **LaTeX Beamer 16:9 (1-1)** ([`templates/beamer-16x9.tex`](templates/beamer-16x9.tex)) và Giáo trình **LaTeX Book A4** ([`templates/textbook-book.tex`](templates/textbook-book.tex)) hỗ trợ đầy đủ tiếng Việt.
- **Pipeline nhập liệu thông minh (`ingest`):** Tự sắp xếp tự nhiên, loại bỏ file trùng lặp theo `SHA-256`, chuyển đổi `.ppt`/`.pptx`/`.docx` qua LibreOffice headless, ghép PDF gốc kèm bookmark mục lục, xuất ảnh PNG theo từng batch (`manifest.json`) và tùy chọn trích ảnh raster gốc.
- **Làm sạch & kiểm tra LaTeX tự động (`sanitize` / `validate-tex`):** Xóa ký tự PUA rác, chuyển Unicode toán/emoji sang LaTeX **chỉ bên ngoài** khối math, chèn `\par\vspace{3pt}` để tránh chú thích bám ngang cạnh ảnh, bọc ngoặc nhọn cho `[...]` trong tiêu đề `tcolorbox`, kiểm tra cân bằng môi trường và đếm đúng số `\begin{frame}`.
- **Ghép và biên dịch ổn định (`assemble` / `compile`):** Tự động dò `tectonic`, `xelatex` hoặc `lualatex`; bắt đúng mã thoát thực tế (tránh lỗi giả do cảnh báo `Fontconfig` trên PowerShell Windows) và đếm cảnh báo `Overfull \hbox/\vbox`.
- **Kiểm định PDF & kết xuất mẫu (`verify` / `render`):** Kiểm tra số trang, tỷ lệ khung (`16:9`, `4:3`, `a4`), bookmark TOC, trang trắng, ký tự lỗi `PUA` và xuất PNG trang mẫu để kiểm tra trực quan.
- **Vòng lặp ngữ nghĩa 4 bước & `check-translation`:** Quy trình **Glossary → Draft theo đoạn → Đối chiếu nguồn MQM (TEaR Reflection) → Refine** ([`references/semantic-reflection-workflow.md`](references/semantic-reflection-workflow.md)) chống văn dịch máy (*translationese*) cứng/khó hiểu; lệnh `doctranslate check-translation` tự kiểm tra bảo toàn số liệu, tuân thủ `glossary.json`, phát hiện cụm từ dịch máy, câu quá dài và chặn nếu còn lỗi MQM `critical`/`major` chưa sửa.
- **Quy tắc chống AI slop:** Bắt buộc giữ nguyên nghĩa, số liệu, công thức và hình minh họa; gom tài liệu tham khảo xuống cuối sách; khi tạo bản rút gọn luôn giữ nguyên bản đầy đủ.

---

## Cách bắt đầu

### Yêu cầu hệ thống

- **Bắt buộc:** Python `3.10+` và gói runtime `PyMuPDF>=1.24,<2`.
- **Tùy chọn theo tác vụ:**
  - **LibreOffice** (`soffice`): cần khi đầu vào là `.ppt`, `.pptx` hoặc `.docx`.
  - **Tectonic**, **XeLaTeX** hoặc **LuaLaTeX**: cần khi biên dịch file `.tex` sang PDF (truyền `--tectonic-path` hoặc biến môi trường `TECTONIC_PATH` nếu `tectonic` chưa có trong `PATH`).

### Cài đặt CLI từ mã nguồn (chỉ cài runtime dependency)

```bash
git clone https://github.com/bGiaHuy/doc-translate-skill.git
cd doc-translate-skill
pip install -e .
# Hoặc chỉ cài dependency khi chạy trực tiếp scripts/cli.py:
pip install -r requirements.txt
```

### Cài làm skill cho AI Agent

```bash
# Cách 1: qua skills CLI (Antigravity, Claude Code, Codex, Cursor, ...)
npx skills add bGiaHuy/doc-translate-skill

# Cách 2: copy thủ công vào thư mục skill của agent (ví dụ ~/.agents/skills/doc-translate-skill)
```

Kiểm tra môi trường sau khi cài:

```bash
doctranslate doctor
# hoặc: python scripts/cli.py doctor
```

---

## Cách sử dụng

### 1. Gọi trực tiếp qua AI Agent

Sau khi cài skill, bạn có thể ra lệnh tự nhiên:

- *"Dùng `doc-translate-skill` dịch toàn bộ slide trong thư mục `./slides` sang PDF Beamer 16:9 tiếng Việt theo đúng tỷ lệ 1-1, giữ nguyên biểu đồ gốc và kiểm định PDF trước khi gửi."*
- *"Gộp các file tài liệu trong `./course_notes` thành một giáo trình LaTeX A4 đầy đủ bằng tiếng Việt, không bỏ sót nội dung và gom toàn bộ tài liệu tham khảo xuống cuối."*

### 2. Chạy từng bước bằng CLI `doctranslate`

```bash
# Bước 1: Loại trùng SHA-256, convert Office -> PDF, ghép PDF gốc, xuất PNG + manifest.json
doctranslate ingest ./slides --out-dir ./work --extract-images --dpi 150 --batch-size 10

# Bước 2: (Agent lập ./work/glossary.json, dịch nháp theo đoạn -> ./work/chunks/d01_b01.tex,
#         rồi đối chiếu nguồn MQM -> ./work/reviews/d01_b01_mqm.json)
doctranslate check-translation --source ./work/source_d01_b01.txt \
  --target ./work/chunks/d01_b01.tex --glossary ./work/glossary.json \
  --review-log ./work/reviews/d01_b01_mqm.json

# Bước 3: Làm sạch và kiểm tra chunk LaTeX
doctranslate sanitize ./work/chunks/d01_b01.tex --in-place --assets-root ./work
doctranslate validate-tex ./work/chunks/d01_b01.tex --mode beamer --expected-frames 10 --assets-root ./work

# Bước 4: Ghép vào template master và biên dịch PDF
doctranslate assemble --chunks-dir ./work/chunks --manifest ./work/manifest.json \
  --mode beamer --title "Tên học phần" --subtitle "Bộ slide tiếng Việt 16:9" \
  --author "Đơn vị" --out ./work/output.tex
doctranslate compile ./work/output.tex --engine auto

# Bước 5: Kiểm định PDF và xuất ảnh mẫu để soi trực quan
doctranslate verify ./work/output.pdf --aspect-ratio 16:9 --min-toc 1
doctranslate render ./work/output.pdf --out-dir ./work/preview --pages sample --dpi 150
```

Trên Linux/macOS, nếu máy không có font `Segoe UI`, thêm `--font "Noto Sans"` hoặc `--font "DejaVu Sans"` khi chạy `doctranslate assemble`.

Chi tiết từng chế độ xem thêm tại [`references/slide-beamer-workflow.md`](references/slide-beamer-workflow.md), [`references/textbook-latex-workflow.md`](references/textbook-latex-workflow.md), [`references/semantic-reflection-workflow.md`](references/semantic-reflection-workflow.md) và [`references/quality-and-pitfalls.md`](references/quality-and-pitfalls.md).

---

## Giới hạn và tích hợp

- **Phần mềm bên ngoài:** CLI không đóng gói sẵn LibreOffice hay bộ máy TeX. Người dùng cần cài LibreOffice để chuyển `.ppt/.pptx/.docx` và cài Tectonic/XeLaTeX/LuaLaTeX để biên dịch PDF.
- **Dịch thuật nội dung:** Bộ CLI Python chịu trách nhiệm xử lý file, làm sạch, kiểm tra, ghép, biên dịch và kiểm định. Bước đọc ảnh PNG và dịch ngữ nghĩa do **AI Agent** (mô hình có khả năng đọc ảnh/vision) thực hiện — bản thân CLI không gọi API bên thứ ba và không yêu cầu API key riêng.
- **Tính năng chưa hỗ trợ:** Chưa hỗ trợ OCR chữ viết tay trên ảnh scan mờ; chưa hỗ trợ xuất ngược từ LaTeX sang `.pptx` hoặc `.docx` có thể chỉnh sửa; chưa có cơ chế tự động tải file từ Google Drive (cần tải về máy trước khi chạy `ingest`).
- **Font mặc định:** Hai template đặt mặc định `Segoe UI` và `Consolas` (sẵn có trên Windows); người dùng Linux/macOS cần truyền cờ `--font` tương ứng.

---

## Dữ liệu và quyền riêng tư

- **CLI `doctranslate` chạy 100% cục bộ** trên máy người dùng: mọi thao tác đọc file, loại trùng SHA-256, chuyển đổi LibreOffice, kết xuất PNG, biên dịch LaTeX và kiểm định PDF đều ghi tại thư mục đầu ra (`--out-dir`) do bạn chỉ định.
- CLI **không** thu thập telemetry, **không** gửi file hay dữ liệu ra máy chủ ngoài.
- Khi sử dụng cùng AI Agent để dịch nội dung, văn bản và ảnh PNG của từng trang sẽ được gửi qua mô hình AI do bạn cấu hình trong công cụ agent đó (không đi qua bất kỳ hạ tầng riêng nào của repository này).

---

## Thông tin cho người đóng góp

- **Công nghệ chính:** Python `3.10+`, `PyMuPDF`, `argparse`, `pytest`, LaTeX (`beamer`, `book`, `fontspec`, `babel`, `tcolorbox`, `booktabs`, `tikz`).
- **Cài đặt môi trường phát triển và chạy kiểm thử:**

```bash
pip install -e ".[dev]"
python -m pytest -v
```

- **Tái tạo ảnh demo trong `docs/images/`:**

```bash
python examples/generate_demo_assets.py
# Thêm --tectonic-path <đường_dẫn> nếu tectonic chưa có trong PATH
```

- **Báo lỗi hoặc đóng góp:** Mở Issue hoặc gửi Pull Request tại [github.com/bGiaHuy/doc-translate-skill](https://github.com/bGiaHuy/doc-translate-skill).

---

## Credits và giấy phép

- **Tác giả:** Gia Huy Bùi ([`bGiaHuy`](https://github.com/bGiaHuy)).
- **Công cụ & thư viện sử dụng / tương thích:** [PyMuPDF](https://pymupdf.readthedocs.io/), [LibreOffice](https://www.libreoffice.org/), [Tectonic](https://tectonic-typesetting.github.io/), XeLaTeX / LuaLaTeX, LaTeX `beamer`, `tcolorbox`, `booktabs`, `tabularx` và `tikz`.
- **Giấy phép:** Phát hành theo giấy phép [MIT](LICENSE).
