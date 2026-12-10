from types import SimpleNamespace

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
