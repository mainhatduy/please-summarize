from datetime import datetime
from random import SystemRandom
from types import SimpleNamespace

import pytest

from app.core.storage import load_json_dict, save_json_dict
from app.features.luck.pixel_art import PixelArtService
from app.features.luck.service import _FALLBACK_V2_SPECS, TIERS, FortuneService


class _FakeModels:
    def __init__(self, response_text: str | None = None, error: Exception | None = None) -> None:
        self._response_text = response_text
        self._error = error

    def generate_content(self, **_kwargs):
        if self._error is not None:
            raise self._error
        return SimpleNamespace(text=self._response_text)


class _FakeClient:
    def __init__(self, response_text: str | None = None, error: Exception | None = None) -> None:
        self.models = _FakeModels(response_text=response_text, error=error)


def test_fallback_v2_specs_match_model_vocabulary() -> None:
    vocab = PixelArtService(idle_unload_seconds=0).vocab
    service = PixelArtService(idle_unload_seconds=0)

    for tier in TIERS:
        entries = _FALLBACK_V2_SPECS[tier.name]
        assert len(entries) >= 3
        for symbol, prompt in entries:
            assert symbol.strip()
            sanitized, content_count, unknown = service.sanitize_caption(prompt)
            assert unknown == [], f"Unexpected OOV words in fallback for {tier.name}: {unknown}"
            assert sanitized == prompt
            assert content_count >= 2
            assert all(word in vocab for word in prompt.split())


def test_v2_daily_history_is_independent_from_v1(tmp_path) -> None:
    v1_file = tmp_path / "v1.json"
    v2_file = tmp_path / "v2.json"
    service = FortuneService(
        client=_FakeClient(),
        history_file=v1_file,
        history_v2_file=v2_file,
    )

    v1_result = service.roll(user_id=101, messages=[])
    assert v1_result.already_rolled is False
    assert service.has_rolled_v2_today(101) is False

    service.record_v2_roll(101)
    assert service.has_rolled_v2_today(101) is True
    assert service.has_rolled_v2_today(202) is False


@pytest.mark.parametrize(
    ("timestamp", "is_new_year"),
    [
        ("2026-12-31T16:59:59Z", False),
        ("2026-12-31T17:00:00Z", True),
        ("2027-01-01T16:59:59Z", True),
        ("2027-01-01T17:00:00Z", False),
    ],
)
def test_both_luck_commands_use_new_year_tiers_in_gmt_plus_7(
    tmp_path, monkeypatch, timestamp, is_new_year
) -> None:
    service = FortuneService(client=_FakeClient(), history_file=tmp_path / "v1.json")
    requested_at = datetime.fromisoformat(timestamp)
    expected_names = ["SSS", "S"] if is_new_year else ["SSS", "S", "A", "B", "C", "D"]
    expected_weights = [5, 10] if is_new_year else [5, 10, 14, 50, 20, 1]

    def choose_last(_random, population, *, weights, k):
        assert [tier.name for tier in population] == expected_names
        assert weights == expected_weights
        assert k == 1
        return [population[-1]]

    monkeypatch.setattr(SystemRandom, "choices", choose_last)

    result = service.roll(user_id=101, requested_at=requested_at)
    assert result.tier is not None
    assert result.tier.name == expected_names[-1]
    assert service.roll_v2_tier(requested_at=requested_at).name == expected_names[-1]


def test_both_daily_limits_reset_at_midnight_gmt_plus_7(tmp_path) -> None:
    v1_file = tmp_path / "v1.json"
    v2_file = tmp_path / "v2.json"
    service = FortuneService(client=_FakeClient(), history_file=v1_file, history_v2_file=v2_file)
    before_midnight = datetime.fromisoformat("2026-12-31T16:59:59Z")
    midnight = datetime.fromisoformat("2026-12-31T17:00:00Z")

    assert not service.roll(101, requested_at=before_midnight).already_rolled
    assert service.roll(101, requested_at=before_midnight).already_rolled
    assert not service.roll(101, requested_at=midnight).already_rolled
    assert service.roll(101, requested_at=midnight).already_rolled

    service.record_v2_roll(101, requested_at=before_midnight)
    assert service.has_rolled_v2_today(101, requested_at=before_midnight)
    assert not service.has_rolled_v2_today(101, requested_at=midnight)
    service.record_v2_roll(101, requested_at=midnight)
    assert service.has_rolled_v2_today(101, requested_at=midnight)

    for history_file in (v1_file, v2_file):
        assert load_json_dict(history_file)["101"] == "2027-01-01T00:00:00+07:00"


def test_legacy_local_history_is_converted_to_gmt_plus_7(tmp_path) -> None:
    history_file = tmp_path / "legacy.json"
    last_roll = datetime.fromisoformat("2026-12-31T17:00:00Z")
    save_json_dict(history_file, {"101": last_roll.astimezone().replace(tzinfo=None).isoformat()})
    service = FortuneService(client=_FakeClient(), history_v2_file=history_file)

    assert service.has_rolled_v2_today(101, requested_at=last_roll)
    next_midnight = datetime.fromisoformat("2027-01-01T17:00:00Z")
    assert not service.has_rolled_v2_today(101, requested_at=next_midnight)


def test_generate_v2_spec_parses_valid_gemini_payload() -> None:
    payload = (
        '{"symbol": "🐱 Mèo Code Đêm", '
        '"pixel_prompt": "front-view cute golden cat with glowing computer", '
        '"fortune_msg": "Hôm nay gõ phím mượt như bơ, deploy một phát ăn ngay."}'
    )
    vocab = PixelArtService(idle_unload_seconds=0).vocab
    service = FortuneService(client=_FakeClient(response_text=payload))

    spec = service.generate_v2_spec(TIERS[0], ["vừa fix xong bug"], vocab_words=vocab.keys())

    assert spec.used_fallback is False
    assert spec.symbol == "🐱 Mèo Code Đêm"
    assert spec.pixel_prompt == "front-view cute golden cat with glowing computer"
    assert "deploy" in spec.fortune_msg


def test_generate_v2_spec_falls_back_on_oov_prompt_and_api_error() -> None:
    vocab = PixelArtService(idle_unload_seconds=0).vocab

    oov_payload = (
        '{"symbol": "🌀 Vật Thể Lạ", '
        '"pixel_prompt": "front-view xyzfoobar qwertyuiop", '
        '"fortune_msg": "Vẫn có quẻ bình an cho bạn."}'
    )
    oov_service = FortuneService(client=_FakeClient(response_text=oov_payload))
    oov_spec = oov_service.generate_v2_spec(TIERS[3], ["hello"], vocab_words=vocab.keys())

    assert oov_spec.used_fallback is True
    assert oov_spec.symbol == "🌀 Vật Thể Lạ"
    assert all(word in vocab for word in oov_spec.pixel_prompt.split())

    err_service = FortuneService(client=_FakeClient(error=RuntimeError("API down")))
    err_spec = err_service.generate_v2_spec(TIERS[5], ["hello"], vocab_words=vocab.keys())

    assert err_spec.used_fallback is True
    assert err_spec.fortune_msg == TIERS[5].fortune_msg
    assert all(word in vocab for word in err_spec.pixel_prompt.split())
