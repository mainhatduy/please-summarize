"""
Gacha Service – Quay vật phẩm, đánh nhau & sưu tầm
====================================================
- Mỗi user được ``.gacha`` **1 lần/ngày** (reset 00:00 theo giờ server).
- Rương chứa tối đa ``BAG_SIZE`` món; rương đầy thì không quay được.
- Mỗi người có ``MAX_HP`` ❤️ (hồi đầy mỗi ngày). Vật phẩm là "hành động":
  gậy để đánh, thuốc độc để đầu độc, dây để trói... Bị hạ gục thì nằm
  bất tỉnh một lúc và kẻ ra đòn nhặt được 1 món trong rương.
- Đồ càng hiếm thì tác dụng càng mạnh/rộng (nhiều mục tiêu, xuyên khiên, cả nhóm).
- Gemini kể lại diễn biến khi dùng đồ, bám theo chuyện cả nhóm đang nói.

Bảo hiểm (pity): ``PITY_THRESHOLD`` lượt liên tiếp không ra Sử Thi+ thì lượt
cuối chắc chắn ra Sử Thi hoặc Huyền Thoại.
"""

import json
import logging
import os
import random
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

from google import genai

from app.core.config import Config

log = logging.getLogger("bot.gacha")

MAX_HP = 3
BAG_SIZE = 10
KO_MINUTES = 60  # Thời gian bất tỉnh sau khi bị hạ gục
PITY_THRESHOLD = 10

NameOf = Callable[[int], str | None]

# ── Vật phẩm ──────────────────────────────────────────────────────────────────

# Loại tác dụng
HOSTILE_KINDS = frozenset({"damage", "salt", "poison", "tie", "steal", "trap"})
PASSIVE_KINDS = frozenset({"shield", "phoenix"})


@dataclass(frozen=True)
class Item:
    name: str  # Emoji + tên
    verb: str  # Động từ hành động, hiển thị trong rương
    desc: str  # Mô tả công dụng
    kind: str
    target: str = "one"  # self | any (mình hoặc 1 người) | one | many | all
    power: int = 1  # Sát thương / số ❤️ hồi / số phút / số lượt
    max_targets: int = 1
    pierce: bool = False  # Xuyên khiên
    accuracy: float = 1.0
    stun: int = 0  # Số phút choáng kèm theo đòn đánh
    rarest: bool = False  # steal: lấy món hiếm nhất
    floor: str = ""  # luck: độ hiếm tối thiểu cho lượt quay tới
    cleanse: str = ""  # heal: "" | "poison" | "all"


@dataclass(frozen=True)
class Rarity:
    key: str
    label: str
    stars: str
    weight: int  # Tỷ lệ (tổng = 100)
    points: int  # Điểm sưu tầm cho mỗi món khác nhau
    items: tuple[Item, ...]


