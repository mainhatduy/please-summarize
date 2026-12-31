"""
Fortune Service – Random Vận May (Fortune Symbol & Tier)
=========================================================
Mỗi user được roll **1 lần/ngày** (reset 00:00 GMT+7).
Kết quả gồm: Tier (SSS→D), biểu tượng bản mệnh (động vật hoặc rau củ quả), và lời bình do Gemini sinh
dựa trên 77 tin nhắn gần nhất của user trong kênh.
"""

import logging
import random
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta, timezone
from pathlib import Path

from google import genai
from pydantic import BaseModel, Field

from app.core.gemini import GeminiService
from app.core.storage import DATA_DIR, load_json_dict, save_json_dict
from app.features.luck.pixel_art import STOP_WORDS, VIEW_WORDS, extract_words

# ── Cấu hình Tier ─────────────────────────────────────────────────────────────


@dataclass
class Tier:
    name: str  # SSS, S, A, B, C, D
    label: str  # Tên đầy đủ
    weight: int  # Tỷ lệ xuất hiện (tổng = 100)
    symbols: list[str]  # Danh sách biểu tượng bản mệnh (động vật, rau củ quả) kèm emoji
    fortune_msg: str  # Lời bình vận may


TIERS: list[Tier] = [
    Tier(
        name="SSS",
        label="⚡ Thần Thoại",
        weight=5,
        symbols=[
            "🐉 Rồng Phương Đông",
            "🦄 Kỳ Lân Huyền Bí",
            "🦅 Đại Bàng Kim Cương",
            "🦚 Công Hoàng Gia",
            "🐳 Cá Voi Xanh Thần Thánh",
            "🍑 Đào Tiên Bất Tử",
            "🍎 Táo Vàng Thần Thoại",
            "🍇 Nho Kim Cương",
        ],
        fortune_msg=(
            "**Nhân phẩm bùng nổ!** Hôm nay làm gì cũng thắng, bước ra đường là nhặt được tiền.\n"
            "Crush sẽ chủ động nhắn tin cho bạn. 💰🔥"
        ),
    ),
    Tier(
        name="S",
        label="✨ Đại Cát",
        weight=10,
        symbols=[
            "🦁 Sư Tử Hoàng Kim",
            "🐯 Hổ Bạch Tuyết",
            "🦋 Bướm Rồng May Mắn",
            "🦜 Vẹt Vàng Thông Thái",
            "🐬 Cá Heo Thần Tài",
            "🍍 Dứa Hoàng Kim",
            "🥭 Xoài Đại Cát",
            "🍊 Cam Thần Tài",
        ],
        fortune_msg=(
            "**Ngày mới tràn đầy năng lượng!** Mọi việc tiến triển thuận lợi.\n"
            "Crush có thể sẽ rep tin nhắn bạn đó. 😊✨"
        ),
    ),
    Tier(
        name="A",
        label="🌟 Cát Tường",
        weight=14,
        symbols=[
            "🐱 Mèo Thần Tài",
            "🐶 Chó Lục Địa",
            "🦊 Cáo Chân Thành",
            "🦦 Rái Cá Vui Vẻ",
            "🦭 Hải Cẩu Tinh Nghịch",
            "🐼 Gấu Trúc Thong Thả",
            "🍓 Dâu Tây May Mắn",
            "🍒 Anh Đào Rực Rỡ",
            "🍉 Dưa Hấu Ngọt Ngào",
        ],
        fortune_msg=(
            "**Một ngày khá mượt mà!** Chơi game ít gặp tạ, code ít bug hơn thường ngày.\n"
            "Cứ tự tin mà tiến thôi! 🐾"
        ),
    ),
    Tier(
        name="B",
        label="☁️ Bình An",
        weight=50,
        symbols=[
            "🐢 Cụ Rùa Thảnh Thơi",
            "🦥 Lười Biếng Đạt Đạo",
            "🦆 Vịt Vui Vẻ",
            "🐑 Cừu Non Ngơ Ngác",
            "🐇 Thỏ Trắng Bình Yên",
            "🍐 Lê Bình Yên",
            "🥥 Dừa Thong Dong",
            "🍠 Khoai Lang An Nhiên",
        ],
        fortune_msg=(
            "**Cuộc sống êm đềm, không tốt không xấu.**\n"
            "Bình thường là một hạnh phúc. Hôm nay cứ flow theo nhịp cuộc đời thôi! 🌿"
        ),
    ),
    Tier(
        name="C",
        label="⚠️ Hung",
        weight=20,
        symbols=[
            "🦙 Lạc Đà Vô Tri",
            "🦟 Muỗi Phiền Toái",
            "🐒 Khỉ Tấu Hài",
            "🕊️ Bồ Câu Bay Qua Đầu",
            "🐸 Ếch Dự Báo Mưa",
            "🍋 Chanh Chua Chát",
            "🥝 Kiwi Khó Ở",
            "🌶️ Ớt Cay Xé Lòng",
            "🍌 Chuối Thảnh Thơi",
        ],
        fortune_msg=(
            "**Bước xuống giường bằng chân trái rồi...**\n"
            "Cẩn thận đổ vỡ hoặc mất tiền oan. Nhớ nhìn trước nhìn sau khi ra đường! 😬"
        ),
    ),
    Tier(
        name="D",
        label="💀 Đại Hung",
        weight=1,
        symbols=[
            "🪳 Gián Bay Ban Đêm",
            "🐷 Heo Đất Rỗng Ruột",
            "🦈 Cá Mập Mắc Cạn",
            "🐛 Sâu Đen Bất Hạnh",
            "🍈 Dưa Lưới Úng Ruột",
            "🥑 Bơ Bị Bỏ Rơi",
            "🫐 Việt Quất Dập Nát",
        ],
        fortune_msg=(
            '**"Chúa tể hẩm hiu" đã giáng thế!** 💀\n'
            "Khuyến cáo: ở nhà đắp chăn ngủ, đừng làm gì cả. "
            "Tránh xa ví tiền, tránh xa crush, tránh xa mọi quyết định hôm nay."
        ),
    ),
]

