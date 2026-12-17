"""測試守門：沒有 db／live 標記的測試，碰任何外部系統都直接失敗，而不是讓錯誤被吞掉。

封鎖的層次：
- DNS：socket.getaddrinfo（httpx、socket.create_connection 都會先經過這裡）
- socket：socket.socket.connect／connect_ex（直接用 IP 連線也擋）
- 資料庫：psycopg 透過 C 函式庫 libpq 連線，不經過 Python socket，所以要另外擋 psycopg 的 connect
- 設定：get_settings() 與它背後的 load_dotenv，避免讀到 .env 裡真的網址與金鑰
"""

import socket

import psycopg
import pytest

import bta.settings

# import 時記住原本的 get_settings：守門可能被套用不只一次，屆時模組屬性已經是被換掉的版本。
_REAL_GET_SETTINGS = bta.settings.get_settings

SECRET_ENV_VARS = (
    "DATABASE_URL",
    "TEST_DATABASE_URL",
    "BTA_GCS_BUCKET",
    "BTA_GCP_PROJECT",
    "TDX_CLIENT_ID",
    "TDX_CLIENT_SECRET",
)


class NetworkBlocked(RuntimeError):
    """單元測試嘗試碰外部系統。需要的話請加上 @pytest.mark.db 或 @pytest.mark.live。"""


def _blocked(what: str):
    def fail(*args, **kwargs):
        raise NetworkBlocked(f"單元測試不可{what}；需要的話請標記 @pytest.mark.db 或 @pytest.mark.live")

    fail._bta_blocked = True
    return fail


def block_external(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in SECRET_ENV_VARS:
        monkeypatch.delenv(name, raising=False)

    monkeypatch.setattr(socket, "getaddrinfo", _blocked("查詢 DNS"))
    monkeypatch.setattr(socket.socket, "connect", _blocked("建立網路連線"))
    monkeypatch.setattr(socket.socket, "connect_ex", _blocked("建立網路連線"))

    monkeypatch.setattr(psycopg, "connect", _blocked("連線資料庫"))
    monkeypatch.setattr(psycopg.Connection, "connect", classmethod(_blocked("連線資料庫")))
    monkeypatch.setattr(psycopg.AsyncConnection, "connect", classmethod(_blocked("連線資料庫")))

    # 先清掉快取，再換掉 get_settings 與 load_dotenv：
    # 就算某個模組早就 `from bta.settings import get_settings` 拿到原本的函式，
    # 它執行時查的 load_dotenv 是模組層的名字，一樣會被擋下。
    _REAL_GET_SETTINGS.cache_clear()
    monkeypatch.setattr(bta.settings, "get_settings", _blocked("讀取設定（請由參數傳入設定值）"))
    monkeypatch.setattr(bta.settings, "load_dotenv", _blocked("讀取 .env"))
