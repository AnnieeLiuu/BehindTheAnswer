"""單位與日期換算（純函式）。

實價登錄的陷阱：
- 日期是民國年 7 碼 yyyMMdd（1140507 = 2025-05-07）。
- 原始的「單價元平方公尺」含車位，不能直接用；要扣掉車位的價格與面積再算。
- 交易日一定是 7 碼，壞掉就該排除；建築完成年月有 05404、056 這類非 7 碼值，只能當成「未知」。
"""

from datetime import date

SQM_PER_PING = 3.30579
DAYS_PER_YEAR = 365.2425


def _roc7(text: str) -> date:
    if len(text) != 7 or not text.isdigit():
        raise ValueError(f"民國日期應為 7 碼 yyyMMdd：{text!r}")
    return date(int(text[:3]) + 1911, int(text[3:5]), int(text[5:]))


def parse_roc_date(text: str) -> date:
    """交易日：嚴格解析，格式錯或日期不存在就拋 ValueError。"""
    return _roc7(text)


def parse_built_date(text: str) -> date | None:
    """建築完成日：寬鬆解析，無法解析就回 None（屋齡未知），不讓整批匯入中斷。"""
    try:
        return _roc7(text)
    except ValueError:
        return None


def sqm_to_ping(sqm: float) -> float:
    return sqm / SQM_PER_PING


def age_years(built: date | None, traded: date) -> float | None:
    """屋齡（年，一位小數）。建築日未知或晚於交易日（預售屋）時回 None。"""
    if built is None or built > traded:
        return None
    return round((traded - built).days / DAYS_PER_YEAR, 1)


def unit_price_wan_per_ping(
    total_yuan: int, parking_yuan: int, building_sqm: float, parking_sqm: float
) -> float:
    """扣除車位後的單價（萬元／坪）。"""
    net_sqm = building_sqm - parking_sqm
    if net_sqm <= 0:
        raise ValueError(f"扣除車位後的建物面積必須大於 0：{building_sqm} - {parking_sqm}")
    return (total_yuan - parking_yuan) / 10_000 / sqm_to_ping(net_sqm)
