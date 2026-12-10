# Đóng góp cho Please Summarize

Cảm ơn bạn muốn đóng góp! Bot được chia thành các **feature** độc lập. Mỗi feature là một thư mục
trong `app/features/` và được bot **tự động load**. Thêm tính năng mới không cần sửa code ở chỗ khác.

## Cài đặt môi trường

```bash
uv sync --group dev          # Python 3.11+, cài dependencies + công cụ dev
uv run pre-commit install    # hook: ruff + test trước khi commit
cp .env.example .env         # điền DISCORD_TOKEN, GEMINI_API_KEY
```

Cần cài thêm **FFmpeg** nếu bạn đụng tới feature `music` hoặc `media`.

## Cấu trúc dự án

```
app/
  main.py               # entry point: python -m app.main
  core/                 # hạ tầng dùng chung, không phụ thuộc Discord
    config.py           # cấu hình từ .env (pydantic-settings)
    gemini.py           # GeminiService: client dùng chung + _generate / _generate_or
    storage.py          # đọc/ghi JSON an toàn trong app/database/
  bot/                  # khung bot
    client.py           # Bot: load features, điều phối lệnh
    feature.py          # lớp Feature + tự phát hiện/load features
    help.py             # .help tự sinh từ các feature
    helpers.py          # tiện ích Discord: cooldown, gửi tin dài, reaction...
  features/
    <ten_feature>/
      __init__.py       # async def setup(bot): tạo service + add_cog
      cog.py            # lệnh Discord (lớp con của Feature)
      service.py        # logic nghiệp vụ, KHÔNG import discord
      README.md         # lệnh, cấu hình, dữ liệu của feature
    _template/          # feature mẫu để copy (không được load)
tests/
  bot/                  # test "hợp đồng" áp dụng cho MỌI feature
  features/<ten_feature>/
  ai/                   # test gọi Gemini thật (chỉ chạy khi push)
```

## Thêm một feature mới

1. **Copy template**
   ```bash
   cp -r app/features/_template app/features/ten_feature
   cp -r tests/features/_template tests/features/ten_feature
   ```
   Tên thư mục: chữ thường, `snake_case`, không bắt đầu bằng `_`.
2. **Đổi import** `app.features._template` → `app.features.ten_feature` trong các file vừa copy,
   đổi tên lớp `TemplateCog` / `TemplateService`.
3. **Viết logic trong `service.py`**: thuần Python, dễ test. Gọi Gemini thì kế thừa `GeminiService`.
4. **Viết lệnh trong `cog.py`**: mỗi lệnh dùng `@commands.command(...)` với:
   - `name` (+ `aliases` nếu cần) — không được trùng với feature khác,
   - `brief` — **bắt buộc**, là dòng mô tả trong `.help`,
   - `usage` — tham số, ví dụ `"<câu hỏi>"` hoặc `"[@user]"`.
   Đặt `title` (emoji + tên nhóm) và `help_order` cho lớp Cog.
5. **Cập nhật `README.md`** của feature và thêm test trong `tests/features/ten_feature/`.
6. Chạy kiểm tra (bên dưới). Bot sẽ tự load feature, `.help` tự có lệnh mới.

Feature không có lệnh mà chỉ phản ứng với tin nhắn? Dùng `@commands.Cog.listener()` `on_message`
như `features/media/cog.py`, và nhớ bỏ qua tin của chính bot (`is_own_message`) và kênh không được
phép (`in_allowed_channel`).

## Quy ước

- **Không chặn event loop.** Gọi Gemini, HTTP đồng bộ, ffmpeg, đọc file lớn… phải qua
  `await asyncio.to_thread(...)` (hoặc API async).
- **Service không import `discord`**; cog chỉ đọc input → gọi service → gửi kết quả.
- **Trạng thái** (hàng đợi, khoá "đang xử lý"...) là thuộc tính của Cog, không dùng biến global.
- **Dữ liệu lưu lâu dài** ghi vào `app/database/` qua `app.core.storage` (thư mục đã gitignore).
  Dữ liệu tĩnh đi kèm feature (bảng tra cứu, model) để trong thư mục feature.
- **Gemini lỗi thì vẫn trả lời được**: luôn có câu dự phòng (`_generate_or(prompt, fallback=...)`).
- Tin nhắn gửi Discord tối đa ~1900 ký tự: dùng `send_long` / `replace_message` trong `app.bot.helpers`.
- Code theo Ruff (`line-length = 100`). Nội dung hiển thị cho người dùng viết bằng tiếng Việt.
- Thêm dependency? Cập nhật cả `pyproject.toml` (rồi `uv lock`) **và** `requirements.txt` (Docker dùng file này).
- Cấu hình mới: thêm vào `app/core/config.py` và `.env.example`.

## Bật/tắt feature

Đặt trong `.env` danh sách tên thư mục feature muốn tắt, cách nhau bởi dấu phẩy:

```env
DISABLED_FEATURES=gacha,music
```

Feature lỗi khi load sẽ bị bỏ qua (có log lỗi), các feature khác vẫn chạy.

## Kiểm tra trước khi gửi PR

```bash
uv run ruff check .
uv run ruff format --check .
uv run pytest                 # unit test + test hợp đồng cho mọi feature
uv run pytest tests/ai -m ai  # tuỳ chọn: gọi Gemini thật, tốn quota
```

`tests/bot/test_features.py` tự kiểm tra mọi feature: load được, có `title`, mọi lệnh có `brief`,
không trùng tên lệnh, `.help` liệt kê đủ lệnh. Feature mới tự động được kiểm tra.

## Gửi Pull Request

- Tạo nhánh từ `main`: `feat/<ten>`, `fix/<ten>`...
- Commit theo dạng `feat(tarot): ...`, `fix(media): ...`.
- Điền mẫu PR. Một PR nên gói gọn trong một feature nếu có thể.

> ⚠️ Đây là self-bot, vi phạm Điều khoản của Discord. Chỉ thử nghiệm bằng tài khoản phụ.