_LUCK_TIMEZONE = timezone(timedelta(hours=7))
_NEW_YEAR_TIERS = [tier for tier in TIERS if tier.name in {"S", "SSS"}]

HISTORY_FILE = DATA_DIR / "fortune_history.json"
HISTORY_V2_FILE = DATA_DIR / "fortune_v2_history.json"

_FALLBACK_V2_SPECS: dict[str, list[tuple[str, str]]] = {
    "SSS": [
        ("🐉 Rồng Vàng Thần Thoại", "front-view golden dragon with glowing crown and sparkles"),
        ("💎 Tinh Thể Phượng Hoàng", "front-view phoenix with glowing crystal and diamond"),
        ("👑 Vương Miện Thiên Đế", "front-view golden crown with glowing ruby gem"),
    ],
    "S": [
        ("🦊 Cáo Ngọc Hoàng Kim", "front-view cute golden fox with glowing star"),
        ("🧪 Lọ Thuốc Đại Cát", "front-view red glowing potion bottle with golden sparkles"),
        ("🔑 Chìa Khóa Kho Báu", "three-quarter-view ornate golden key with emerald gem"),
    ],
    "A": [
        ("🐱 Mèo Tinh Anh", "front-view cute cat with blue wizard hat"),
        ("🦋 Bướm Ánh Trăng", "front-view glowing blue butterfly with sparkles"),
        ("🍓 Dâu Tây Ngọt Lành", "front-view bright red strawberry with green leaf"),
    ],
    "B": [
        ("🐢 Rùa Thong Thả", "side-view cute green turtle with wooden shell"),
        ("🦆 Vịt Bình Yên", "side-view cute white duck with tiny orange beak"),
        ("🍄 Nấm Rừng An Nhiên", "front-view cute red mushroom with white spots"),
    ],
    "C": [
        ("🐸 Ếch Ngơ Ngác", "front-view sleepy green frog with tiny crown"),
        ("🍋 Chanh Chua Lè", "front-view yellow lemon with green leaf"),
        ("🛡️ Khiên Gỗ Sứt Mẻ", "front-view cracked wooden shield with iron rim"),
    ],
    "D": [
        ("💀 Đầu Lâu Hẩm Hiu", "front-view cracked skull with glowing purple eyes"),
        ("👻 Hồn Ma Bơ Vơ", "front-view tiny sleepy ghost with blue glow"),
        ("🧪 Bình Độc Vỡ Nát", "front-view cracked dark green bottle with purple slime"),
    ],
}


def _luck_time(requested_at: datetime | None) -> datetime:
    return (requested_at or datetime.now(UTC)).astimezone(_LUCK_TIMEZONE)


def _pick_tier(day: date) -> Tier:
    tiers = _NEW_YEAR_TIERS if (day.month, day.day) == (1, 1) else TIERS
    return random.SystemRandom().choices(tiers, weights=[tier.weight for tier in tiers], k=1)[0]


