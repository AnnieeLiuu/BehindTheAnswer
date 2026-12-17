"""實價登錄的季別、城市代碼，以及冷層的檔案路徑規則。"""

import re
from dataclasses import dataclass

# 實價登錄 zip 內檔名的城市代碼（例：a_lvr_land_a.csv 是臺北市）
CITY_CODES = {"a": "taipei", "f": "new_taipei"}
CITY_NAMES = {"taipei": "臺北市", "new_taipei": "新北市"}

_SEASON_RE = re.compile(r"(\d{2,3})S([1-4])")


@dataclass(frozen=True, order=True)
class Season:
    """實價登錄的季別，例如 114S2 = 民國 114 年第 2 季 = 2025 Q2。"""

    roc_year: int
    quarter: int

    @classmethod
    def parse(cls, text: str) -> "Season":
        m = _SEASON_RE.fullmatch(text)
        if not m:
            raise ValueError(f"季別格式應為 <民國年>S<1-4>，例如 114S2：{text!r}")
        return cls(int(m.group(1)), int(m.group(2)))

    @property
    def code(self) -> str:
        return f"{self.roc_year}S{self.quarter}"

    @property
    def year(self) -> int:
        return self.roc_year + 1911

    @classmethod
    def latest_n(cls, end: "Season", n: int) -> list["Season"]:
        """以 end 為最新一季，往前取 n 季（含 end），由舊到新排列。"""
        index = end.roc_year * 4 + (end.quarter - 1)
        return [cls(i // 4, i % 4 + 1) for i in range(index - n + 1, index + 1)]


def raw_key(city: str, season: Season, csv_name: str) -> str:
    """冷層中某季某城市原始檔的位置；副檔名換成 .parquet。"""
    if city not in CITY_NAMES:
        raise ValueError(f"未知的城市：{city!r}（可用：{sorted(CITY_NAMES)}）")
    stem = csv_name.rsplit(".", 1)[0]
    return f"raw/city={city}/year={season.year}/quarter={season.quarter}/{stem}.parquet"
