"""
Danh Hiệu Service – Trao danh hiệu hằng ngày cho cả nhóm
=========================================================
Gemini đọc chat 24 giờ qua và trao cho mỗi thành viên tích cực một danh hiệu hài hước.

Mỗi kênh (group chat) chỉ mở được **1 lần/ngày** (reset 00:00 theo giờ server):
ai gõ lệnh trước thì người đó mở, những người khác trong ngày sẽ bị từ chối.
"""

import json
import logging
import os
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from google import genai
from google.genai import types
from pydantic import BaseModel, Field, ValidationError

from app.core.config import Config

log = logging.getLogger("bot.danh_hieu")

_DB_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "database",
)
DANH_HIEU_FILE = os.path.join(_DB_DIR, "danh_hieu_history.json")

MAX_MEMBERS = 10  # Số người tối đa được trao danh hiệu mỗi lần
MIN_MESSAGES = 5  # Ít hơn số tin này thì không đủ dữ liệu để trao
MAX_CHAT_CHARS = 60_000  # Giới hạn độ dài log gửi cho Gemini


class TitleAward(BaseModel):
    name: str = Field(description="Tên người dùng, đúng y như trong danh sách thành viên")
    title: str = Field(description="Danh hiệu ngắn 2-7 từ, bắt đầu bằng 1 emoji phù hợp")
    reason: str = Field(description="1 câu lý do hài hước, dựa trên chuyện thật trong chat")


class TitlePayload(BaseModel):
    awards: list[TitleAward]


@dataclass
class DailyStatus:
    used: bool
    by_name: str | None = None
    by_id: int | None = None
    at: datetime | None = None
    jump_url: str | None = None


