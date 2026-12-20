"""地址正規化與路段 key。範例地址取自 114S2 實價登錄真實資料。"""

import pytest

from bta.geo.address import normalize, road_key


@pytest.mark.parametrize(
    "raw, city_name, district, key",
    [
        ("臺北市大同區民權西路２９２巷２２號", "臺北市", "大同區", "臺北市大同區民權西路"),
        ("臺北市文山區興隆路一段１０１號六樓", "臺北市", "文山區", "臺北市文山區興隆路一段"),
        ("新北市林口區竹林路６０６巷１６號三樓之２", "新北市", "林口區", "新北市林口區竹林路"),
        ("新北市林口區文化三路一段５５５巷１１號八樓", "新北市", "林口區", "新北市林口區文化三路一段"),
        ("台北市大安區仁愛路３段1~30號", "臺北市", "大安區", "臺北市大安區仁愛路三段"),  # 台→臺、３段→三段
        ("大安區仁愛路三段5號", "臺北市", "大安區", "臺北市大安區仁愛路三段"),  # 缺市名時補上
        ("臺北市中正區市民大道一段１００號", "臺北市", "中正區", "臺北市中正區市民大道一段"),  # 大道
        ("新北市板橋區府中街１０號", "新北市", "板橋區", "新北市板橋區府中街"),  # 街
        # 路名中間有「路」字：不能切在第一個「路」（114S2 真實地址）
        ("新北市三重區車路頭街１００巷２號", "新北市", "三重區", "新北市三重區車路頭街"),
        # 路名後面接「有名字的巷」：要切在路名
        ("新北市五股區登林路貿商巷１弄２號", "新北市", "五股區", "新北市五股區登林路"),
        ("新北市新莊區中正路新建巷１５弄２號", "新北市", "新莊區", "新北市新莊區中正路"),
    ],
)
def test_road_key(raw, city_name, district, key):
    assert road_key(raw, city_name=city_name, district=district) == key


def test_same_road_written_differently_gets_same_key():
    variants = ["臺北市大安區仁愛路三段1號", "台北市大安區仁愛路３段２號", "大安區 仁愛路 3段 5號"]
    assert {road_key(v, city_name="臺北市", district="大安區") for v in variants} == {
        "臺北市大安區仁愛路三段"
    }


@pytest.mark.parametrize("raw", ["新北市新店區自強新村３號", "新北市五股區崙頂６巷２號"])
def test_address_without_road_has_no_key(raw):
    assert road_key(raw, city_name="新北市", district=raw[3:6]) is None


def test_normalize():
    assert normalize("台北市 大安區仁愛路３段１號") == "臺北市大安區仁愛路三段1號"
