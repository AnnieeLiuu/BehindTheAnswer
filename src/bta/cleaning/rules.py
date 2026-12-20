"""清理規則：把實價登錄的一列變成「保留的交易」或「排除紀錄」。

規則（允許的建物型態、備註關鍵字、時間窗）寫在 config/cleaning_rules.yaml；
這裡只負責套用。每筆排除都記下全部原因與規則版本，事後可以稽核、統計排除比例。
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import yaml

from bta.cleaning.units import (
    age_years,
    parse_built_date,
    parse_roc_date,
    sqm_to_ping,
    unit_price_wan_per_ping,
)
from bta.geo.address import road_key
from bta.seasons import CITY_NAMES, Season

DEFAULT_RULES_PATH = Path(__file__).resolve().parents[3] / "config" / "cleaning_rules.yaml"

_BUILDINGS_RE = re.compile(r"建物(\d+)")
_PARKING_COUNT_RE = re.compile(r"車位(\d+)")


@dataclass(frozen=True)
class CleaningRules:
    version: int
    window_years: int
    allowed_building_types: frozenset[str]
    allowed_main_uses: frozenset[str]
    note_exclusions: tuple[tuple[str, tuple[str, ...]], ...]


def load_rules(path: Path = DEFAULT_RULES_PATH) -> CleaningRules:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    return CleaningRules(
        version=int(raw["version"]),
        window_years=int(raw["window_years"]),
        allowed_building_types=frozenset(raw["allowed_building_types"]),
        allowed_main_uses=frozenset(raw["allowed_main_uses"]),
        note_exclusions=tuple((item["reason"], tuple(item["keywords"])) for item in raw["note_exclusions"]),
    )


@dataclass(frozen=True)
class CleanTransaction:
    id: str
    season: str
    city: str
    district: str
    address_raw: str
    address_key: str | None
    trade_date: date
    building_type: str
    main_use: str
    floor_raw: str
    total_floors_raw: str
    total_price_wan: float
    parking_price_wan: float
    parking_count: int
    parking_type: str
    parking_area_sqm: float
    building_area_ping: float  # 含車位
    net_area_ping: float  # 扣車位
    unit_price_wan_per_ping: float | None
    parking_unsplit: bool
    built_date: date | None
    age_years: float | None
    rooms: int | None
    has_elevator: bool
    source_key: str
    source_row: int
    rule_version: int


@dataclass(frozen=True)
class Exclusion:
    id: str
    season: str
    source_key: str
    source_row: int
    reasons: tuple[str, ...]
    rule_version: int


def _float_or_none(text: str) -> float | None:
    try:
        return float(text)
    except ValueError:
        return None


def _int_or_none(text: str) -> int | None:
    return int(text) if text.isdigit() else None


def _years_before(d: date, years: int) -> date:
    try:
        return d.replace(year=d.year - years)
    except ValueError:  # 2/29 往回推到非閏年
        return d.replace(year=d.year - years, day=28)


def clean_row(
    row: Mapping[str, str],
    *,
    city: str,
    season: Season,
    source_key: str,
    source_row: int,
    rules: CleaningRules,
    as_of: date,
) -> CleanTransaction | Exclusion:
    reasons: list[str] = []

    target = row["交易標的"]
    if not target.startswith("房地"):
        reasons.append("not_house_and_land")
    if row["建物型態"] not in rules.allowed_building_types:
        reasons.append("building_type")
    if row["主要用途"] not in rules.allowed_main_uses:
        reasons.append("main_use")
    buildings = _BUILDINGS_RE.search(row["交易筆棟數"])
    if buildings is None or int(buildings.group(1)) != 1:
        reasons.append("multi_building")

    has_parking = "車位" in target
    building_sqm = _float_or_none(row["建物移轉總面積平方公尺"])
    parking_sqm = _float_or_none(row["車位移轉總面積平方公尺"] or "0") if has_parking else 0.0
    if building_sqm is None or parking_sqm is None or building_sqm - parking_sqm <= 0:
        reasons.append("invalid_area")

    trade: date | None
    try:
        trade = parse_roc_date(row["交易年月日"])
    except ValueError:
        trade = None
        reasons.append("invalid_trade_date")
    built = parse_built_date(row["建築完成年月"])
    if trade is not None:
        if trade < _years_before(as_of, rules.window_years):
            reasons.append("out_of_window")
        if built is not None and built > trade:
            reasons.append("built_after_trade")

    note = row["備註"]
    for reason, keywords in rules.note_exclusions:
        if any(k in note for k in keywords):
            reasons.append(reason)

    if reasons:
        return Exclusion(
            id=row["編號"],
            season=season.code,
            source_key=source_key,
            source_row=source_row,
            reasons=tuple(reasons),
            rule_version=rules.version,
        )

    # 走到這裡時 trade、building_sqm、parking_sqm 都已確認有效。
    assert trade is not None and building_sqm is not None and parking_sqm is not None
    total_yuan = int(row["總價元"])
    parking_yuan = int(row["車位總價元"] or "0") if has_parking else 0
    parking_unsplit = has_parking and (parking_yuan == 0 or parking_sqm == 0)
    unit_price = (
        None
        if parking_unsplit
        else unit_price_wan_per_ping(total_yuan, parking_yuan, building_sqm, parking_sqm)
    )
    parking_count = _PARKING_COUNT_RE.search(row["交易筆棟數"])

    return CleanTransaction(
        id=row["編號"],
        season=season.code,
        city=city,
        district=row["鄉鎮市區"],
        address_raw=row["土地位置建物門牌"],
        address_key=road_key(row["土地位置建物門牌"], city_name=CITY_NAMES[city], district=row["鄉鎮市區"]),
        trade_date=trade,
        building_type=row["建物型態"],
        main_use=row["主要用途"],
        floor_raw=row["移轉層次"],
        total_floors_raw=row["總樓層數"],
        total_price_wan=total_yuan / 10_000,
        parking_price_wan=parking_yuan / 10_000,
        parking_count=int(parking_count.group(1)) if parking_count else 0,
        parking_type=row["車位類別"],
        parking_area_sqm=parking_sqm,
        building_area_ping=sqm_to_ping(building_sqm),
        net_area_ping=sqm_to_ping(building_sqm - parking_sqm),
        unit_price_wan_per_ping=unit_price,
        parking_unsplit=parking_unsplit,
        built_date=built,
        age_years=age_years(built, trade),
        rooms=_int_or_none(row["建物現況格局-房"]),
        has_elevator=row["電梯"] == "有",
        source_key=source_key,
        source_row=source_row,
        rule_version=rules.version,
    )