class DanhHieuService:
    """Sinh danh hiệu bằng Gemini và khoá lượt dùng theo kênh mỗi ngày."""

    def __init__(self, data_file: str | Path = DANH_HIEU_FILE, client: genai.Client | None = None):
        self.data_file = Path(data_file)
        self._client = client
        self.model = Config.MODEL_NAME

    @property
    def client(self) -> genai.Client:
        if self._client is None:
            self._client = genai.Client(api_key=Config.GEMINI_API_KEY)
        return self._client

    # ── Persistence ──────────────────────────────────────────────────────────

    def _load(self) -> dict[str, dict]:
        if not self.data_file.exists():
            return {}
        try:
            with self.data_file.open(encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else {}
        except Exception as e:
            log.error("[danh_hieu] Lỗi khi load %s: %s", self.data_file, e)
            return {}

    def _save(self, data: dict[str, dict]) -> None:
        try:
            self.data_file.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.data_file.with_suffix(".tmp")
            with tmp.open("w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
            os.replace(tmp, self.data_file)
        except Exception as e:
            log.error("[danh_hieu] Lỗi khi save %s: %s", self.data_file, e)

    # ── Khoá theo ngày ───────────────────────────────────────────────────────

    def status(self, channel_id: int, today: date | None = None) -> DailyStatus:
        record = self._load().get(str(channel_id))
        if not record:
            return DailyStatus(used=False)
        try:
            at = datetime.fromisoformat(record["at"])
        except (KeyError, ValueError):
            return DailyStatus(used=False)
        if at.date() != (today or date.today()):
            return DailyStatus(used=False)
        return DailyStatus(
            used=True,
            by_name=record.get("by_name"),
            by_id=record.get("by_id"),
            at=at,
            jump_url=record.get("jump_url"),
        )

    def mark_used(
        self,
        channel_id: int,
        user_id: int,
        user_name: str,
        jump_url: str | None = None,
        now: datetime | None = None,
    ) -> None:
        data = self._load()
        data[str(channel_id)] = {
            "at": (now or datetime.now()).isoformat(),
            "by_id": user_id,
            "by_name": user_name,
            "jump_url": jump_url,
        }
        self._save(data)

    # ── Sinh danh hiệu ───────────────────────────────────────────────────────

    @staticmethod
    def pick_members(messages: list[tuple[str, str]], limit: int = MAX_MEMBERS) -> list[str]:
        """Chọn những người nói nhiều nhất (tối đa ``limit``) từ list ``(name, content)``."""
        counts: dict[str, int] = {}
        for name, _ in messages:
            counts[name] = counts.get(name, 0) + 1
        return [n for n, _ in sorted(counts.items(), key=lambda kv: kv[1], reverse=True)][:limit]

    def generate(self, messages: list[tuple[str, str]]) -> list[TitleAward]:
        """Gọi Gemini trao danh hiệu. ``messages`` theo thứ tự thời gian cũ → mới.

        Raise ``RuntimeError`` nếu Gemini lỗi hoặc trả về dữ liệu không dùng được.
        """
        members = self.pick_members(messages)
        if not members:
            return []

        chat_log = "\n".join(f"{name}: {content}" for name, content in messages)
        if len(chat_log) > MAX_CHAT_CHARS:
            chat_log = chat_log[-MAX_CHAT_CHARS:]

        prompt = (
            "Bạn là MC lễ trao giải cuối ngày của một group chat bạn bè trên Discord.\n"
            "Đọc chat 24 giờ qua dưới đây và trao cho MỖI thành viên trong danh sách đúng 1 danh hiệu.\n"
            "Yêu cầu:\n"
            "- `title`: bắt đầu bằng 1 emoji, 2-7 từ tiếng Việt, hài hước, cụ thể theo hành vi THẬT "
            "trong chat (ví dụ: '🌙 Cú Đêm 3h Sáng', '🍜 Thánh Rủ Ăn', '👀 Vua Seen Không Rep'). "
            "Không trùng danh hiệu giữa các người.\n"
            "- `reason`: 1 câu ngắn (tối đa 25 từ) nêu bằng chứng từ chat, chọc nhẹ, không xúc phạm.\n"
            "- `name`: chép y nguyên tên trong danh sách thành viên.\n"
            "- Sắp xếp người có danh hiệu ấn tượng nhất lên đầu.\n\n"
            f"Danh sách thành viên: {', '.join(members)}\n\n"
            f"Chat 24 giờ qua:\n{chat_log}"
        )
        try:
            response = self.client.models.generate_content(
                model=self.model,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=TitlePayload,
                ),
            )
            payload = TitlePayload.model_validate_json((response.text or "").strip())
        except (ValidationError, ValueError) as e:
            raise RuntimeError(f"Gemini trả về dữ liệu không hợp lệ: {e}") from e
        except Exception as e:
            raise RuntimeError(f"Lỗi Gemini: {e}") from e

        allowed = {m.casefold(): m for m in members}
        seen: set[str] = set()
        awards: list[TitleAward] = []
        for award in payload.awards:
            key = award.name.strip().casefold()
            if key not in allowed or key in seen or not award.title.strip():
                continue
            seen.add(key)
            awards.append(
                TitleAward(
                    name=allowed[key], title=award.title.strip(), reason=award.reason.strip()
                )
            )
        if not awards:
            raise RuntimeError("Gemini không trao được danh hiệu hợp lệ nào")
        return awards

    # ── Định dạng ────────────────────────────────────────────────────────────

    @staticmethod
    def format_awards(awards: list[TitleAward], opener_name: str, message_count: int) -> str:
        lines = [
            "## 🏅 Danh hiệu hôm nay",
            f"-# {message_count} tin nhắn · 24 giờ qua · mở bởi {opener_name}",
        ]
        for award in awards:
            lines.append("")
            lines.append(f"### {award.title}  ·  {award.name}")
            if award.reason:
                lines.append(f"> {award.reason}")
        return "\n".join(lines)

    @staticmethod
    def format_already_used(status: DailyStatus) -> str:
        when = status.at.strftime("%H:%M") if status.at else "?"
        text = (
            f"🔒 Danh hiệu hôm nay đã được **{status.by_name or 'ai đó'}** mở lúc {when} rồi.\n"
            "Mỗi ngày cả nhóm chỉ được mở 1 lần, quay lại sau **00:00** nhé! 🌙"
        )
        if status.jump_url:
            text += f"\n-# 📜 Xem lại bảng danh hiệu: {status.jump_url}"
        return text