def _has_rolled_today(history_file: Path, user_id: int, today: date) -> bool:
    raw = load_json_dict(history_file).get(str(user_id))
    if not raw:
        return False
    try:
        # Legacy timestamps have no offset and represent the server's local time.
        return _luck_time(datetime.fromisoformat(raw)).date() == today
    except (TypeError, ValueError):
        return False


def _record_roll(history_file: Path, user_id: int, local_time: datetime) -> None:
    history = load_json_dict(history_file)
    history[str(user_id)] = local_time.isoformat()
    save_json_dict(history_file, history)


class _FortuneV2Payload(BaseModel):
    symbol: str = Field(description="1 emoji followed by a creative Vietnamese fortune symbol name")
    pixel_prompt: str = Field(
        description=(
            "Short 4-9 word English pixel-art sprite phrase starting with a view word "
            "(front-view, three-quarter-view, side-view, or top-down)"
        )
    )
    fortune_msg: str = Field(description="2-3 witty Vietnamese fortune sentences")


@dataclass
class FortuneResult:
    """Result returned by `.get_luck`."""

    tier: Tier | None
    symbol: str
    fortune_msg: str = ""  # Lời bình do Gemini sinh
    already_rolled: bool = False


@dataclass
class FortuneV2Spec:
    """Generated symbol, pixel-art prompt, and fortune text for `.get_luck_v2`."""

    tier: Tier
    symbol: str
    pixel_prompt: str
    fortune_msg: str
    used_fallback: bool = False


