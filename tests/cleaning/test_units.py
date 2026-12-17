"""單位與日期換算。數值為手算，範例取自 114S2 實價登錄真實資料。"""

from datetime import date

import pytest

from bta.cleaning.units import (
    age_years,
    parse_built_date,
    parse_roc_date,
    sqm_to_ping,
    unit_price_wan_per_ping,
)


def test_parse_roc_date():
    assert parse_roc_date("1140507") == date(2025, 5, 7)


@pytest.mark.parametrize("bad", ["114050", "1141332", "abcdefg", "", "11405070"])
def test_parse_roc_date_rejects(bad):
    with pytest.raises(ValueError):
        parse_roc_date(bad)


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("0990729", date(2010, 7, 29)),
        ("", None),
        ("05404", None),  # 真實資料：非 7 碼
        ("056", None),
        ("013", None),
        ("1131399", None),  # 日期不存在
    ],
)
def test_parse_built_date(raw, expected):
    assert parse_built_date(raw) == expected


def test_sqm_to_ping():
    assert sqm_to_ping(56.55) == pytest.approx(17.1063, abs=1e-4)


def test_age_years():
    assert age_years(date(2010, 7, 29), date(2025, 5, 7)) == 14.8


def test_age_years_unknown_built_date():
    assert age_years(None, date(2025, 5, 7)) is None


def test_age_years_built_after_trade_is_unknown():  # 預售屋分件登記會出現這種情況
    assert age_years(date(2026, 1, 1), date(2025, 5, 7)) is None


def test_unit_price_without_parking():  # 文山區興隆路一段那筆
    assert unit_price_wan_per_ping(13_800_000, 0, 56.55, 0.0) == pytest.approx(80.67, abs=0.01)


def test_unit_price_deducts_parking():
    assert unit_price_wan_per_ping(20_000_000, 2_000_000, 100.0, 30.0) == pytest.approx(85.01, abs=0.01)


@pytest.mark.parametrize("building, parking", [(30.0, 30.0), (20.0, 30.0)])
def test_unit_price_rejects_non_positive_area(building, parking):
    with pytest.raises(ValueError):
        unit_price_wan_per_ping(10_000_000, 0, building, parking)