RARITIES: tuple[Rarity, ...] = (
    Rarity(
        key="L",
        label="🟡 Huyền Thoại",
        stars="✦✦✦✦✦",
        weight=2,
        points=50,
        items=(
            Item(
                "⚡ Búa Sấm Sét",
                "Giáng sét",
                "Giáng 3 ❤️ lên 1 người, xuyên khiên — hạ gục ngay lập tức",
                "damage",
                power=3,
                pierce=True,
            ),
            Item(
                "🐉 Rồng Lửa Thức Giấc",
                "Thiêu rụi",
                "Rồng phun lửa: mọi người chơi khác mất 1 ❤️",
                "damage",
                target="all",
            ),
            Item(
                "👑 Vương Miện Bạo Chúa",
                "Ra lệnh",
                "Ra lệnh trói tất cả người chơi khác trong 60 phút",
                "tie",
                target="all",
                power=60,
            ),
            Item(
                "🧧 Lì Xì Không Đáy",
                "Phát lì xì",
                "Mọi người chơi khác (còn chỗ trong rương) nhận 1 món Ít Gặp",
                "gift_all",
                target="all",
            ),
            Item(
                "🪶 Lông Phượng Hoàng",
                "Hồi sinh",
                "Bị động: khi bị hạ gục thì hồi sinh tại chỗ, không rơi đồ",
                "phoenix",
                target="self",
            ),
            Item(
                "🧿 Quả Cầu Tiên Tri",
                "Tiên tri",
                "Lượt quay tới chắc chắn ra Huyền Thoại",
                "luck",
                target="self",
                floor="L",
            ),
        ),
    ),
    Rarity(
        key="E",
        label="🟣 Sử Thi",
        stars="✦✦✦✦✧",
        weight=8,
        points=20,
        items=(
            Item(
                "🏹 Cung Tên Xuyên Giáp",
                "Bắn",
                "Bắn 2 ❤️ vào 1 người, xuyên khiên",
                "damage",
                power=2,
                pierce=True,
            ),
            Item(
                "🧨 Bó Pháo Tết",
                "Châm ngòi",
                "Nổ tung: tối đa 3 người bị tag mất 1 ❤️",
                "damage",
                target="many",
                max_targets=3,
            ),
            Item(
                "🦠 Bình Dịch Hạch",
                "Rải dịch",
                "Đầu độc tối đa 3 người bị tag",
                "poison",
                target="many",
                max_targets=3,
            ),
            Item(
                "⛓️ Xích Sắt Ngục Tối",
                "Xích lại",
                "Xích 1 người trong 3 giờ: không quay, không dùng đồ được",
                "tie",
                power=180,
            ),
            Item(
                "🧴 Bình Máu Lớn",
                "Ban phước",
                "Hồi đầy ❤️ và giải mọi trạng thái cho mình hoặc tối đa 3 người bị tag",
                "heal",
                target="many_or_self",
                max_targets=3,
                power=MAX_HP,
                cleanse="all",
            ),
            Item(
                "🍀 Cỏ Bốn Lá",
                "Cầu may",
                "Lượt quay tới chắc chắn ra Hiếm trở lên",
                "luck",
                target="self",
                floor="R",
            ),
            Item(
                "🐎 Chiến Mã Phi Nước Đại",
                "Phi ngựa",
                "Thêm 2 lượt `.gacha`",
                "extra_roll",
                target="self",
                power=2,
            ),
        ),
    ),
    Rarity(
        key="R",
        label="🔵 Hiếm",
        stars="✦✦✦✧✧",
        weight=20,
        points=8,
        items=(
            Item("🔪 Dao Găm", "Đâm", "Đâm 1 người mất 2 ❤️", "damage", power=2),
            Item(
                "🛡️ Khiên Gỗ",
                "Đỡ đòn",
                "Bị động: tự chặn 1 đòn (đánh, độc, trói, trộm, bẫy) rồi vỡ",
                "shield",
                target="self",
            ),
            Item(
                "🍲 Tô Phở Đặc Biệt",
                "Bồi bổ",
                "Hồi đầy ❤️ và giải độc cho mình hoặc 1 người",
                "heal",
                target="any",
                power=MAX_HP,
                cleanse="poison",
            ),
            Item(
                "🕸️ Lưới Đánh Cá",
                "Quăng lưới",
                "Trói tối đa 2 người bị tag trong 60 phút",
                "tie",
                target="many",
                max_targets=2,
                power=60,
            ),
            Item(
                "🥷 Áo Choàng Tàng Hình",
                "Tàng hình",
                "Tàng hình 2 giờ: không ai nhắm tới bạn được",
                "invis",
                target="self",
                power=120,
            ),
            Item(
                "⏳ Đồng Hồ Cát",
                "Quay ngược",
                "Thêm 1 lượt `.gacha`",
                "extra_roll",
                target="self",
            ),
            Item(
                "🪝 Móc Câu Hải Tặc",
                "Câu trộm",
                "Câu món hiếm nhất trong rương của 1 người",
                "steal",
                rarest=True,
            ),
        ),
    ),
    Rarity(
        key="U",
        label="🟢 Ít Gặp",
        stars="✦✦✧✧✧",
        weight=30,
        points=3,
        items=(
            Item(
                "🏏 Gậy Bóng Chày",
                "Đánh",
                "Đánh 1 người mất 1 ❤️ và choáng 30 phút (không dùng đồ được)",
                "damage",
                stun=30,
            ),
            Item(
                "🪢 Dây Thừng",
                "Trói",
                "Trói 1 người trong 60 phút: không quay, không dùng đồ được",
                "tie",
                power=60,
            ),
            Item(
                "🧪 Lọ Thuốc Độc",
                "Đầu độc",
                "Đầu độc 1 người: mất 1 ❤️ mỗi giờ cho tới khi được giải",
                "poison",
            ),
            Item(
                "🌿 Thuốc Giải Độc",
                "Giải độc",
                "Giải độc và hồi 1 ❤️ cho mình hoặc 1 người",
                "heal",
                target="any",
                cleanse="poison",
            ),
            Item(
                "✂️ Cây Kéo",
                "Cắt dây",
                "Cởi trói cho 1 người (bị trói thì không tự cắt được, phải nhờ bạn)",
                "untie",
            ),
            Item("🧤 Găng Tay Móc Túi", "Móc túi", "Móc 1 món ngẫu nhiên của 1 người", "steal"),
            Item(
                "☕ Cà Phê Đen Đá",
                "Đánh thức",
                "Đánh thức 1 người đang choáng/bất tỉnh và hồi 1 ❤️",
                "wake",
            ),
        ),
    ),
    Rarity(
        key="C",
        label="⚪ Thường",
        stars="✦✧✧✧✧",
        weight=40,
        points=1,
        items=(
            Item("🪵 Cành Củi Khô", "Phang", "Phang 1 người mất 1 ❤️", "damage"),
            Item(
                "🪨 Hòn Đá Ven Đường",
                "Ném",
                "Ném 1 người mất 1 ❤️ (60% trúng)",
                "damage",
                accuracy=0.6,
            ),
            Item("🥄 Cái Thìa Cong", "Gõ đầu", "Gõ đầu 1 người mất 1 ❤️", "damage"),
            Item(
                "🥚 Quả Trứng Thối",
                "Ném trứng",
                "Ném trứng thối mất 1 ❤️ (80% trúng)",
                "damage",
                accuracy=0.8,
            ),
            Item(
                "🧂 Gói Muối Hột",
                "Xát muối",
                "Xát muối vào vết thương: người đang mất máu mất thêm 2 ❤️, còn đầy máu thì vô dụng",
                "salt",
                power=2,
            ),
            Item(
                "🍌 Vỏ Chuối",
                "Đặt bẫy",
                "Gài bẫy 1 người: lượt quay tới của họ chắc chắn ra đồ Thường",
                "trap",
            ),
            Item(
                "🩹 Băng Cá Nhân",
                "Băng bó",
                "Hồi 1 ❤️ cho mình hoặc 1 người",
                "heal",
                target="any",
            ),
        ),
    ),
)

