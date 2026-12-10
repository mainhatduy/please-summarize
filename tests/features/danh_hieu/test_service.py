import json
from datetime import datetime, timedelta

import pytest

from app.features.danh_hieu.service import DanhHieuService, TitleAward


class _Resp:
    def __init__(self, text):
        self.text = text


class _Models:
    def __init__(self, text=None, error=None):
        self.text, self.error, self.prompts = text, error, []

    def generate_content(self, model, contents, config=None):
        self.prompts.append(contents)
        if self.error:
            raise self.error
        return _Resp(self.text)


class _Client:
    def __init__(self, **kwargs):
        self.models = _Models(**kwargs)


MESSAGES = [("An", "đi ăn phở không"), ("Bình", "3h sáng rồi ngủ đi"), ("An", "ăn tiếp")]


def test_daily_lock_is_per_channel_and_resets(tmp_path) -> None:
    service = DanhHieuService(data_file=tmp_path / "dh.json", client=_Client())
    now = datetime(2026, 12, 10, 8, 30)

    assert not service.status(1, today=now.date()).used
    service.mark_used(1, 42, "An", jump_url="https://x/1", now=now)

    st = service.status(1, today=now.date())
    assert st.used and st.by_name == "An" and st.by_id == 42 and st.jump_url == "https://x/1"
    assert not service.status(2, today=now.date()).used
    assert not service.status(1, today=(now + timedelta(days=1)).date()).used

    text = service.format_already_used(st)
    assert "An" in text and "08:30" in text and "https://x/1" in text


def test_pick_members_by_activity() -> None:
    msgs = [("A", "x")] * 3 + [("B", "x")] * 5 + [("C", "x")]
    assert DanhHieuService.pick_members(msgs, limit=2) == ["B", "A"]


def test_generate_filters_unknown_and_duplicate_names(tmp_path) -> None:
    payload = {
        "awards": [
            {"name": "an", "title": "🍜 Thánh Rủ Ăn", "reason": "Rủ ăn 2 lần"},
            {"name": "An", "title": "🍜 Trùng", "reason": "x"},
            {"name": "Người Lạ", "title": "👻 Ma", "reason": "x"},
            {"name": "Bình", "title": "🌙 Cú Đêm 3h Sáng", "reason": "Thức tới 3h"},
        ]
    }
    service = DanhHieuService(
        data_file=tmp_path / "dh.json", client=_Client(text=json.dumps(payload))
    )
    awards = service.generate(MESSAGES)

    assert [(a.name, a.title) for a in awards] == [
        ("An", "🍜 Thánh Rủ Ăn"),
        ("Bình", "🌙 Cú Đêm 3h Sáng"),
    ]
    assert "đi ăn phở không" in service.client.models.prompts[0]


@pytest.mark.parametrize(
    "client",
    [
        _Client(error=RuntimeError("down")),
        _Client(text="không phải json"),
        _Client(text='{"awards": []}'),
    ],
)
def test_generate_raises_on_bad_gemini(tmp_path, client) -> None:
    service = DanhHieuService(data_file=tmp_path / "dh.json", client=client)
    with pytest.raises(RuntimeError):
        service.generate(MESSAGES)


def test_format_awards() -> None:
    awards = [
        TitleAward(name="An", title="🍜 Thánh Rủ Ăn", reason="Rủ ăn 2 lần"),
        TitleAward(name="Bình", title="🌙 Cú Đêm", reason=""),
    ]
    text = DanhHieuService.format_awards(awards, "An", 3)
    assert "**🍜 Thánh Rủ Ăn** · An\n-# Rủ ăn 2 lần" in text
    assert text.endswith("**🌙 Cú Đêm** · Bình")
    assert "3 tin nhắn" in text and "mở bởi An" in text
