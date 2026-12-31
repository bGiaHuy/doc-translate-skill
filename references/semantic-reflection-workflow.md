# Quy trình Dịch Ngữ Nghĩa & Phản Chiếu Đối Chiếu Nguồn (TEaR / MQM)

Tài liệu này bổ sung vòng lặp kiểm định **ngữ nghĩa và độ tự nhiên tiếng Việt** cho `doc-translate-skill`, khắc phục hiện tượng *translationese* (bản dịch đúng ngữ pháp nhưng cứng, tối nghĩa, bám chặt cú pháp tiếng Anh).

## Cơ sở nghiên cứu & tham chiếu thiết kế

Quy trình được tổng hợp từ các bài báo và hệ thống dịch học thuật/agentic tiêu biểu:

- **TEaR** (*Translate, Estimate, and Refine* — Feng et al., *Findings of NAACL 2025*, `arXiv:2402.16379`): tách rõ 3 pha dịch nháp → tự đánh giá lỗi (estimation) → tinh chỉnh có mục tiêu (refinement), cải thiện chất lượng rõ rệt so với dịch 1 lượt.
- **GEMBA-MQM** (Kocmi & Federmann, 2023): đánh giá bản dịch không cần reference theo khung **MQM** (gắn nhãn vị trí lỗi, nhóm lỗi `accuracy`/`fluency`/`terminology`/`coherence` và mức nghiêm trọng `minor`/`major`/`critical`).
- **Document-Level MT with LLMs** (Wang et al., *EMNLP 2023*, `arXiv:2304.02210`): cấp ngữ cảnh liên câu/đoạn để giữ mạch đại từ, liên từ và tính nhất quán thuật ngữ.
- **TransAgents** (Wu et al., *EMNLP 2024 Demo*, `arXiv:2405.11804`) & **DelTA** (*ICLR 2025*): mô hình đa vai (Translator → Reviewer/Editor) và bộ nhớ thuật ngữ nhất quán cho tài liệu dài.
- **Hệ sinh thái skill thực chiến:** Andrew Ng's [`translation-agent`](https://github.com/andrewyng/translation-agent) (Draft → Reflection → Refine), **PDFMathTranslate / BabelDOC** (giữ nguyên bố cục/công thức + glossary injection), và hướng dẫn giảm *wrong-direction translationese* Anh → Việt (đặc biệt trong bối cảnh tài liệu chuyên ngành như **VLSP 2025**).

---

## Vòng lặp bắt buộc 4 giai đoạn

### Giai đoạn 0 — Khóa ngữ cảnh & Bảng thuật ngữ (`work/glossary.json`)

Trước khi dịch trang 1, đọc lướt **Title, Abstract, Section headings** và các thuật ngữ xuất hiện lặp lại để tạo `work/glossary.json`:

```json
{
  "audience_mode": "researcher",
  "keep_english": [
    "EfficientNet",
    "Transfer Learning",
    "ImageNet",
    "AdvProp",
    "Noisy Student",
    "backpropagation",
    "overfitting",
    "backbone",
    "baseline",
    "ablation study",
    "fine-tuning",
    "throughput"
  ],
  "canonical_map": {
    "deep learning": "học sâu",
    "data augmentation": "tăng cường dữ liệu",
    "confusion matrix": "ma trận nhầm lẫn"
  },
  "forbidden_calques": [
    "một cách đáng kể",
    "được thực hiện bởi",
    "đóng một vai trò quan trọng",
    "như đã được đề cập ở trên",
    "có khả năng để"
  ]
}
```

- **`audience_mode: "researcher"`** (dịch bài báo khoa học cho sinh viên/lab AI/CS): ưu tiên giữ nguyên các thuật ngữ chuyên ngành phổ biến trong `keep_english` thay vì gượng ép Việt hóa hoặc mở ngoặc dịch lặp.
- **`audience_mode: "textbook"`** (giáo trình nhập môn): dịch chuẩn tiếng Việt theo `canonical_map`, có thể kèm tiếng Anh trong ngoặc ở **lần xuất hiện đầu tiên** của chương.
- Mọi chunk hoặc subagent song song **bắt buộc** nạp chung một file `glossary.json`.

### Giai đoạn 1 — Dịch nháp theo ngữ cảnh đoạn (Discourse-Aware Draft)

- **Không dịch từng câu tách rời hoặc word-by-word.** Đọc trọn một đoạn (kèm 2–3 câu cuối của đoạn liền trước) để xử lý chính xác đại từ (*it, this approach, they*), phép tỉnh lược và quan hệ nhân–quả (*however, consequently, in contrast*).
- Bảo toàn nguyên vẹn **số liệu, công thức toán, biến số, đơn vị, citation, tên riêng, tên dataset/model**.
- Ưu tiên **tách câu tiếng Anh dài (40–60 từ)** thành 2 câu tiếng Việt gãy gọn, rõ chủ ngữ – vị ngữ.

### Giai đoạn 2 — Phản chiếu & Đối chiếu nguồn từng đoạn theo tiêu chí MQM (BẮT BUỘC)

Thực hiện trên **một lượt đọc tách biệt** (nếu tài liệu dài, giao cho subagent **Reviewer độc lập** thay vì cùng lượt vừa dịch xong). Đọc song song **Đoạn gốc (EN)** ↔ **Bản nháp (VI)** và chấm theo 4 trục MQM:

