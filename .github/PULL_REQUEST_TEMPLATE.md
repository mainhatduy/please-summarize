## Mô tả

<!-- Thay đổi gì và vì sao? Liên kết issue nếu có: Closes #123 -->

## Feature liên quan

<!-- Ví dụ: tarot, gacha, hoặc "khung bot" -->

## Loại thay đổi

- [ ] Feature mới
- [ ] Sửa lỗi
- [ ] Cải thiện feature có sẵn
- [ ] Tài liệu / hạ tầng

## Checklist

- [ ] `uv run ruff check .` và `uv run ruff format --check .` sạch
- [ ] `uv run pytest` pass
- [ ] Có test cho logic mới (`tests/features/<ten_feature>/`)
- [ ] Mọi lệnh mới có `brief` (và `usage` nếu có tham số)
- [ ] Không gọi Gemini / mạng / file lớn trực tiếp trong event loop
- [ ] Cập nhật `README.md` của feature (và `.env.example` nếu thêm cấu hình)
- [ ] Đã thử trên Discord bằng tài khoản phụ (ghi lại cách thử bên dưới)

## Cách thử
