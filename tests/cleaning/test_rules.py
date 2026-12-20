from datetime import date

import pytest

from bta.cleaning.rules import CleanTransaction, Exclusion, clean_row, load_rules
from bta.seasons import Season
from tests.fixtures.row_factory import make_row

AS_OF = date(2025, 10, 1)
KW = {"city": "taipei", "season": Season.parse("114S2"), "source_key": "k", "source_row": 3}


@pytest.fixture(scope="module")
def rules():
    return load_rules()


def test_valid_row_becomes_transaction(rules):
    t = clean_row(make_row(), **KW, rules=rules, as_of=AS_OF)
    assert isinstance(t, CleanTransaction) and t.unit_price_wan_per_ping == pytest.approx(80.67, abs=0.01)
    assert t.address_key == "臺北市文山區興隆路一段"


@pytest.mark.parametrize(
    "overrides, reason",
    [
        ({"交易標的": "土地"}, "not_house_and_land"),
        ({"建物型態": "透天厝"}, "building_type"),
        ({"主要用途": "商業用"}, "main_use"),
        ({"交易筆棟數": "土地1建物2車位0"}, "multi_building"),
        ({"交易年月日": "114050"}, "invalid_trade_date"),
        ({"交易年月日": "1090101"}, "out_of_window"),
        ({"建築完成年月": "1150101"}, "built_after_trade"),
        ({"備註": "預售屋、或土地及建物分件登記；"}, "presale_split"),
        ({"備註": "親友、員工、共有人或其他特殊關係間之交易；"}, "related_party"),
        ({"備註": "其他增建；"}, "extension"),
        (
            {
                "建物移轉總面積平方公尺": "20.0",
                "車位移轉總面積平方公尺": "20.0",
                "交易標的": "房地(土地+建物)+車位",
                "車位總價元": "1000000",
            },
            "invalid_area",
        ),
    ],
)
def test_exclusion_reasons(rules, overrides, reason):
    r = clean_row(make_row(**overrides), **KW, rules=rules, as_of=AS_OF)
    assert isinstance(r, Exclusion) and reason in r.reasons


def test_multiple_reasons_all_recorded(rules):
    r = clean_row(make_row(建物型態="透天厝", 備註="急買急賣；"), **KW, rules=rules, as_of=AS_OF)
    assert set(r.reasons) == {"building_type", "urgent_sale"}


@pytest.mark.parametrize(
    "overrides",
    [
        {"交易標的": "房地(土地+建物)+車位", "車位總價元": "0", "車位移轉總面積平方公尺": "12.0"},
        {"交易標的": "房地(土地+建物)+車位", "車位總價元": "1500000", "車位移轉總面積平方公尺": "0.0"},
    ],
)
def test_parking_unsplit_is_flagged_not_excluded(rules, overrides):
    t = clean_row(make_row(**overrides), **KW, rules=rules, as_of=AS_OF)
    assert t.parking_unsplit and t.unit_price_wan_per_ping is None


@pytest.mark.parametrize("built", ["", "05404"])
def test_unparseable_built_date_keeps_row(rules, built):
    t = clean_row(make_row(建築完成年月=built), **KW, rules=rules, as_of=AS_OF)
    assert isinstance(t, CleanTransaction) and t.built_date is None and t.age_years is None


def test_repo_rules_file_loads():
    assert load_rules().version == 1
