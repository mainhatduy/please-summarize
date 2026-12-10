# 🎵 Nhạc

Phát audio YouTube (qua `yt-dlp` + FFmpeg) trong cuộc gọi thoại, có hàng đợi.

| Lệnh | Mô tả |
|---|---|
| `.play <tên bài/link>` | Vào voice (nếu chưa) và phát / thêm vào hàng đợi |
| `.next` (`.skip`) | Chuyển bài tiếp theo |
| `.queue` | Xem hàng đợi |
| `.join` | Vào cuộc gọi thoại |
| `.leave` (`.stop`) | Rời cuộc gọi thoại |

- Cần cài **FFmpeg**. Bot tự rời voice khi ở một mình quá 5 giây.
- Trạng thái hàng đợi chỉ nằm trong bộ nhớ (mất khi restart).
