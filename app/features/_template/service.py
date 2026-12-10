"""Logic nghiệp vụ của feature.

Quy ước: service KHÔNG import discord, để test được bằng pytest thuần.
Cần Gemini? Kế thừa ``app.core.gemini.GeminiService`` và gọi ``self._generate_or(prompt, fallback)``.
Cần lưu dữ liệu? Dùng ``app.core.storage.load_json_dict`` / ``save_json_dict`` với file trong
``DATA_DIR`` (thư mục app/database, đã được gitignore).
"""

import random


class TemplateService:
    def __init__(self, rng: random.Random | None = None) -> None:
        self._rng = rng or random.SystemRandom()

    def pick(self, raw: str) -> str | None:
        """Chọn ngẫu nhiên 1 lựa chọn trong chuỗi ``"a | b | c"``; ``None`` nếu không có."""
        options = [part.strip() for part in raw.split("|") if part.strip()]
        return self._rng.choice(options) if options else None
