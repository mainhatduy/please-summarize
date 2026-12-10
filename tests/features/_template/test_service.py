"""Test mẫu cho feature mẫu: copy sang tests/features/<ten_feature>/test_service.py."""

import random

from app.features._template.service import TemplateService


def test_pick_returns_one_of_the_options() -> None:
    service = TemplateService(rng=random.Random(0))
    assert service.pick("phở | cơm | bún") in {"phở", "cơm", "bún"}


def test_pick_returns_none_without_options() -> None:
    assert TemplateService().pick(" | ") is None