class FortuneService(GeminiService):
    """Xử lý logic random vận may theo ngày cho cả `.get_luck` và `.get_luck_v2`."""

    log = logging.getLogger("bot.fortune")

    def __init__(
        self,
        client: genai.Client | None = None,
        history_file: str | Path | None = None,
        history_v2_file: str | Path | None = None,
    ) -> None:
        super().__init__(client)
        self.history_file = Path(history_file or HISTORY_FILE)
        self.history_v2_file = Path(history_v2_file or HISTORY_V2_FILE)

    # ── `.get_luck` ──────────────────────────────────────────────────────────

    def generate_fortune_msg(self, tier: Tier, symbol: str, messages: list[str]) -> str:
        """Gọi Gemini sinh lời bình vận may dựa trên tin nhắn thực của user."""
        if not messages:
            return tier.fortune_msg

        chat_log = "\n".join(messages)
        # Bỏ emoji ở đầu biểu tượng ("🍑 Đào Tiên Bất Tử" -> "Đào Tiên Bất Tử")
        symbol_name = symbol.split(maxsplit=1)[1] if len(symbol.split()) > 1 else symbol
        prompt = (
            f"Bạn là nhà tiên tri hài hước trên Discord.\n"
            f"User vừa roll được Tier **{tier.name}** ({tier.label.strip()}) – {symbol_name} bản mệnh.\n"
            f"Dựa vào các tin nhắn gần đây của user dưới đây, hãy viết 2-3 câu luận giải vận may HÔM NAY cho họ.\n"
            f"Phong cách: hài hước, dí dỏm, có thể khen hoặc chọc nhẹ. Viết bằng tiếng Việt. Không cần chào hỏi.\n"
            f"Tier {tier.name} có nghĩa: {tier.fortune_msg.split(chr(10))[0]}\n\n"
            f"Tin nhắn gần đây của user:\n{chat_log}\n\n"
            f"Luận giải vận may:"
        )
        return self._generate_or(prompt, fallback=tier.fortune_msg)

    def roll(
        self,
        user_id: int,
        messages: list[str] | None = None,
        *,
        requested_at: datetime | None = None,
    ) -> FortuneResult:
        """Roll vận may cho user (1 lần/ngày) kèm lời bình dựa trên ``messages``."""
        local_time = _luck_time(requested_at)
        today = local_time.date()
        if _has_rolled_today(self.history_file, user_id, today):
            return FortuneResult(tier=None, symbol="", already_rolled=True)

        tier = _pick_tier(today)
        symbol = random.SystemRandom().choice(tier.symbols)
        fortune_msg = self.generate_fortune_msg(tier, symbol, messages or [])
        _record_roll(self.history_file, user_id, local_time)
        return FortuneResult(tier=tier, symbol=symbol, fortune_msg=fortune_msg)

    # ── `.get_luck_v2` ───────────────────────────────────────────────────────

    def has_rolled_v2_today(self, user_id: int, *, requested_at: datetime | None = None) -> bool:
        """Return True if the user already completed `.get_luck_v2` today."""
        return _has_rolled_today(self.history_v2_file, user_id, _luck_time(requested_at).date())

    def record_v2_roll(self, user_id: int, *, requested_at: datetime | None = None) -> None:
        """Record today's `.get_luck_v2` roll for the user."""
        _record_roll(self.history_v2_file, user_id, _luck_time(requested_at))

    @staticmethod
    def roll_v2_tier(*, requested_at: datetime | None = None) -> Tier:
        """Sample a luck tier using the configured tier weights."""
        return _pick_tier(_luck_time(requested_at).date())

    @staticmethod
    def _validate_pixel_prompt(prompt: str, vocab_words: frozenset[str] | None) -> str | None:
        """Keep only known vocabulary tokens and ensure enough content words remain."""
        tokens = extract_words(prompt)
        if vocab_words is not None:
            tokens = [word for word in tokens if word in vocab_words]
        tokens = tokens[:12]
        content_words = [w for w in tokens if w not in VIEW_WORDS and w not in STOP_WORDS]
        return " ".join(tokens) if len(content_words) >= 2 else None

    def generate_v2_spec(
        self,
        tier: Tier,
        messages: list[str],
        vocab_words: Iterable[str] | None = None,
    ) -> FortuneV2Spec:
        """Generate a dynamic symbol, vocabulary-safe pixel prompt, and fortune text.

        Falls back to curated symbol/prompt pairs when Gemini fails or the prompt
        does not contain enough words known to the pixel model.
        """
        vocab_set = frozenset(vocab_words) if vocab_words is not None else None
        fallback_symbol, fallback_prompt = random.SystemRandom().choice(
            _FALLBACK_V2_SPECS.get(tier.name, _FALLBACK_V2_SPECS["B"])
        )

        chat_log = (
            "\n".join(messages) if messages else "(User chưa có tin nhắn gần đây trong kênh.)"
        )
        prompt = (
            "Bạn là nhà tiên tri pixel-art hài hước trên Discord.\n"
            f"User vừa roll được Tier **{tier.name}** ({tier.label.strip()}) "
            f"(ý nghĩa gốc: {tier.fortune_msg.split(chr(10))[0]}).\n\n"
            "Hãy dựa vào tin nhắn gần đây của user và mức độ may/xui của Tier để SÁNG TẠO MỚI:\n"
            "1. `symbol`: 1 emoji phù hợp + tên biểu tượng/linh vật/vật phẩm bản mệnh bằng tiếng Việt "
            "(2-5 từ, độc đáo, hài hước, gắn với ngữ cảnh chat hoặc tính cách user, không lặp lại kiểu cũ nhàm chán).\n"
            "2. `pixel_prompt`: Cụm danh từ tiếng Anh đơn giản dài 4-9 từ để mô tả ĐÚNG 1 sprite 16x16 "
            "cho biểu tượng đó. Bắt buộc bắt đầu bằng một góc nhìn (`front-view`, `three-quarter-view`, "
            "`side-view`, hoặc `top-down`), dùng từ vựng tiếng Anh phổ thông (màu sắc + tính từ + danh từ "
            "vật thể/sinh vật RPG/đồ ăn/động vật dễ vẽ, ví dụ: "
            "`front-view cute golden cat with glowing crown`, "
            "`three-quarter-view cracked rusty shield with green moss`).\n"
            "3. `fortune_msg`: 2-3 câu luận giải vận may HÔM NAY bằng tiếng Việt, hài hước, dí dỏm, "
            "không chào hỏi, liên hệ khéo tới biểu tượng vừa tạo và tin nhắn user.\n\n"
            f"Tin nhắn gần đây của user:\n{chat_log}"
        )

        try:
            payload = _FortuneV2Payload.model_validate_json(
                self._generate(prompt, schema=_FortuneV2Payload)
            )
        except Exception as error:
            self.log.error("Lỗi Gemini khi tạo spec v2: %s", error, exc_info=True)
            return FortuneV2Spec(
                tier=tier,
                symbol=fallback_symbol,
                pixel_prompt=fallback_prompt,
                fortune_msg=tier.fortune_msg,
                used_fallback=True,
            )

        pixel_prompt = self._validate_pixel_prompt(payload.pixel_prompt, vocab_set)
        if pixel_prompt is None:
            self.log.warning(
                "Prompt '%s' không đủ từ trong vocab, dùng prompt fallback.", payload.pixel_prompt
            )
        return FortuneV2Spec(
            tier=tier,
            symbol=payload.symbol.strip() or fallback_symbol,
            pixel_prompt=pixel_prompt or fallback_prompt,
            fortune_msg=payload.fortune_msg.strip() or tier.fortune_msg,
            used_fallback=pixel_prompt is None,
        )
