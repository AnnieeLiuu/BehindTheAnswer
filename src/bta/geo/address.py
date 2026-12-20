"""地址正規化與路段 key。

同一條路的各種寫法（全形／半形、台／臺、２段／2段／二段）要得到同一個 key，
地理編碼才能先去重再查：幾十萬筆交易 → 一兩萬條路。key 只到路段，所以座標精度的上限也是路段。
"""

import re
import unicodedata

_DIGIT_TO_ZH = dict(zip("123456789", "一二三四五六七八九", strict=True))
_SECTION_RE = re.compile(r"([1-9])段")
_ROAD = r"(.+?(?:大道|路|街))([一二三四五六七八九]段)?"
# 優先：路名（加 N 段）後面緊接門牌（數字、巷、弄、號）或地址結尾。
# 例：「車路頭街100巷」不能切在「車路」，因為「車路」後面接的是「頭」。
_ROAD_BEFORE_NUMBER_RE = re.compile(_ROAD + r"(?=[0-9]|巷|弄|號|$)")
# 退而求其次：最短的路名。例：「登林路貿商巷1弄」是「路名＋有名字的巷」，要切在「登林路」。
_ROAD_SHORTEST_RE = re.compile(_ROAD)


def normalize(addr: str) -> str:
    text = unicodedata.normalize("NFKC", addr)
    text = re.sub(r"\s+", "", text).replace("台", "臺")
    return _SECTION_RE.sub(lambda m: _DIGIT_TO_ZH[m.group(1)] + "段", text)


def road_key(addr: str, *, city_name: str, district: str) -> str | None:
    """回傳「市＋區＋路名（N段）」；沒有可辨識的路、街、大道時回 None。"""
    text = normalize(addr)
    city_name, district = normalize(city_name), normalize(district)
    text = text.removeprefix(city_name).removeprefix(district)
    m = _ROAD_BEFORE_NUMBER_RE.match(text) or _ROAD_SHORTEST_RE.match(text)
    if m is None:
        return None
    return f"{city_name}{district}{m.group(1)}{m.group(2) or ''}"