ITEMS: dict[str, Item] = {i.name: i for r in RARITIES for i in r.items}
ITEM_RARITY: dict[str, Rarity] = {i.name: r for r in RARITIES for i in r.items}
RARITY_BY_KEY: dict[str, Rarity] = {r.key: r for r in RARITIES}
TOTAL_ITEMS = len(ITEMS)
MAX_SCORE = sum(r.points * len(r.items) for r in RARITIES)
_RARITY_ORDER = [r.key for r in RARITIES]  # hiếm → thường
_HIGH_RARITY_KEYS = frozenset({"L", "E"})

ROLL_COMMENTS: dict[str, tuple[str, ...]] = {
    "L": (
        "**TRỜI ƠI!** Cả server đứng hình, nhân phẩm của bạn vừa phá đảo!",
        "Ánh sáng chói lòa... đây là khoảnh khắc lịch sử!",
    ),
    "E": ("Ánh tím lóe lên! Hàng xịn về tay rồi đó.", "Có cái này thì cả nhóm phải dè chừng bạn."),
    "R": ("Ổn áp đấy, đủ để gây chuyện rồi!", "Hàng hiếm về rương, ai đó sắp gặp rắc rối."),
    "U": ("Cũng đủ dùng để quậy một chút.", "Không tệ, nhắm ai thì nhắm đi."),
    "C": ("Ừ thì... cũng là vũ khí.", "Đồ Thường nhưng ném vào mặt ai đó vẫn vui."),
}

# ── Lưu trữ ───────────────────────────────────────────────────────────────────

_DB_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "database",
)
GACHA_FILE = os.path.join(_DB_DIR, "gacha_data.json")


@dataclass
class GachaResult:
    item: str | None
    rarity: Rarity | None
    is_new: bool = False
    count: int = 0
    collected: int = 0
    pity_triggered: bool = False
    already_rolled: bool = False
    blocked: str | None = None  # Lý do không quay được (bị trói, rương đầy...)
    comment: str = ""
    bonus_used: bool = False
    bonus_left: int = 0
    luck_applied: bool = False
    curse_applied: bool = False
    bag: int = 0
    events: list[str] = field(default_factory=list)


@dataclass
class Inventory:
    items: dict[str, int]
    total_rolls: int
    collected: int
    score: int
    pity: int
    used: int = 0
    bonus_rolls: int = 0
    luck_floor: str = ""
    cursed: bool = False
    hp: int = MAX_HP
    tied_until: datetime | None = None
    stunned_until: datetime | None = None
    invisible_until: datetime | None = None
    poisoned: bool = False
    kills: int = 0
    events: list[str] = field(default_factory=list)

    @property
    def bag(self) -> int:
        return sum(self.items.values())


@dataclass
class UseOutcome:
    error: str | None = None  # Có lỗi thì không có gì thay đổi
    lines: list[str] = field(default_factory=list)
    summary: str = ""


def hp_bar(hp: int) -> str:
    return "❤️" * hp + "🖤" * (MAX_HP - hp)


