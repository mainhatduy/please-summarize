# 🎬 Tự động tải media

Không có lệnh: bot lắng nghe mọi tin nhắn và tự xử lý link.

- **TikTok** (`tiktok.com`, `vm.`/`vt.tiktok.com`, `tt.site`): tải qua TikWM API, dự phòng bằng `yt-dlp`.
  Video gửi dạng file; slideshow gửi ảnh theo lô 10 ảnh.
- **Facebook Reel** (`facebook.com/reel/...`, `facebook.com/share/r/...`): tải bằng `yt-dlp`, không dùng cookie.
- `video.py` chuyển H.265 → H.264 và nén về dưới ~10 MB bằng FFmpeg; file quá lớn thì gửi link.
- Reaction ⏳ trong lúc xử lý, ✅ khi xong, ❌ khi lỗi. Cần cài **FFmpeg/ffprobe**.
