# 📝 Tóm tắt & trò chuyện

Thu thập tin nhắn trong kênh rồi nhờ Gemini tóm tắt hoặc đặt câu hỏi "drama".

| Lệnh | Mô tả |
|---|---|
| `.tomtat [n] [@user]` (`.sum_msgs`) | Tóm tắt n tin nhắn gần nhất (mặc định 50, tối đa 500) |
| `.tomtat_time [giờ] [@user]` (`.sum_time`) | Tóm tắt tin nhắn trong n giờ qua (tối đa 12) |
| `.cau_hoi` | Đặt 1 câu hỏi drama/thả thính cho 1 người vừa chat trong 4 giờ qua |

- Cooldown 60s/người cho cả 3 lệnh. Bỏ qua tin nhắn bot, lệnh và tin không có chữ.
- Prompt nằm ở `prompt.py`.
