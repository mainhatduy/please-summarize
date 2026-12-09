import random
from datetime import datetime, timedelta

from app.services.gacha import (
    BAG_SIZE,
    ITEM_RARITY,
    ITEMS,
    MAX_HP,
    PITY_THRESHOLD,
    RARITIES,
    TOTAL_ITEMS,
    GachaService,
)

NOW = datetime(2026, 12, 10, 9, 0)

GAY = "🏏 Gậy Bóng Chày"
DAO = "🔪 Dao Găm"
BUA = "⚡ Búa Sấm Sét"
CUNG = "🏹 Cung Tên Xuyên Giáp"
DOC = "🧪 Lọ Thuốc Độc"
GIAI = "🌿 Thuốc Giải Độc"
DAY = "🪢 Dây Thừng"
KEO = "✂️ Cây Kéo"
KHIEN = "🛡️ Khiên Gỗ"
PHUONG = "🪶 Lông Phượng Hoàng"
PHAO = "🧨 Bó Pháo Tết"
RONG = "🐉 Rồng Lửa Thức Giấc"
MOC = "🪝 Móc Câu Hải Tặc"
AO = "🥷 Áo Choàng Tàng Hình"
DONG_HO = "⏳ Đồng Hồ Cát"
CO = "🍀 Cỏ Bốn Lá"
CHUOI = "🍌 Vỏ Chuối"
MUOI = "🧂 Gói Muối Hột"
DA = "🪨 Hòn Đá Ven Đường"
CUI = "🪵 Cành Củi Khô"
BANG = "🩹 Băng Cá Nhân"
LI_XI = "🧧 Lì Xì Không Đáy"


class _Hit(random.Random):
    """RNG luôn trúng đòn, các lựa chọn khác vẫn ngẫu nhiên theo seed."""

    def random(self):
        return 0.0


def _svc(tmp_path, rng=None) -> GachaService:
    return GachaService(data_file=tmp_path / "g.json", rng=rng or _Hit(0))


def _seed(svc: GachaService, users: dict[int, dict[str, int]]) -> None:
    svc._save({str(u): {"items": dict(items), "name": f"U{u}"} for u, items in users.items()})


def _use(svc, uid, item, *targets, now=NOW):
    return svc.use_item(uid, item, targets=[(t, f"U{t}") for t in targets], now=now)


# ── Dữ liệu ──────────────────────────────────────────────────────────────────


def test_catalog_is_consistent() -> None:
    assert sum(r.weight for r in RARITIES) == 100
    assert len(ITEMS) == TOTAL_ITEMS == sum(len(r.items) for r in RARITIES)
    for name in (GAY, DAO, BUA, DOC, DAY, KEO, KHIEN, PHUONG, PHAO, RONG, CHUOI, LI_XI):
        assert name in ITEMS


# ── Quay ─────────────────────────────────────────────────────────────────────


def test_roll_once_per_day_and_persists(tmp_path) -> None:
    svc = _svc(tmp_path, random.Random(0))
    first = svc.roll(1, now=NOW)
    assert first.item in ITEMS and first.is_new and first.bag == 1
    assert svc.roll(1, now=NOW + timedelta(hours=5)).already_rolled
    assert not svc.roll(1, now=NOW + timedelta(days=1)).already_rolled
    assert svc.get_inventory(1, now=NOW).total_rolls == 2


def test_full_bag_blocks_roll(tmp_path) -> None:
    svc = _svc(tmp_path)
    _seed(svc, {1: {DA: BAG_SIZE}})
    result = svc.roll(1, now=NOW)
    assert result.blocked and "đầy" in result.blocked
    assert not svc.has_rolled_today(1, today=NOW.date())

    _seed(svc, {1: {DA: BAG_SIZE}, 2: {}})
    _use(svc, 1, DA, 2)  # dùng bớt 1 món để có chỗ
    assert svc.roll(1, now=NOW).item


def test_pity_guarantees_epic_or_better(tmp_path) -> None:
    class AlwaysCommon(random.Random):
        def choices(self, population, weights=None, k=1):
            common = [r for r in population if r.key == "C"]
            return [common[0] if common else population[0]]

    svc = GachaService(data_file=tmp_path / "g.json", rng=AlwaysCommon(0))
    results = []
    for i in range(PITY_THRESHOLD):
        results.append(svc.roll(7, now=NOW + timedelta(days=i)))
        svc._save({"7": {**svc._load()["7"], "items": {}}})  # dọn rương
    assert all(r.rarity.key == "C" for r in results[:-1])
    assert results[-1].rarity.key in {"L", "E"} and results[-1].pity_triggered


# ── Chiến đấu ────────────────────────────────────────────────────────────────


def test_hit_with_bat_damages_and_stuns(tmp_path) -> None:
    svc = _svc(tmp_path)
    _seed(svc, {1: {GAY: 1}, 2: {}})
    out = _use(svc, 1, GAY, 2)
    assert out.error is None and any("mất 1 ❤️" in line for line in out.lines)

    victim = svc.get_inventory(2, now=NOW)
    assert victim.hp == MAX_HP - 1 and victim.stunned_until
    assert svc.get_inventory(1, now=NOW).items == {}


