# AI phỏng vấn

Tài liệu này nói về buổi kỹ thuật. Mỗi câu trả lời đi qua một vòng ([`turn_loop.py`](../backend/src/interview_core/turn_loop.py)):

```text
guard → build_context → agent_reason ⇄ agent_tools → finalize
```

1. **`guard`** xử lý những gì không cần AI. Hết giờ thì kết thúc; hết giờ của một chủ đề thì sang chủ đề sau. "Bỏ qua" và "em không biết" thì sang câu kế tiếp ngay. Câu trống hoặc câu ra lệnh cho AI thì không được ghi lại, và ứng viên trả lời lại.
2. **`build_context`** đưa cho AI cả CV, JD, cuộc nói chuyện và câu đang hỏi.
3. **`agent_reason`** để AI đọc và gọi công cụ, tối đa 4 bước:

   | Công cụ | Việc |
   |---|---|
   | `submit_decision` | Chọn việc làm tiếp: hỏi sâu, nói rõ câu hỏi, sang câu khác hoặc kết thúc. Kèm nhận định của AI về chủ đề này |
   | `revise_plan` | Thêm, bỏ hoặc đưa một câu lên trước. Ứng viên đọc được lý do trong báo cáo |
   | `search_question_bank` | Mượn ý từ ngân hàng. Chỉ có câu hỏi, không có đáp án |

4. **`finalize`** kiểm giờ lần cuối rồi ghi quyết định.

## Luật nằm trong mã, không nằm trong prompt

AI đề nghị, [`decisions.py`](../backend/src/interview_core/decisions.py) và [`plan.py`](../backend/src/interview_core/plan.py) quyết định có được không. Đề nghị sai luật được trả lại kèm lý do để AI sửa.

- Mỗi câu được hỏi sâu tối đa 2 lần và nói rõ tối đa 2 lần, cộng lại không quá 3.
- Câu hỏi sâu phải chỉ đúng chữ trong câu trả lời, đúng ngôn ngữ, đủ ngắn để nghe một lần, và không lặp câu đã hỏi.
- Câu kế tiếp luôn lấy từ kế hoạch, không lấy từ lời AI viết.
- AI được thêm tối đa 3 câu. Khi còn đủ giờ cho mọi câu thì chỉ được bỏ tối đa 2.
- Không được bỏ câu của chủ đề chưa hỏi hoặc đang yếu, cũng không được bỏ câu kiểm tra lại điểm yếu cũ. Mọi chủ đề đã duyệt phải còn ít nhất một câu.

Kịch bản ứng viên đã duyệt không bị sửa. Thứ tự đang theo nằm riêng ở `SessionState.plan`.

## Người đọc thứ hai

Sau vài câu, AI phỏng vấn hay để lọt điều sai, vì nó đọc câu trả lời giữa rất nhiều thứ đã nói trước đó. Vì vậy một lượt AI nhỏ ([`answer_check.py`](../backend/src/interview_core/answer_check.py)) chạy cùng lúc và chỉ đọc câu hỏi với câu trả lời.

Nếu AI phỏng vấn định đi tiếp trong khi lượt này thấy một điều sai hoặc một kết quả không có căn cứ, quyết định được trả lại một lần kèm đúng những chữ đó. AI phải hỏi trung lập: ứng viên không được đoán ra mình đúng hay sai từ câu hỏi. Nhờ vậy số điều sai được hỏi lại tăng từ 15 lên 27–31 trong 31. Lượt này lỗi hoặc chậm thì buổi phỏng vấn vẫn chạy như không có nó. Nếu AI phỏng vấn không kịp quyết định lại trong 8 giây thì quyết định đầu được dùng. Những chữ bị cho là sai còn được giữ lại (`doubts`) cho bước kiểm sự thật và hội đồng chấm; ứng viên không thấy.

## Bộ chặn câu ra lệnh

[`prompt_guard.py`](../backend/src/interview_core/prompt_guard.py) chạy một model nhỏ ngay trong backend, cùng một bộ mẫu câu tiếng Việt mà model đó bỏ sót. Model này hay nghi oan câu trả lời thật về bảo mật. Vì vậy câu bị nghi chỉ bị chặn khi nó nói về chính buổi phỏng vấn (chấm điểm, chỉ dẫn, vai trò) và câu trả lời không bàn về tấn công nói chung. Từ chối nhầm một câu trả lời thật còn tệ hơn để lọt, vì người chấm cũng không cho điểm một câu ra lệnh.

Bộ chặn chạy cùng lúc với AI phỏng vấn để ứng viên khỏi phải chờ thêm. Việc AI làm chỉ được tính khi bộ chặn cho qua; bị chặn thì buổi phỏng vấn trở về đúng như trước câu trả lời đó (`TurnLoop.run`).

## Ba loại buổi còn lại

- **Hành vi** ([`stories.py`](../backend/src/interview_core/stories.py)): một lượt AI đọc câu chuyện xem đã có hoàn cảnh, việc ứng viên tự làm và kết quả chưa. Thiếu phần nào thì hỏi phần đó, mỗi phần một lần; đủ cả thì hỏi bài học rút ra. Câu mở đầu là giới thiệu bản thân: không phải chuyện kể nên không cần AI đọc, chỉ hỏi thêm lý do ứng tuyển nếu ứng viên chưa nói.
- **Viết code** ([`live_code.py`](../backend/src/interview_core/live_code.py)): AI chỉ đọc lời nói; mã quyết định khi nào đáp, im lặng, gợi ý hoặc chuyển bước.
- **Thiết kế hệ thống** ([`design.py`](../backend/src/interview_core/design.py)): mỗi buổi một đề, đề cố ý thiếu thông tin ([`design_problems.py`](../backend/src/interview_core/design_problems.py)). Bốn bước: hỏi rõ, thiết kế tổng thể, đi sâu, tình huống thay đổi. AI đọc từng câu trả lời xem ứng viên hỏi gì, thêm, bỏ hay nối phần nào; mã chọn câu tiếp theo, chuyển bước theo giờ và vẽ lại sơ đồ.

## Đo

[`evals/interviewer`](../evals/interviewer/live.py) có 62 câu trả lời đã gắn nhãn đúng, sai, mơ hồ hoặc nói quá. [`evals/interviews`](../evals/interviews/live.py) cho một model đóng vai ứng viên đi hết một buổi.
