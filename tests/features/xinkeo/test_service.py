from app.features.xinkeo.service import XinKeoService


def test_xinkeo_roll_has_consistent_result() -> None:
    service = XinKeoService.__new__(XinKeoService)
    result = service.roll()
    expected = {
        (0, 0): "Keo Âm",
        (1, 1): "Keo Dương",
        (0, 1): "Keo Âm Dương",
        (1, 0): "Keo Âm Dương",
    }

    assert result["result"] == expected[(result["keo1"], result["keo2"])]
    assert result["icon1"] in {":white_circle:", ":black_circle:"}
    assert result["icon2"] in {":white_circle:", ":black_circle:"}