def test_knockout_drops_item_to_attacker(tmp_path) -> None:
    svc = _svc(tmp_path)
    _seed(svc, {1: {BUA: 1}, 2: {DAO: 1}})
    out = _use(svc, 1, BUA, 2)
    assert any("hạ gục" in line for line in out.lines)

    attacker, victim = svc.get_inventory(1, now=NOW), svc.get_inventory(2, now=NOW)
    assert attacker.items == {DAO: 1} and attacker.kills == 1
    assert victim.items == {} and victim.hp == MAX_HP and victim.stunned_until

    # Bất tỉnh: không quay, không dùng đồ được
    assert svc.roll(2, now=NOW).blocked


def test_shield_blocks_but_arrow_pierces(tmp_path) -> None:
    svc = _svc(tmp_path)
    _seed(svc, {1: {DAO: 1, CUNG: 1}, 2: {KHIEN: 1}})
    out = _use(svc, 1, DAO, 2)
    assert "đỡ đòn" in out.lines[0]
    assert svc.get_inventory(2, now=NOW).hp == MAX_HP

    _seed(svc, {1: {CUNG: 1}, 2: {KHIEN: 1}})
    _use(svc, 1, CUNG, 2)
    victim = svc.get_inventory(2, now=NOW)
    assert victim.hp == MAX_HP - 2 and victim.items == {KHIEN: 1}


def test_phoenix_revives_without_dropping(tmp_path) -> None:
    svc = _svc(tmp_path)
    _seed(svc, {1: {BUA: 1}, 2: {PHUONG: 1, DAO: 1}})
    out = _use(svc, 1, BUA, 2)
    assert any("hồi sinh" in line for line in out.lines)
    victim = svc.get_inventory(2, now=NOW)
    assert victim.items == {DAO: 1} and victim.hp == MAX_HP and not victim.stunned_until


def test_poison_ticks_hourly_and_antidote_cures(tmp_path) -> None:
    svc = _svc(tmp_path)
    _seed(svc, {1: {DOC: 1}, 2: {GIAI: 1}})
    _use(svc, 1, DOC, 2)
    assert svc.get_inventory(2, now=NOW + timedelta(minutes=59)).hp == MAX_HP
    later = svc.get_inventory(2, now=NOW + timedelta(hours=1, minutes=5))
    assert later.hp == MAX_HP - 1 and later.poisoned and later.events

    _use(svc, 2, GIAI, now=NOW + timedelta(hours=1, minutes=10))
    cured = svc.get_inventory(2, now=NOW + timedelta(hours=5))
    assert not cured.poisoned and cured.hp == MAX_HP


def test_poison_knockout_credits_poisoner(tmp_path) -> None:
    svc = _svc(tmp_path)
    _seed(svc, {1: {DOC: 1}, 2: {DA: 1}})
    _use(svc, 1, DOC, 2)
    victim = svc.get_inventory(2, now=NOW + timedelta(hours=3, minutes=1))
    assert victim.stunned_until and victim.items == {} and not victim.poisoned
    assert svc.get_inventory(1, now=NOW).kills == 1


def test_tied_player_needs_a_friend_with_scissors(tmp_path) -> None:
    svc = _svc(tmp_path)
    _seed(svc, {1: {DAY: 1}, 2: {GAY: 1, KEO: 1}, 3: {KEO: 1}})
    _use(svc, 1, DAY, 2)

    assert "bị trói" in _use(svc, 2, GAY, 1).error
    assert svc.roll(2, now=NOW).blocked
    assert _use(svc, 2, KEO, 3).error  # bị trói thì không tự cắt được

    _use(svc, 3, KEO, 2)
    assert _use(svc, 2, GAY, 1).error is None


def test_firecracker_hits_multiple_and_dragon_hits_everyone(tmp_path) -> None:
    svc = _svc(tmp_path)
    _seed(svc, {1: {PHAO: 1, RONG: 1}, 2: {}, 3: {}, 4: {}, 5: {}})
    _use(svc, 1, PHAO, 2, 3, 4, 5)
    hp = {u: svc.get_inventory(u, now=NOW).hp for u in (2, 3, 4, 5)}
    assert hp == {2: 2, 3: 2, 4: 2, 5: 3}  # tối đa 3 mục tiêu

    _use(svc, 1, RONG)
    hp = {u: svc.get_inventory(u, now=NOW).hp for u in (1, 2, 3, 4, 5)}
    assert hp == {1: 3, 2: 1, 3: 1, 4: 1, 5: 2}


def test_invisibility_dodges_attacks(tmp_path) -> None:
    svc = _svc(tmp_path)
    _seed(svc, {1: {GAY: 1}, 2: {AO: 1}})
    _use(svc, 2, AO)
    out = _use(svc, 1, GAY, 2, now=NOW + timedelta(minutes=30))
    assert out.error and "tàng hình" in out.error
    assert _use(svc, 1, GAY, 2, now=NOW + timedelta(hours=3)).error is None