class GachaService:
    """Logic gacha hằng ngày, rương đồ, chiến đấu và bảng xếp hạng."""

    def __init__(
        self,
        data_file: str | Path = GACHA_FILE,
        rng: random.Random | None = None,
        client: genai.Client | None = None,
    ):
        self.data_file = Path(data_file)
        self._rng = rng or random.SystemRandom()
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
            log.error("[gacha] Lỗi khi load %s: %s", self.data_file, e)
            return {}

    def _save(self, data: dict[str, dict]) -> None:
        try:
            self.data_file.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.data_file.with_suffix(".tmp")
            with tmp.open("w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
            os.replace(tmp, self.data_file)
        except Exception as e:
            log.error("[gacha] Lỗi khi save %s: %s", self.data_file, e)

    @staticmethod
    def _rec(data: dict[str, dict], user_id: int) -> dict:
        record = data.setdefault(str(user_id), {})
        record.setdefault("items", {})
        record.setdefault("discovered", [k for k, v in record["items"].items() if v > 0])
        for key, default in (
            ("name", None),
            ("pity", 0),
            ("total_rolls", 0),
            ("last_roll", None),
            ("used", 0),
            ("kills", 0),
            ("bonus_rolls", 0),
            ("luck_floor", ""),
            ("cursed", False),
            ("hp", MAX_HP),
            ("hp_day", None),
            ("tied_until", None),
            ("stunned_until", None),
            ("invisible_until", None),
            ("poisoned_at", None),
            ("poison_by", None),
            ("poison_ticks", 0),
        ):
            record.setdefault(key, default)
        return record

    # ── Tiện ích rương & trạng thái ──────────────────────────────────────────

    @staticmethod
    def _owned(record: dict) -> list[str]:
        return [i for i, n in record.get("items", {}).items() if n > 0 and i in ITEMS]

    @staticmethod
    def _bag(record: dict) -> int:
        return sum(n for i, n in record.get("items", {}).items() if n > 0 and i in ITEMS)

    @staticmethod
    def _take(record: dict, item: str) -> None:
        record["items"][item] -= 1
        if record["items"][item] <= 0:
            del record["items"][item]

    @staticmethod
    def _give(record: dict, item: str) -> None:
        record["items"][item] = record["items"].get(item, 0) + 1
        if item not in record["discovered"]:
            record["discovered"].append(item)

    def _first_of_kind(self, record: dict, kind: str) -> str | None:
        for item in self._owned(record):
            if ITEMS[item].kind == kind:
                return item
        return None

    @staticmethod
    def _until(record: dict, key: str, now: datetime) -> datetime | None:
        raw = record.get(key)
        if not raw:
            return None
        try:
            until = datetime.fromisoformat(raw)
        except ValueError:
            return None
        return until if until > now else None

    @staticmethod
    def _name(data: dict, user_id: int, name_of: NameOf | None = None) -> str:
        if name_of:
            name = name_of(user_id)
            if name:
                return name
        stored = data.get(str(user_id), {}).get("name")
        return stored or f"user…{str(user_id)[-4:]}"

    def _refresh(
        self, data: dict, user_id: int, now: datetime, name_of: NameOf | None
    ) -> list[str]:
        """Hồi máu theo ngày và tính sát thương độc tích lũy. Trả về các sự kiện."""
        rec = self._rec(data, user_id)
        events: list[str] = []
        today = now.date().isoformat()
        if rec["hp_day"] != today:
            rec["hp_day"] = today
            rec["hp"] = MAX_HP
        if rec["poisoned_at"]:
            try:
                start = datetime.fromisoformat(rec["poisoned_at"])
            except ValueError:
                rec["poisoned_at"] = None
                return events
            due = int((now - start).total_seconds() // 3600) - rec["poison_ticks"]
            if due > 0:
                due = min(due, rec["hp"])
                rec["poison_ticks"] += due
                name = self._name(data, user_id, name_of)
                events.append(f"☠️ Độc phát tác: **{name}** mất {due} ❤️")
                events += self._hurt(data, user_id, due, rec["poison_by"], now, name_of)
        return events

    def _hurt(
        self,
        data: dict,
        victim_id: int,
        amount: int,
        attacker_id: int | None,
        now: datetime,
        name_of: NameOf | None,
    ) -> list[str]:
        """Trừ máu; xử lý hạ gục (hồi sinh bằng Phượng Hoàng hoặc rơi đồ)."""
        victim = self._rec(data, victim_id)
        victim["hp"] = max(0, victim["hp"] - amount)
        if victim["hp"] > 0:
            return []

        vname = self._name(data, victim_id, name_of)
        phoenix = self._first_of_kind(victim, "phoenix")
        if phoenix:
            self._take(victim, phoenix)
            victim["hp"] = MAX_HP
            return [f"🪶 **{vname}** gục xuống rồi bừng cháy hồi sinh nhờ {phoenix}!"]

        victim["hp"] = MAX_HP
        victim["poisoned_at"] = None
        victim["poison_by"] = None
        victim["poison_ticks"] = 0
        victim["stunned_until"] = (now + timedelta(minutes=KO_MINUTES)).isoformat()
        lines = [f"💀 **{vname}** bị hạ gục, nằm bất tỉnh {KO_MINUTES} phút!"]

        if attacker_id is None or attacker_id == victim_id:
            return lines
        attacker = self._rec(data, attacker_id)
        attacker["kills"] += 1
        pool = self._owned(victim)
        if pool:
            drop = self._rng.choice(pool)
            self._take(victim, drop)
            aname = self._name(data, attacker_id, name_of)
            if self._bag(attacker) < BAG_SIZE:
                self._give(attacker, drop)
                lines.append(f"💰 **{aname}** nhặt được {drop} từ **{vname}**")
            else:
                lines.append(f"🍂 {drop} của **{vname}** rơi mất vì rương **{aname}** đã đầy")
        return lines

    def _shield_block(self, victim: dict, item: Item) -> str | None:
        if item.pierce:
            return None
        shield = self._first_of_kind(victim, "shield")
        if shield:
            self._take(victim, shield)
        return shield

    # ── Quay ─────────────────────────────────────────────────────────────────

    @staticmethod
    def _rolled_on(record: dict, today: date) -> bool:
        last = record.get("last_roll")
        if not last:
            return False
        try:
            return datetime.fromisoformat(last).date() == today
        except ValueError:
            return False

    def has_rolled_today(self, user_id: int, today: date | None = None) -> bool:
        record = self._load().get(str(user_id))
        return bool(record) and self._rolled_on(record, today or date.today())

    def _pick_rarity(self, pity: int, floor: str = "") -> tuple[Rarity, bool]:
        if floor in _RARITY_ORDER:
            pool = list(RARITIES[: _RARITY_ORDER.index(floor) + 1])
            return self._rng.choices(pool, weights=[r.weight for r in pool])[0], False
        if pity >= PITY_THRESHOLD - 1:
            pool = [r for r in RARITIES if r.key in _HIGH_RARITY_KEYS]
            return self._rng.choices(pool, weights=[r.weight for r in pool])[0], True
        return self._rng.choices(RARITIES, weights=[r.weight for r in RARITIES])[0], False

    def roll(
        self,
        user_id: int,
        now: datetime | None = None,
        user_name: str | None = None,
        name_of: NameOf | None = None,
    ) -> GachaResult:
        """Quay 1 lượt. ``blocked``/``already_rolled`` cho biết vì sao không quay được."""
        now = now or datetime.now()
        data = self._load()
        rec = self._rec(data, user_id)
        if user_name:
            rec["name"] = user_name
        events = self._refresh(data, user_id, now, name_of)

        def stop(**kwargs) -> GachaResult:
            self._save(data)
            return GachaResult(item=None, rarity=None, events=events, **kwargs)

        if until := self._until(rec, "tied_until", now):
            return stop(blocked=f"🪢 Bạn đang bị trói tới **{until:%H:%M}**, tay đâu mà quay!")
        if until := self._until(rec, "stunned_until", now):
            return stop(
                blocked=f"💫 Bạn đang choáng/bất tỉnh tới **{until:%H:%M}**, tỉnh lại rồi quay nhé."
            )

        bonus_used = False
        if self._rolled_on(rec, now.date()):
            if rec["bonus_rolls"] <= 0:
                return stop(already_rolled=True)
            bonus_used = True

        if self._bag(rec) >= BAG_SIZE:
            return stop(
                blocked=f"🎒 Rương đầy **{BAG_SIZE}/{BAG_SIZE}** ô rồi! "
                "Dùng `.sd` bớt đồ rồi quay tiếp."
            )
        if bonus_used:
            rec["bonus_rolls"] -= 1

        luck_applied = curse_applied = False
        if rec["cursed"]:
            rarity, pity_triggered = RARITY_BY_KEY["C"], False
            rec["cursed"] = False
            curse_applied = True
        else:
            floor = rec["luck_floor"]
            rarity, pity_triggered = self._pick_rarity(rec["pity"], floor)
            if floor:
                rec["luck_floor"] = ""
                luck_applied = True
        item = self._rng.choice(rarity.items).name

        is_new = item not in rec["discovered"]
        self._give(rec, item)
        rec["pity"] = 0 if rarity.key in _HIGH_RARITY_KEYS else rec["pity"] + 1
        rec["total_rolls"] += 1
        rec["last_roll"] = now.isoformat()
        self._save(data)

        return GachaResult(
            item=item,
            rarity=rarity,
            is_new=is_new,
            count=rec["items"][item],
            collected=self._count_known(rec["discovered"]),
            pity_triggered=pity_triggered,
            comment=self._rng.choice(ROLL_COMMENTS[rarity.key]),
            bonus_used=bonus_used,
            bonus_left=rec["bonus_rolls"],
            luck_applied=luck_applied,
            curse_applied=curse_applied,
            bag=self._bag(rec),
            events=events,
        )

    # ── Rương & BXH ──────────────────────────────────────────────────────────

    @staticmethod
    def _count_known(names) -> int:
        return sum(1 for name in set(names) if name in ITEMS)

    @staticmethod
    def _score(names) -> int:
        return sum(ITEM_RARITY[name].points for name in set(names) if name in ITEMS)

    @staticmethod
    def _discovered(record: dict) -> list[str]:
        if "discovered" in record:
            return record["discovered"]
        return [k for k, v in record.get("items", {}).items() if v > 0]

    def get_inventory(
        self, user_id: int, now: datetime | None = None, name_of: NameOf | None = None
    ) -> Inventory:
        now = now or datetime.now()
        data = self._load()
        if str(user_id) not in data:
            return Inventory(items={}, total_rolls=0, collected=0, score=0, pity=0)
        events = self._refresh(data, user_id, now, name_of)
        self._save(data)
        rec = data[str(user_id)]
        items = {i: rec["items"][i] for i in self._owned(rec)}
        discovered = self._discovered(rec)
        return Inventory(
            items=items,
            total_rolls=rec["total_rolls"],
            collected=self._count_known(discovered),
            score=self._score(discovered),
            pity=rec["pity"],
            used=rec["used"],
            bonus_rolls=rec["bonus_rolls"],
            luck_floor=rec["luck_floor"],
            cursed=rec["cursed"],
            hp=rec["hp"],
            tied_until=self._until(rec, "tied_until", now),
            stunned_until=self._until(rec, "stunned_until", now),
            invisible_until=self._until(rec, "invisible_until", now),
            poisoned=bool(rec["poisoned_at"]),
            kills=rec["kills"],
            events=events,
        )

    def leaderboard(self, limit: int = 10) -> list[tuple[int, int, int, int]]:
        """``(user_id, điểm sưu tầm, số món, số lần hạ gục)`` giảm dần theo điểm."""
        rows = []
        for user_key, record in self._load().items():
            discovered = self._discovered(record)
            score = self._score(discovered)
            if score <= 0:
                continue
            rows.append(
                (int(user_key), score, self._count_known(discovered), record.get("kills", 0))
            )
        rows.sort(key=lambda r: (r[1], r[3], r[2]), reverse=True)
        return rows[:limit]

    # ── Tìm đồ ──────────────────────────────────────────────────────────────

    @staticmethod
    def _normalize(text: str) -> str:
        """Bỏ emoji, dấu tiếng Việt và viết thường để so khớp tên vật phẩm."""
        text = text.replace("đ", "d").replace("Đ", "D")
        text = unicodedata.normalize("NFD", text)
        kept = [c for c in text if c.isalnum() or c.isspace()]
        return " ".join("".join(kept).lower().split())

    def find_owned_items(self, user_id: int, query: str) -> list[str]:
        """Khớp chính xác/duy nhất → 1 phần tử; mơ hồ → nhiều; không thấy → rỗng."""
        record = self._load().get(str(user_id)) or {}
        owned = self._owned(record)
        q = self._normalize(query)
        if not q:
            return []
        exact = [i for i in owned if self._normalize(i) == q]
        if exact:
            return exact[:1]
        return [i for i in owned if q in self._normalize(i)]

    # ── Sử dụng vật phẩm ─────────────────────────────────────────────────────

    def use_item(
        self,
        user_id: int,
        item_name: str,
        targets: list[tuple[int, str]] | None = None,
        user_name: str | None = None,
        name_of: NameOf | None = None,
        now: datetime | None = None,
    ) -> UseOutcome:
        """Dùng 1 vật phẩm lên mình/người khác. Lỗi thì không thay đổi gì."""
        now = now or datetime.now()
        data = self._load()
        if item_name not in self._owned(data.get(str(user_id), {})):
            return UseOutcome(error=f"**{item_name}** không còn trong rương của bạn.")
        item = ITEMS[item_name]
        me = self._rec(data, user_id)
        if user_name:
            me["name"] = user_name

        def err(msg: str) -> UseOutcome:
            return UseOutcome(error=msg)

        if item.kind in PASSIVE_KINDS:
            return err(f"**{item_name}** có tác dụng bị động, cứ để trong rương là tự phát huy.")

        events = self._refresh(data, user_id, now, name_of)
        if until := self._until(me, "tied_until", now):
            return err(
                f"🪢 Bạn đang bị trói tới **{until:%H:%M}**. Nhờ ai đó dùng ✂️ Cây Kéo cởi trói nhé!"
            )
        if until := self._until(me, "stunned_until", now):
            return err(f"💫 Bạn đang choáng/bất tỉnh tới **{until:%H:%M}**, chưa làm gì được.")

        seen: set[int] = set()
        tagged: list[int] = []
        for tid, tname in targets or []:
            if tid == user_id or tid in seen:
                continue
            seen.add(tid)
            tagged.append(tid)
            self._rec(data, tid)["name"] = tname

        short = item_name.split(" ", 1)[1]
        if item.target == "self":
            victims = [user_id]
        elif item.target in {"any", "many_or_self"}:
            limit = item.max_targets if item.target == "many_or_self" else 1
            victims = tagged[:limit] or [user_id]
        elif item.target == "one":
            if not tagged:
                return err(f"**{item_name}** cần tag 1 người: `.sd {short} @ai_đó`")
            victims = tagged[:1]
        elif item.target == "many":
            if not tagged:
                return err(
                    f"**{item_name}** cần tag tối đa {item.max_targets} người: "
                    f"`.sd {short} @người1 @người2`"
                )
            victims = tagged[: item.max_targets]
        else:  # all
            victims = [int(k) for k in data if k != str(user_id)]
            if not victims:
                return err("Chưa có ai khác chơi gacha cả.")

        for vid in victims:
            if vid != user_id:
                events += self._refresh(data, vid, now, name_of)

        hostile = item.kind in HOSTILE_KINDS
        hidden = []
        if hostile:
            hidden = [v for v in victims if self._until(data[str(v)], "invisible_until", now)]
            victims = [v for v in victims if v not in hidden]
            if not victims:
                names = ", ".join(self._name(data, v, name_of) for v in hidden)
                return err(f"🥷 Không thấy **{names}** đâu cả — đang tàng hình!")

        # Kiểm tra điều kiện trước khi tiêu hao
        if item.kind == "steal" and not self._owned(data[str(victims[0])]):
            return err(f"Rương của **{self._name(data, victims[0], name_of)}** trống trơn.")
        if item.kind == "untie" and not self._until(data[str(victims[0])], "tied_until", now):
            return err(f"**{self._name(data, victims[0], name_of)}** đâu có bị trói.")
        if item.kind == "wake" and not self._until(data[str(victims[0])], "stunned_until", now):
            return err(f"**{self._name(data, victims[0], name_of)}** vẫn đang tỉnh táo mà.")
        if item.kind == "gift_all":
            victims = [v for v in victims if self._bag(data[str(v)]) < BAG_SIZE]
            if not victims:
                return err("Rương của mọi người đều đầy, không ai nhận thêm lì xì được.")

        self._take(me, item_name)
        me["used"] += 1
        lines: list[str] = []
        if hidden:
            names = ", ".join(self._name(data, v, name_of) for v in hidden)
            lines.append(f"🥷 **{names}** đang tàng hình nên thoát nạn")
        for vid in victims:
            lines += self._apply(data, item, user_id, vid, now, name_of)

        self._save(data)
        all_lines = events + lines
        return UseOutcome(lines=all_lines, summary=" ".join(all_lines).replace("**", ""))

    def _apply(
        self,
        data: dict,
        item: Item,
        user_id: int,
        vid: int,
        now: datetime,
        name_of: NameOf | None,
    ) -> list[str]:
        """Áp dụng tác dụng của ``item`` lên 1 nạn nhân/người nhận."""
        me = data[str(user_id)]
        victim = self._rec(data, vid)
        vname = self._name(data, vid, name_of)
        kind = item.kind

        if kind in HOSTILE_KINDS:
            if kind in {"damage", "salt"} and self._rng.random() > item.accuracy:
                return [f"💨 {item.verb} trượt **{vname}**!"]
            shield = self._shield_block(victim, item)
            if shield:
                return [f"🛡️ **{vname}** giơ {shield} đỡ đòn — khiên vỡ tan!"]

        if kind in {"damage", "salt"}:
            if kind == "salt" and victim["hp"] >= MAX_HP:
                return [f"🧂 **{vname}** chẳng có vết thương nào, muối rơi lả tả vô dụng."]
            amount = min(item.power, victim["hp"])
            ko = self._hurt(data, vid, item.power, user_id, now, name_of)
            if ko:
                return [f"💥 **{vname}** trúng đòn mất {amount} ❤️", *ko]
            line = [f"💥 **{vname}** mất {amount} ❤️ · còn {hp_bar(victim['hp'])}"]
            if item.stun:
                victim["stunned_until"] = (now + timedelta(minutes=item.stun)).isoformat()
                line.append(f"💫 **{vname}** choáng váng {item.stun} phút")
            return line
        if kind == "poison":
            if victim["poisoned_at"]:
                return [f"☠️ **{vname}** đã trúng độc sẵn rồi, độc càng ngấm sâu hơn."]
            victim["poisoned_at"] = now.isoformat()
            victim["poison_by"] = user_id
            victim["poison_ticks"] = 0
            return [f"☠️ **{vname}** trúng độc: mất 1 ❤️ mỗi giờ cho tới khi được giải"]
        if kind == "tie":
            until = now + timedelta(minutes=item.power)
            current = self._until(victim, "tied_until", now)
            if current and current > until:
                until = current
            victim["tied_until"] = until.isoformat()
            return [f"🪢 **{vname}** bị trói tới **{until:%H:%M}**: không quay, không dùng đồ được"]
        if kind == "steal":
            pool = self._owned(victim)
            if not pool:
                return [f"🫥 Rương **{vname}** trống trơn."]
            if item.rarest:
                pool.sort(key=lambda i: _RARITY_ORDER.index(ITEM_RARITY[i].key))
                loot = pool[0]
            else:
                loot = self._rng.choice(pool)
            self._take(victim, loot)
            self._give(me, loot)
            return [f"💰 Lấy được {loot} từ **{vname}**!"]
        if kind == "trap":
            victim["cursed"] = True
            return [f"🍌 **{vname}** sắp trượt vỏ chuối: lượt quay tới chắc chắn ra đồ Thường"]
        if kind == "heal":
            before = victim["hp"]
            victim["hp"] = min(MAX_HP, victim["hp"] + item.power)
            extra = []
            if item.cleanse in {"poison", "all"} and victim["poisoned_at"]:
                victim["poisoned_at"] = None
                victim["poison_ticks"] = 0
                extra.append("giải độc")
            if item.cleanse == "all":
                if self._until(victim, "tied_until", now):
                    extra.append("cởi trói")
                if self._until(victim, "stunned_until", now):
                    extra.append("tỉnh lại")
                victim["tied_until"] = None
                victim["stunned_until"] = None
            gained = victim["hp"] - before
            text = f"💚 **{vname}** hồi {gained} ❤️ · {hp_bar(victim['hp'])}"
            return [text + (f" · {', '.join(extra)}" if extra else "")]
        if kind == "untie":
            victim["tied_until"] = None
            return [f"✂️ **{vname}** được cởi trói, tự do rồi!"]
        if kind == "wake":
            victim["stunned_until"] = None
            victim["hp"] = min(MAX_HP, victim["hp"] + 1)
            return [f"☕ **{vname}** tỉnh như sáo · {hp_bar(victim['hp'])}"]
        if kind == "invis":
            until = now + timedelta(minutes=item.power)
            victim["invisible_until"] = until.isoformat()
            return [f"🥷 **{vname}** tàng hình tới **{until:%H:%M}**, không ai nhắm tới được"]
        if kind == "extra_roll":
            victim["bonus_rolls"] += item.power
            return [f"⏳ **{vname}** được thêm **{item.power}** lượt `.gacha`"]
        if kind == "luck":
            victim["luck_floor"] = item.floor
            label = RARITY_BY_KEY[item.floor].label
            return [f"🍀 Lượt `.gacha` tới của **{vname}** chắc chắn ra **{label}** trở lên"]
        if kind == "gift_all":
            gift = self._rng.choice(RARITY_BY_KEY["U"].items).name
            self._give(victim, gift)
            return [f"🧧 **{vname}** nhận được {gift}"]
        return []

    # ── Gemini kể chuyện ─────────────────────────────────────────────────────

    @staticmethod
    def _fallback_use_text(item: str, user_name: str, outcome: str) -> str:
        verb = ITEMS[item].verb.lower() if item in ITEMS else "dùng"
        return f"{user_name} rút {item.split(' ', 1)[-1]} ra {verb}. {outcome}".strip()

    def generate_use_text(
        self,
        item: str,
        user_name: str,
        context: list[str],
        target_name: str | None = None,
        outcome: str = "",
    ) -> str:
        """Gemini kể lại lượt dùng vật phẩm (1-3 câu), bám ngữ cảnh chat và kết quả thật."""
        info = ITEMS[item]
        rarity = ITEM_RARITY[item]
        chat_log = "\n".join(context[-40:]) if context else "(nhóm đang im lặng)"
        target_line = f"Mục tiêu: {target_name}.\n" if target_name else ""
        prompt = (
            "Bạn là quản trò (game master) của một game nhập vai hài hước trong group chat Discord.\n"
            f'Người chơi {user_name} vừa dùng vật phẩm "{item.split(" ", 1)[-1]}" '
            f"(hành động: {info.verb}; độ hiếm: {rarity.label.split(' ', 1)[-1]}).\n"
            f"{target_line}"
            f"KẾT QUẢ THẬT (bắt buộc kể đúng, không thêm bớt ai thắng/thua): {outcome or 'không có'}\n"
            "Hãy kể lại cảnh này như một đoạn truyện ngắn, BÁM SÁT chuyện nhóm đang nói dưới đây "
            "(lấy chi tiết thật làm cớ/động cơ nếu hợp).\n"
            "Yêu cầu: tiếng Việt, 1-3 câu, tối đa 60 từ, giọng kể dí dỏm kịch tính; "
            "đồ càng hiếm càng hoành tráng. Không chào hỏi, không tiêu đề markdown, không xúc phạm.\n\n"
            f"Chat gần đây:\n{chat_log}\n\n"
            "Đoạn kể:"
        )
        try:
            response = self.client.models.generate_content(model=self.model, contents=prompt)
            text = response.text.strip() if response.text else ""
            return text or self._fallback_use_text(item, user_name, outcome)
        except Exception as e:
            log.error("[gacha] Lỗi Gemini khi dùng vật phẩm: %s", e, exc_info=True)
            return self._fallback_use_text(item, user_name, outcome)

    # ── Định dạng tin nhắn ───────────────────────────────────────────────────

    @staticmethod
    def effect_hint(item: str) -> str:
        return ITEMS[item].desc if item in ITEMS else ""

    @staticmethod
    def format_roll(author_name: str, result: GachaResult) -> str:
        rarity = result.rarity
        assert rarity is not None and result.item is not None
        badge = (
            "📜 *Vật phẩm mới được ghi vào sổ*"
            if result.is_new
            else f"-# 🗃️ Đã có trong rương · hiện có ×{result.count}"
        )
        lines = (
            [*result.events, f"⚔️ `{author_name}` mở rương"]
            if result.events
            else [f"⚔️ `{author_name}` mở rương"]
        )
        lines += [
            f"# {result.item}",
            f"{rarity.label}  {rarity.stars}",
            badge,
            "",
            f"✨ **{ITEMS[result.item].verb}:** {ITEMS[result.item].desc}",
            "",
            result.comment,
        ]
        if result.curse_applied:
            lines.append("-# 🍌 Trượt vỏ chuối, lượt này chỉ ra đồ Thường")
        if result.luck_applied:
            lines.append("-# 🍀 Bùa may mắn đã được kích hoạt cho lượt này")
        if result.bonus_used:
            lines.append(f"-# ⏳ Đã dùng lượt quay thêm · còn {result.bonus_left} lượt")
        if result.pity_triggered:
            lines.append("-# 🛡️ Bảo hiểm kích hoạt: 10 lượt chắc chắn có hàng Sử Thi trở lên")
        lines.append(
            f"-# 🎒 {result.bag}/{BAG_SIZE} ô · 📖 Sổ sưu tầm {result.collected}/{TOTAL_ITEMS}"
        )
        return "\n".join(lines)

    @staticmethod
    def format_status(inv: Inventory) -> str:
        parts = [hp_bar(inv.hp)]
        if inv.tied_until:
            parts.append(f"🪢 Bị trói tới {inv.tied_until:%H:%M}")
        if inv.stunned_until:
            parts.append(f"💫 Choáng tới {inv.stunned_until:%H:%M}")
        if inv.poisoned:
            parts.append("☠️ Trúng độc")
        if inv.invisible_until:
            parts.append(f"🥷 Tàng hình tới {inv.invisible_until:%H:%M}")
        if inv.cursed:
            parts.append("🍌 Dính bẫy")
        if inv.luck_floor:
            parts.append(f"🍀 Bùa {RARITY_BY_KEY[inv.luck_floor].label.split(' ', 1)[1]}+")
        if inv.bonus_rolls:
            parts.append(f"⏳ +{inv.bonus_rolls} lượt quay")
        return "  ·  ".join(parts)

    @classmethod
    def format_inventory(cls, owner_name: str, inv: Inventory) -> str:
        if not inv.items and inv.total_rolls == 0:
            return f"🧰 Rương đồ của **{owner_name}** còn trống. Gõ `.gacha` để mở rương đầu tiên."

        lines = [*inv.events] if inv.events else []
        lines += [
            f"## 🧰 Rương đồ · {owner_name}",
            cls.format_status(inv),
            f"🎒 **{inv.bag}/{BAG_SIZE}** ô · 📖 Sưu tầm **{inv.collected}/{TOTAL_ITEMS}** · "
            f"✨ **{inv.score}** điểm · 💀 Hạ gục {inv.kills} lần",
        ]
        for rarity in RARITIES:
            owned = [i.name for i in rarity.items if inv.items.get(i.name, 0) > 0]
            if not owned:
                continue
            lines.append(f"\n{rarity.label}")
            for name in owned:
                qty = f" ×{inv.items[name]}" if inv.items[name] > 1 else ""
                lines.append(f"\u2003{name}{qty} · *{ITEMS[name].verb}*")
        if not inv.items:
            lines.append("\n*Rương đang trống — đồ đã dùng hết rồi.*")
        remaining = PITY_THRESHOLD - inv.pity
        lines.append(f"\n-# 🛡️ Còn {remaining} lượt nữa chắc chắn ra Sử Thi trở lên")
        return "\n".join(lines)

    @staticmethod
    def format_use(
        user_name: str,
        item: str,
        story: str,
        target_name: str | None = None,
        outcome_lines: list[str] | None = None,
    ) -> str:
        rarity = ITEM_RARITY[item]
        verb = ITEMS[item].verb
        target = f" ➜ **{target_name}**" if target_name else ""
        return "\n".join(
            [
                f"🔥 `{user_name}` **{verb}** bằng {item}{target}",
                f"{rarity.label}  {rarity.stars}",
                "",
                "> " + story.strip().replace("\n", "\n> "),
                *([""] + outcome_lines if outcome_lines else []),
            ]
        )
