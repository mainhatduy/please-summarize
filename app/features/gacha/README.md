# ⚔️ Gacha

Quay vật phẩm hằng ngày, dùng đồ để đánh / đầu độc / trói / trộm của nhau, sưu tầm và xếp hạng.

| Lệnh | Mô tả |
|---|---|
| `.gacha` (`.quay`) | Quay 1 vật phẩm (1 lần/ngày, rương tối đa 10 món) |
| `.sd <vật phẩm> [@người]` (`.sudung`, `.use`) | Dùng vật phẩm, Gemini kể lại diễn biến |
| `.tui_do [@user]` (`.td`, `.inventory`, `.ruong`) | Xem rương, máu, trạng thái |
| `.bxh_gacha` (`.bxh`) | Bảng xếp hạng |
| `.luat_gacha` (`.luatgacha`) | Luật chơi |

- **Thêm vật phẩm:** thêm `Item(...)` vào độ hiếm phù hợp trong `items.py`. Loại tác dụng (`kind`) mới
  cần xử lý trong `GachaService._apply` và có test.
- Dữ liệu người chơi lưu ở `app/database/gacha_data.json`.