def test_steal_salt_trap_luck_and_extra_roll(tmp_path) -> None:
    svc = _svc(tmp_path)
    _seed(svc, {1: {MOC: 1, MUOI: 2, CHUOI: 1, CO: 1, DONG_HO: 1, CUI: 1}, 2: {DA: 1, BUA: 1}})

    _use(svc, 1, MOC, 2)
    assert BUA in svc.get_inventory(1, now=NOW).items

    assert "vô dụng" in _use(svc, 1, MUOI, 2).lines[0]
    _use(svc, 1, CUI, 2)
    _use(svc, 1, MUOI, 2)
    assert svc.get_inventory(2, now=NOW).stunned_until  # 3 - 1 - 2 = hạ gục

    _use(svc, 1, CHUOI, 2)
    assert svc.roll(2, now=NOW + timedelta(hours=2)).rarity.key == "C"

    _use(svc, 1, CO)
    lucky = svc.roll(1, now=NOW)
    assert lucky.luck_applied and lucky.rarity.key in {"L", "E", "R"}
    _use(svc, 1, DONG_HO)
    assert svc.roll(1, now=NOW).bonus_used


def test_hp_refills_next_day(tmp_path) -> None:
    svc = _svc(tmp_path)
    _seed(svc, {1: {DAO: 1}, 2: {}})
    _use(svc, 1, DAO, 2)
    assert svc.get_inventory(2, now=NOW).hp == 1
    assert svc.get_inventory(2, now=NOW + timedelta(days=1)).hp == MAX_HP


def test_use_errors_change_nothing(tmp_path) -> None:
    svc = _svc(tmp_path)
    _seed(svc, {1: {GAY: 1, KHIEN: 1, MOC: 1, KEO: 1}, 2: {}})
    assert _use(svc, 1, GAY).error  # thiếu mục tiêu
    assert _use(svc, 1, GAY, 1).error  # tự đánh mình
    assert _use(svc, 1, KHIEN).error  # đồ bị động
    assert _use(svc, 1, MOC, 2).error  # rương trống
    assert _use(svc, 1, KEO, 2).error  # không bị trói
    assert svc.get_inventory(1, now=NOW).items == {GAY: 1, KHIEN: 1, MOC: 1, KEO: 1}


def test_heal_and_gift(tmp_path) -> None:
    svc = _svc(tmp_path)
    _seed(svc, {1: {DAO: 1, BANG: 1, LI_XI: 1}, 2: {}, 3: {DA: BAG_SIZE}})
    _use(svc, 1, DAO, 2)
    _use(svc, 1, BANG, 2)
    assert svc.get_inventory(2, now=NOW).hp == 2

    out = _use(svc, 1, LI_XI)
    assert len(out.lines) == 1  # người 3 rương đầy nên không nhận
    assert svc.get_inventory(2, now=NOW).bag == 1


# ── Tìm tên, Gemini, định dạng ───────────────────────────────────────────────


class _Resp:
    def __init__(self, text):
        self.text = text


class _Models:
    def __init__(self, text=None, error=None):
        self.text, self.error, self.prompts = text, error, []

    def generate_content(self, model, contents):
        self.prompts.append(contents)
        if self.error:
            raise self.error
        return _Resp(self.text)


class _Client:
    def __init__(self, **kwargs):
        self.models = _Models(**kwargs)


def test_find_owned_items_ignores_accents(tmp_path) -> None:
    svc = _svc(tmp_path)
    _seed(svc, {1: {GAY: 1, DOC: 1, GIAI: 1, DAY: 1}})
    assert svc.find_owned_items(1, "gay") == [GAY]
    assert svc.find_owned_items(1, "thuoc doc") == [DOC]
    assert svc.find_owned_items(1, "day") == [DAY]
    assert sorted(svc.find_owned_items(1, "doc")) == sorted([DOC, GIAI])


def test_story_prompt_contains_outcome_and_fallback(tmp_path) -> None:
    ok = GachaService(data_file=tmp_path / "a.json", client=_Client(text="Bốp!"))
    assert ok.generate_use_text(GAY, "An", ["Bình: chê An"], "Bình", "Bình mất 1 ❤️") == "Bốp!"
    prompt = ok.client.models.prompts[0]
    assert "chê An" in prompt and "Bình mất 1 ❤️" in prompt

    broken = GachaService(data_file=tmp_path / "b.json", client=_Client(error=RuntimeError()))
    assert "Gậy Bóng Chày" in broken.generate_use_text(GAY, "An", [], outcome="x")


def test_formatting(tmp_path) -> None:
    svc = _svc(tmp_path, random.Random(1))
    result = svc.roll(1, now=NOW)
    text = svc.format_roll("An", result)
    assert result.item in text and ITEMS[result.item].desc in text and f"/{BAG_SIZE} ô" in text

    inv_text = svc.format_inventory("An", svc.get_inventory(1, now=NOW))
    assert "Rương đồ · An" in inv_text and "❤️❤️❤️" in inv_text

    use = svc.format_use("An", GAY, "dòng 1\ndòng 2", "Bình", ["💥 Bình mất 1 ❤️"])
    assert "**Đánh**" in use and "> dòng 1\n> dòng 2" in use and use.endswith("mất 1 ❤️")
    assert ITEM_RARITY[GAY].label in use
