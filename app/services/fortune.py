"""
Fortune Service – Random Vận May (Fortune Symbol & Tier)
=========================================================
Mỗi user được roll **1 lần/ngày** (reset 00:00 theo giờ server).
Kết quả gồm: Tier (SSS→D), biểu tượng bản mệnh (động vật hoặc rau củ quả), và lời bình do Gemini sinh
dựa trên 77 tin nhắn gần nhất của user trong kênh.
"""

import json
import logging
import os
import random
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from google import genai
from google.genai import types
from pydantic import BaseModel, Field

from app.core.config import Config
from app.services.pixel_art import VIEW_WORDS, extract_words

log = logging.getLogger("bot.fortune")

# ── Cấu hình Tier ─────────────────────────────────────────────────────────────


@dataclass
class Tier:
    name: str  # SSS, S, A, B, C, D
    label: str  # Tên đầy đủ
    weight: int  # Tỷ lệ xuất hiện (tổng = 100)
    color: int  # Màu Discord Embed (hex int)
    symbols: list[str]  # Danh sách biểu tượng bản mệnh (động vật, rau củ quả) kèm emoji
    fortune_msg: str  # Lời bình vận may


TIERS: list[Tier] = [
    Tier(
        name="SSS",
        label="⚡ Thần Thoại",
        weight=5,
        color=0xFFD700,  # Vàng kim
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
        color=0xFFA500,  # Cam vàng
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
        color=0x00CED1,  # Xanh ngọc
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
        color=0x7289DA,  # Discord blurple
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
        color=0xE67E22,  # Cam đỏ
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
        color=0x2F3136,  # Xám xịt đen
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

# Danh sách tier và trọng số để dùng cho random.choices
_TIER_WEIGHTS = [t.weight for t in TIERS]


# ── Cooldown tracker (JSON File Persistence) ──────────────────────────────────
_DB_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "database",
)
HISTORY_FILE = os.path.join(_DB_DIR, "fortune_history.json")
HISTORY_V2_FILE = os.path.join(_DB_DIR, "fortune_v2_history.json")

_V2_PROMPT_STOP_WORDS = frozenset(
    {"with", "a", "an", "the", "in", "of", "on", "and", "colors", "it", "its", "at", "to"}
)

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


def _load_json_history(history_file: str | Path) -> dict[str, str]:
    path = Path(history_file)
    if not path.exists():
        return {}
    try:
        with path.open(encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception as e:
        log.error("[fortune] Lỗi khi load history file %s: %s", path, e)
        return {}


def _save_json_history(history_file: str | Path, history: dict[str, str]) -> None:
    path = Path(history_file)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8") as f:
            json.dump(history, f, indent=4, ensure_ascii=False)
    except Exception as e:
        log.error("[fortune] Lỗi khi save history file %s: %s", path, e)


def _has_rolled_today(history: dict[str, str], user_id: int, today: date) -> bool:
    user_key = str(user_id)
    if user_key not in history:
        return False
    try:
        last_roll_dt = datetime.fromisoformat(history[user_key])
        return last_roll_dt.date() == today
    except Exception as e:
        log.error("[fortune] Lỗi khi parse thời gian roll cũ của user %s: %s", user_id, e)
        return False


def load_history() -> dict[str, str]:
    """Load daily fortune history for `.get_luck`."""
    return _load_json_history(HISTORY_FILE)


def save_history(history: dict[str, str]) -> None:
    """Persist daily fortune history for `.get_luck`."""
    _save_json_history(HISTORY_FILE, history)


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

    tier: Tier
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


class FortuneService:
    """Xử lý logic random vận may theo ngày cho cả `.get_luck` và `.get_luck_v2`."""

    def __init__(
        self,
        client: genai.Client | None = None,
        history_file: str | Path | None = None,
        history_v2_file: str | Path | None = None,
    ) -> None:
        """Initialize the fortune service with Gemini client and history paths.

        Args:
            client: Optional pre-configured Gemini client (mainly for tests).
            history_file: Path to `.get_luck` daily history JSON file.
            history_v2_file: Path to `.get_luck_v2` daily history JSON file.
        """
        self.client = client or genai.Client(api_key=Config.GEMINI_API_KEY)
        self.model = Config.MODEL_NAME
        self.history_file = str(history_file or HISTORY_FILE)
        self.history_v2_file = str(history_v2_file or HISTORY_V2_FILE)

    def has_rolled_v2_today(self, user_id: int) -> bool:
        """Check whether a user has already completed `.get_luck_v2` today.

        Args:
            user_id: Discord user ID.

        Returns:
            True if a v2 roll timestamp for today exists in history.
        """
        history = _load_json_history(self.history_v2_file)
        return _has_rolled_today(history, user_id, date.today())

    def record_v2_roll(self, user_id: int) -> None:
        """Record today's `.get_luck_v2` roll timestamp for the user.

        Args:
            user_id: Discord user ID.
        """
        history = _load_json_history(self.history_v2_file)
        history[str(user_id)] = datetime.now().isoformat()
        _save_json_history(self.history_v2_file, history)

    @staticmethod
    def roll_v2_tier() -> Tier:
        """Sample a luck tier using the configured tier weights.

        Returns:
            Selected ``Tier`` dataclass instance.
        """
        return random.SystemRandom().choices(TIERS, weights=_TIER_WEIGHTS, k=1)[0]

    @staticmethod
    def _validate_pixel_prompt(
        prompt: str,
        vocab_words: set[str] | frozenset[str] | None,
    ) -> str | None:
        """Keep only known vocabulary tokens and ensure enough content words remain."""
        tokens = extract_words(prompt)
        if not tokens:
            return None
        if vocab_words is not None:
            tokens = [word for word in tokens if word in vocab_words]
        tokens = tokens[:12]
        content_words = [
            word for word in tokens if word not in VIEW_WORDS and word not in _V2_PROMPT_STOP_WORDS
        ]
        if len(content_words) < 2:
            return None
        return " ".join(tokens)

    @staticmethod
    def _pick_fallback_v2_spec(tier: Tier) -> tuple[str, str]:
        candidates = _FALLBACK_V2_SPECS.get(tier.name, _FALLBACK_V2_SPECS["B"])
        return random.SystemRandom().choice(candidates)

    def generate_v2_spec(
        self,
        tier: Tier,
        messages: list[str],
        vocab_words: Iterable[str] | None = None,
    ) -> FortuneV2Spec:
        """Generate a dynamic symbol, vocabulary-safe pixel prompt, and fortune text.

        Args:
            tier: Rolled luck tier for the user.
            messages: Up to 77 recent messages from the user in the current channel.
            vocab_words: Allowed lowercase English vocabulary words for the pixel
                model. When provided, invalid prompts fall back to curated prompts.

        Returns:
            ``FortuneV2Spec`` ready for image synthesis and Discord formatting.
        """
        vocab_set = frozenset(vocab_words) if vocab_words is not None else None
        fallback_symbol, fallback_prompt = self._pick_fallback_v2_spec(tier)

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
            response = self.client.models.generate_content(
                model=self.model,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=_FortuneV2Payload,
                ),
            )
            raw_text = (response.text or "").strip()
            payload = _FortuneV2Payload.model_validate_json(raw_text)
            symbol = payload.symbol.strip() or fallback_symbol
            fortune_msg = payload.fortune_msg.strip() or tier.fortune_msg
            validated_prompt = self._validate_pixel_prompt(payload.pixel_prompt, vocab_set)
            if validated_prompt is None:
                log.warning(
                    "[fortune_v2] Prompt '%s' không đủ từ trong vocab, dùng prompt fallback.",
                    payload.pixel_prompt,
                )
                return FortuneV2Spec(
                    tier=tier,
                    symbol=symbol,
                    pixel_prompt=fallback_prompt,
                    fortune_msg=fortune_msg,
                    used_fallback=True,
                )
            return FortuneV2Spec(
                tier=tier,
                symbol=symbol,
                pixel_prompt=validated_prompt,
                fortune_msg=fortune_msg,
                used_fallback=False,
            )
        except Exception as e:
            log.error("[fortune_v2] Lỗi Gemini khi tạo spec v2: %s", e, exc_info=True)
            return FortuneV2Spec(
                tier=tier,
                symbol=fallback_symbol,
                pixel_prompt=fallback_prompt,
                fortune_msg=tier.fortune_msg,
                used_fallback=True,
            )

    def generate_fortune_msg(self, tier: Tier, symbol: str, messages: list[str]) -> str:
        """Gọi Gemini sinh lời bình vận may dựa trên tin nhắn thực của user."""
        if not messages:
            return tier.fortune_msg  # fallback về text cứng nếu không có tin nhắn

        chat_log = "\n".join(messages)
        # Tách bỏ emoji ở đầu biểu tượng (ví dụ "🍑 Đào Tiên Bất Tử" -> "Đào Tiên Bất Tử")
        symbol_name = " ".join(symbol.split()[1:]) if len(symbol.split()) > 1 else symbol
        prompt = (
            f"Bạn là nhà tiên tri hài hước trên Discord.\n"
            f"User vừa roll được Tier **{tier.name}** ({tier.label.strip()}) – {symbol_name} bản mệnh.\n"
            f"Dựa vào các tin nhắn gần đây của user dưới đây, hãy viết 2-3 câu luận giải vận may HÔM NAY cho họ.\n"
            f"Phong cách: hài hước, dí dỏm, có thể khen hoặc chọc nhẹ. Viết bằng tiếng Việt. Không cần chào hỏi.\n"
            f"Tier {tier.name} có nghĩa: {tier.fortune_msg.split(chr(10))[0]}\n\n"
            f"Tin nhắn gần đây của user:\n{chat_log}\n\n"
            f"Luận giải vận may:"
        )
        try:
            response = self.client.models.generate_content(
                model=self.model,
                contents=prompt,
            )
            result = response.text.strip() if response.text else ""
            return result or tier.fortune_msg
        except Exception as e:
            log.error(f"[fortune] Lỗi Gemini: {e}", exc_info=True)
            return tier.fortune_msg  # fallback

    def roll(self, user_id: int, messages: list[str] | None = None) -> FortuneResult:
        """Roll vận may cho user.

        Args:
            user_id: ID Discord của user.
            messages: Danh sách tin nhắn gần nhất của user (tối đa 77).
                      Nếu None/rỗng, dùng fortune_msg mặc định của Tier.
        """
        today = date.today()
        history = _load_json_history(self.history_file)
        user_key = str(user_id)

        if _has_rolled_today(history, user_id, today):
            return FortuneResult(tier=None, symbol="", already_rolled=True)  # type: ignore[arg-type]

        secure_random = random.SystemRandom()
        tier: Tier = secure_random.choices(TIERS, weights=_TIER_WEIGHTS, k=1)[0]
        symbol: str = secure_random.choice(tier.symbols)
        fortune_msg = self.generate_fortune_msg(tier, symbol, messages or [])

        history[user_key] = datetime.now().isoformat()
        _save_json_history(self.history_file, history)
        return FortuneResult(
            tier=tier, symbol=symbol, fortune_msg=fortune_msg, already_rolled=False
        )

    def get_embed(self, result: FortuneResult, author_name: str) -> dict:
        """Trả về dict tham số để tạo discord.Embed từ FortuneResult.

        Caller tạo embed từ dict này, ví dụ:
            embed = discord.Embed(**service.get_embed(result, name))
        """
        tier = result.tier
        return {
            "title": f"🎲 Vận May Hôm Nay Của {author_name}",
            "description": (
                f"**Tier:** {tier.label}\n"
                f"**Biểu tượng bản mệnh:** {result.symbol}\n\n"
                f"{result.fortune_msg}"
            ),
            "color": tier.color,
        }
