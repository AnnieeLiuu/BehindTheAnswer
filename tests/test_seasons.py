import pytest

from bta.seasons import CITY_CODES, CITY_NAMES, Season, raw_key


def test_season_parse():
    s = Season.parse("114S2")
    assert (s.roc_year, s.quarter, s.year, s.code) == (114, 2, 2025, "114S2")


@pytest.mark.parametrize("bad", ["114S5", "114S0", "114Q2", "S2", "", "114s2", "11402"])
def test_season_parse_rejects(bad):
    with pytest.raises(ValueError):
        Season.parse(bad)


def test_seasons_order_chronologically():
    assert Season.parse("113S4") < Season.parse("114S1") < Season.parse("114S2")


def test_latest_n_spans_years():
    assert [s.code for s in Season.latest_n(Season.parse("114S2"), 3)] == ["113S4", "114S1", "114S2"]


def test_latest_n_twenty_seasons_is_five_years():
    seasons = Season.latest_n(Season.parse("114S2"), 20)
    assert seasons[0].code == "109S3" and seasons[-1].code == "114S2" and len(seasons) == 20


def test_city_tables_agree():
    assert set(CITY_CODES.values()) == set(CITY_NAMES)
    assert CITY_NAMES["taipei"] == "臺北市" and CITY_NAMES["new_taipei"] == "新北市"


def test_raw_key():
    assert (
        raw_key("taipei", Season.parse("114S2"), "a_lvr_land_a.csv")
        == "raw/city=taipei/year=2025/quarter=2/a_lvr_land_a.parquet"
    )


def test_raw_key_rejects_unknown_city():
    with pytest.raises(ValueError):
        raw_key("kaohsiung", Season.parse("114S2"), "e_lvr_land_a.csv")
