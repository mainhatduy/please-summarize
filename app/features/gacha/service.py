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

import logging
import random
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

from google import genai

from app.core.gemini import GeminiService
from app.core.storage import DATA_DIR, load_json_dict, save_json_dict
from app.features.gacha.items import (
    BAG_SIZE,
    HIGH_RARITY_KEYS,
    HOSTILE_KINDS,
    ITEM_RARITY,
    ITEMS,
    KO_MINUTES,
    MAX_HP,
    PASSIVE_KINDS,
    PITY_THRESHOLD,
    RARITIES,
    RARITY_BY_KEY,
    RARITY_ORDER,
    TOTAL_ITEMS,
    Item,
    Rarity,
)

NameOf = Callable[[int], str | None]

# ── Lưu trữ ───────────────────────────────────────────────────────────────────

GACHA_FILE = DATA_DIR / "gacha_data.json"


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


class GachaService(GeminiService):
    """Logic gacha hằng ngày, rương đồ, chiến đấu và bảng xếp hạng."""

    log = logging.getLogger("bot.gacha")

    def __init__(
        self,
        data_file: str | Path = GACHA_FILE,
        rng: random.Random | None = None,
        client: genai.Client | None = None,
    ):
        super().__init__(client)
        self.data_file = Path(data_file)
        self._rng = rng or random.SystemRandom()

    def _load(self) -> dict[str, dict]:
        return load_json_dict(self.data_file)

    def _save(self, data: dict[str, dict]) -> None:
        save_json_dict(self.data_file, data)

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
            return [f"🪶 **{vname}** gục rồi hồi sinh nhờ {phoenix}"]

        victim["hp"] = MAX_HP
        victim["poisoned_at"] = None
        victim["poison_by"] = None
        victim["poison_ticks"] = 0
        victim["stunned_until"] = (now + timedelta(minutes=KO_MINUTES)).isoformat()
        lines = [f"💀 **{vname}** bị hạ gục, bất tỉnh {KO_MINUTES} phút"]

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
                lines.append(f"🍂 {drop} của **{vname}** rơi mất (rương **{aname}** đầy)")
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
        return record is not None and self._rolled_on(record, today or date.today())

    def _pick_rarity(self, pity: int, floor: str = "") -> tuple[Rarity, bool]:
        if floor in RARITY_ORDER:
            pool = list(RARITIES[: RARITY_ORDER.index(floor) + 1])
            return self._rng.choices(pool, weights=[r.weight for r in pool])[0], False
        if pity >= PITY_THRESHOLD - 1:
            pool = [r for r in RARITIES if r.key in HIGH_RARITY_KEYS]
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
            return stop(blocked=f"🪢 Đang bị trói tới {until:%H:%M}, chưa quay được")
        if until := self._until(rec, "stunned_until", now):
            return stop(blocked=f"💫 Đang bất tỉnh tới {until:%H:%M}, chưa quay được")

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
        rec["pity"] = 0 if rarity.key in HIGH_RARITY_KEYS else rec["pity"] + 1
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
                return [f"🛡️ **{vname}** đỡ đòn bằng {shield}, khiên vỡ"]

        if kind in {"damage", "salt"}:
            if kind == "salt" and victim["hp"] >= MAX_HP:
                return [f"🧂 **{vname}** còn đầy máu, muối vô dụng"]
            amount = min(item.power, victim["hp"])
            ko = self._hurt(data, vid, item.power, user_id, now, name_of)
            if ko:
                return [f"💥 **{vname}** mất {amount} ❤️", *ko]
            line = [f"💥 **{vname}** mất {amount} ❤️ · {hp_bar(victim['hp'])}"]
            if item.stun:
                victim["stunned_until"] = (now + timedelta(minutes=item.stun)).isoformat()
                line.append(f"💫 **{vname}** choáng {item.stun} phút")
            return line
        if kind == "poison":
            if victim["poisoned_at"]:
                return [f"☠️ **{vname}** đã trúng độc sẵn rồi"]
            victim["poisoned_at"] = now.isoformat()
            victim["poison_by"] = user_id
            victim["poison_ticks"] = 0
            return [f"☠️ **{vname}** trúng độc, mất 1 ❤️ mỗi giờ"]
        if kind == "tie":
            until = now + timedelta(minutes=item.power)
            current = self._until(victim, "tied_until", now)
            if current and current > until:
                until = current
            victim["tied_until"] = until.isoformat()
            return [f"🪢 **{vname}** bị trói tới {until:%H:%M}"]
        if kind == "steal":
            pool = self._owned(victim)
            if not pool:
                return [f"🫥 Rương **{vname}** trống trơn."]
            if item.rarest:
                pool.sort(key=lambda i: RARITY_ORDER.index(ITEM_RARITY[i].key))
                loot = pool[0]
            else:
                loot = self._rng.choice(pool)
            self._take(victim, loot)
            self._give(me, loot)
            return [f"💰 Lấy được {loot} của **{vname}**"]
        if kind == "trap":
            victim["cursed"] = True
            return [f"🍌 **{vname}** dính bẫy, lượt quay tới ra đồ Thường"]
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
            return [f"✂️ **{vname}** được cởi trói"]
        if kind == "wake":
            victim["stunned_until"] = None
            victim["hp"] = min(MAX_HP, victim["hp"] + 1)
            return [f"☕ **{vname}** tỉnh lại · {hp_bar(victim['hp'])}"]
        if kind == "invis":
            until = now + timedelta(minutes=item.power)
            victim["invisible_until"] = until.isoformat()
            return [f"🥷 **{vname}** tàng hình tới {until:%H:%M}"]
        if kind == "extra_roll":
            victim["bonus_rolls"] += item.power
            return [f"⏳ **{vname}** được thêm {item.power} lượt quay"]
        if kind == "luck":
            victim["luck_floor"] = item.floor
            label = RARITY_BY_KEY[item.floor].label
            return [f"🍀 Lượt quay tới của **{vname}** ra {label} trở lên"]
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
            "Yêu cầu: tiếng Việt, 1-2 câu, tối đa 35 từ, giọng kể dí dỏm kịch tính; "
            "đồ càng hiếm càng hoành tráng. Không chào hỏi, không tiêu đề markdown, không xúc phạm.\n\n"
            f"Chat gần đây:\n{chat_log}\n\n"
            "Đoạn kể:"
        )
        return self._generate_or(prompt, fallback=self._fallback_use_text(item, user_name, outcome))

    # ── Định dạng tin nhắn ───────────────────────────────────────────────────

    @staticmethod
    def format_roll(author_name: str, result: GachaResult) -> str:
        rarity = result.rarity
        assert rarity is not None and result.item is not None
        footer = [
            author_name,
            "✨ món mới" if result.is_new else f"có ×{result.count}",
            f"🎒 {result.bag}/{BAG_SIZE}",
            f"📖 {result.collected}/{TOTAL_ITEMS}",
        ]
        if result.curse_applied:
            footer.append("🍌 dính bẫy")
        if result.luck_applied:
            footer.append("🍀 bùa may")
        if result.pity_triggered:
            footer.append("🛡️ bảo hiểm")
        if result.bonus_used:
            footer.append(f"⏳ còn {result.bonus_left} lượt thêm")
        return "\n".join(
            [
                *result.events,
                f"### {result.item}",
                f"{rarity.label} · {ITEMS[result.item].desc}",
                "-# " + " · ".join(footer),
            ]
        )

    @staticmethod
    def _status_parts(inv: Inventory) -> list[str]:
        parts = []
        if inv.tied_until:
            parts.append(f"🪢 trói tới {inv.tied_until:%H:%M}")
        if inv.stunned_until:
            parts.append(f"💫 bất tỉnh tới {inv.stunned_until:%H:%M}")
        if inv.poisoned:
            parts.append("☠️ trúng độc")
        if inv.invisible_until:
            parts.append(f"🥷 tàng hình tới {inv.invisible_until:%H:%M}")
        if inv.cursed:
            parts.append("🍌 dính bẫy")
        if inv.luck_floor:
            parts.append(f"🍀 bùa {RARITY_BY_KEY[inv.luck_floor].label.split(' ', 1)[1]}+")
        if inv.bonus_rolls:
            parts.append(f"⏳ +{inv.bonus_rolls} lượt quay")
        return parts

    @classmethod
    def format_status(cls, inv: Inventory) -> str:
        return " · ".join([hp_bar(inv.hp), *cls._status_parts(inv)])

    @classmethod
    def format_inventory(cls, owner_name: str, inv: Inventory) -> str:
        if not inv.items and inv.total_rolls == 0:
            return f"🧰 Rương của **{owner_name}** còn trống · gõ `.gacha` để mở rương đầu tiên"

        lines = [*inv.events, f"### 🧰 {owner_name}  {hp_bar(inv.hp)}"]
        if status := cls._status_parts(inv):
            lines.append("-# " + " · ".join(status))
        for rarity in RARITIES:
            for item in rarity.items:
                if qty := inv.items.get(item.name, 0):
                    count = f" ×{qty}" if qty > 1 else ""
                    lines.append(f"{rarity.label.split(' ', 1)[0]} {item.name}{count}")
        if not inv.items:
            lines.append("*Rương trống, đồ đã dùng hết*")
        lines.append(
            f"-# 🎒 {inv.bag}/{BAG_SIZE} · 📖 {inv.collected}/{TOTAL_ITEMS} · ✨ {inv.score} điểm"
            f" · 💀 {inv.kills} · bảo hiểm sau {PITY_THRESHOLD - inv.pity} lượt"
        )
        return "\n".join(lines)

    @staticmethod
    def format_use(
        user_name: str,
        item: str,
        story: str,
        target_name: str | None = None,
        outcome_lines: list[str] | None = None,
    ) -> str:
        target = f" ➜ **{target_name}**" if target_name else ""
        return "\n".join(
            [
                f"**{user_name}** {ITEMS[item].verb.lower()} bằng {item}{target}",
                "> " + story.strip().replace("\n", "\n> "),
                *(outcome_lines or []),
            ]
        )