1. **Accuracy (Chính xác ngữ nghĩa):** Có bỏ sót ý, thêm ý bịa, đảo ngược phủ định/so sánh, hay sai số liệu/điều kiện toán học không?
2. **Fluency & De-translationese (Tự nhiên, dễ đọc):** Đọc *riêng* bản tiếng Việt (che bản gốc) — người trong ngành có hiểu ngay sau 1 lần đọc không? Kiểm tra và sửa:
   - Câu bị động rườm rà (*"được đề xuất bởi..."*, *"được thực hiện bởi..."*, *"được chứng minh là..."*).
   - Chuỗi danh từ hóa ngược kiểu tiếng Anh (*"the improvement of the classification performance of the proposed method"*).
   - Mệnh đề quan hệ lồng nhau nhiều lớp (`which ... that ... where ...`).
   - Cụm sáo rỗng dịch máy (`forbidden_calques`).
3. **Terminology (Nhất quán thuật ngữ):** Khớp đúng `keep_english` và `canonical_map` trong `glossary.json`; không đổi cách gọi giữa chương 1 và chương 5.
4. **Coherence (Mạch logic liên đoạn):** Liên từ chuyển ý phản ánh đúng logic gốc; không đứt mạch giữa đoạn dẫn nhập, bảng và nhận xét.

Lưu kết quả phản chiếu vào `work/reviews/<chunk_id>_mqm.json`:

```json
{
  "chunk_id": "p01_p05",
  "issues": [
    {
      "severity": "major",
      "category": "fluency",
      "location": "p02_b04",
      "issue": "Câu bị động dài 62 từ, bám chặt cú pháp EN ('was evaluated by adopting...').",
      "suggestion": "Tách thành 2 câu chủ động, giữ nguyên thuật ngữ Transfer Learning.",
      "resolved": true
    },
    {
      "severity": "minor",
      "category": "terminology",
      "location": "p04_b02",
      "issue": "Dịch cứng 'ablation study' thành 'nghiên cứu cắt bỏ'.",
      "suggestion": "Giữ nguyên 'ablation study' theo glossary researcher.",
      "resolved": true
    }
  ]
}
```

### Giai đoạn 3 — Tinh chỉnh có mục tiêu (Refine) & Kiểm tra tự động

- **Chỉ sửa đúng các đoạn bị gắn cờ** (không viết lại toàn bộ làm xô lệch bố cục hoặc đánh rơi số liệu/LaTeX).
- Sau khi sửa xong, cập nhật `"resolved": true` trong file `_mqm.json`.
- Chạy lệnh kiểm tra tự động:

```bash
python scripts/cli.py check-translation \
  --source ./work/source_p01_p05.txt \
  --target ./work/chunks/p01_p05.tex \
  --glossary ./work/glossary.json \
  --review-log ./work/reviews/p01_p05_mqm.json
```

Chỉ chuyển sang `sanitize` / `compile` khi `check-translation` trả về `"ok": true` (mọi lỗi `critical` và `major` đã xử lý xong, không mất số liệu, không lệch glossary).

---

## Ví dụ Before (Translationese) → After (Tự nhiên, dễ đọc)

| Dạng lỗi | Câu gốc (EN) | Bản dịch máy khó hiểu (Before) | Bản đã qua Reflection (After) |
| :--- | :--- | :--- | :--- |
| Bị động dài + danh từ hóa | *The effectiveness of our approach has been evaluated by utilizing a real-world dataset, showing that a significant improvement is achieved.* | Hiệu quả của cách tiếp cận của chúng tôi đã được đánh giá bằng cách sử dụng một tập dữ liệu thế giới thực, cho thấy rằng một sự cải thiện đáng kể đã được đạt được. | Chúng tôi đánh giá phương pháp trên bộ dữ liệu thực địa và thấy kết quả cải thiện rõ rệt. |
| Câu ghép quá dài | *Although ADAM is widely adopted due to its fast convergence, it exhibits inferior generalization compared to SGD when trained on noisy in-situ weed images with limited batch sizes.* | Mặc dù ADAM được áp dụng rộng rãi do sự hội tụ nhanh của nó, nó thể hiện khả năng khái quát hóa kém hơn so với SGD khi được huấn luyện trên các hình ảnh cỏ dại tại chỗ bị nhiễu với kích thước lô hạn chế. | Dù ADAM phổ biến nhờ hội tụ nhanh, nó lại kém generalization hơn SGD trên ảnh cỏ dại thực địa có nhiễu. Sự chênh lệch càng rõ khi batch size nhỏ. |
| Dịch cưỡng ép thuật ngữ ML | *We conduct an ablation study using pre-trained weights and data augmentation to mitigate overfitting.* | Chúng tôi tiến hành một nghiên cứu cắt bỏ bằng cách sử dụng các trọng số được huấn luyện trước và tăng cường dữ liệu để giảm thiểu sự quá khớp. | Chúng tôi chạy ablation study với pre-trained weights và data augmentation để hạn chế overfitting. |
| Đảo ngược phủ định / sắc thái | *Unlike existing baselines, the proposed model fails to degrade under severe occlusion.* | Khác với các đường cơ sở hiện có, mô hình đề xuất không thể suy giảm khi bị che khuất nghiêm trọng. | Khác với các baseline hiện có, mô hình đề xuất không bị suy giảm mạnh dù vật thể bị che khuất nhiều. |
