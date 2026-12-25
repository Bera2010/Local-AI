---
description: Quy tắc dùng multi-agent cho task song song và bắt buộc review độc lập bằng agent Claude sonnet trước mỗi gate/spec/output.
---

# Quy tắc Multi-Agent & Independent sonnet Review Gate

## 1. Review độc lập bằng Agent sonnet trước khi qua bước tiếp theo
- **Mọi `output`, `gate`, và `spec`** trước khi được chấp nhận hoặc dùng để chuyển sang bước/phase tiếp theo **bắt buộc phải được review độc lập** bởi một subagent riêng biệt sử dụng model **sonnet**:
  - Mặc định: `Model: "Claude sonnet (High)"`
  - Cho spec/gate kiến trúc phức tạp hoặc rủi ro cao: `Model: "Claude sonnet (XHigh)"`
  - Cho kiểm tra output nhẹ, phạm vi nhỏ: `Model: "Claude sonnet (Medium)"`
- **Nguyên tắc độc lập**:
  - Không tự review kết quả do chính agent thực thi tạo ra.
  - Khởi tạo subagent reviewer riêng (ví dụ `TypeName: "research"` cho review chỉ đọc, `Role: "sonnet Independent Reviewer"`).
  - Cung cấp cho reviewer: yêu cầu gốc, tiêu chí pass/fail, và nội dung đầy đủ (hoặc đường dẫn file) của `spec`/`gate`/`output` — không chỉ đưa bản tóm tắt thiên lệch của agent thực thi.

## 2. Tiêu chí & Định dạng kết quả Review
Reviewer sonnet phải kiểm tra tối thiểu:
- Đúng và đủ theo yêu cầu gốc / spec trước đó.
- Tính nhất quán, edge cases, giả định chưa được kiểm chứng, lỗ hổng logic hoặc rủi ro kỹ thuật.
- Chất lượng, tính khả thi và bằng chứng xác minh (nếu có).

Kết quả review trả về theo cấu trúc:
- `VERDICT`: `PASS` | `PASS_WITH_NOTES` | `FAIL`
- `FINDINGS`: danh sách phát hiện gắn nhãn `BLOCKER`, `MAJOR`, hoặc `MINOR`, kèm vị trí/bằng chứng cụ thể.
- `REQUIRED_FIXES`: danh sách việc bắt buộc phải sửa (nếu có `BLOCKER`/`MAJOR`).

## 3. Quy tắc chặn (Gating Rule)
- **Chỉ được chuyển sang bước tiếp theo** khi reviewer sonnet trả về `PASS` (hoặc `PASS_WITH_NOTES` và không còn `BLOCKER`/`MAJOR`).
- Nếu kết quả là `FAIL`:
  1. Khắc phục toàn bộ các mục `BLOCKER` và `MAJOR`.
  2. Gửi lại bản đã sửa cho subagent reviewer sonnet để review lại.
  3. Lặp lại cho đến khi đạt `PASS`.
- Khi báo cáo cho người dùng, nêu rõ trạng thái review (`PASS` / `FAIL`) của từng `spec`, `gate`, hoặc `output` quan trọng và tóm tắt các lưu ý chính (nếu có).

## 4. Phạm vi áp dụng
- Áp dụng bắt buộc cho mọi `spec`, `gate`, deliverable/output chính, và các task có thể song song hóa.
- Không cần kích hoạt multi-agent/reviewer sonnet cho các câu hỏi trả lời nhanh 1 bước hoặc chỉnh sửa nhỏ lẻ không ảnh hưởng đến spec/gate/luồng chính.
