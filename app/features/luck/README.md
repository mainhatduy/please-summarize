# 🍀 Vận may

| Lệnh | Mô tả |
|---|---|
| `.get_luck` (`.luck`, `.vanmay`) | Roll tier + biểu tượng, lời bình do Gemini viết dựa trên 77 tin nhắn gần nhất |
| `.get_luck_v2` (`.luck2`, `.luck_v2`, `.vanmay2`) | Như trên, kèm sprite pixel art 256×256 sinh bằng model ONNX cục bộ |

- Mỗi lệnh 1 lần/ngày/người (reset 00:00 GMT+7), tính theo giờ gửi lệnh trên Discord. Lịch sử lưu ở `app/database/fortune_history.json` và `fortune_v2_history.json`.
- Ngày 1/1 hằng năm, tính theo giờ gửi lệnh ở GMT+7, cả hai lệnh chỉ gieo Đại Cát (2/3) hoặc Thần Thoại (1/3).
- Tier, biểu tượng và prompt dự phòng nằm trong `service.py`.
- Model `mini-pixel-art` (`m-p1`) nằm trong `model/` (xem `LICENSE`, `NOTICE`). Cấu hình qua `.env`:
  `PIXEL_MODEL_DIR`, `PIXEL_MODEL_VARIANT`, `PIXEL_MAX_QUEUE`, `PIXEL_IDLE_UNLOAD_SECONDS`, `PIXEL_INFERENCE_TIMEOUT_SECONDS`.
