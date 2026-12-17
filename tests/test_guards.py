"""守門機制本身的測試：沒有 db／live 標記的測試，碰任何外部系統都要立刻失敗。"""

import os
import socket

import psycopg
import pytest

import bta.settings
from bta.settings import get_settings as copied_get_settings  # import 時抄下的原本函式
from tests._guards import SECRET_ENV_VARS, NetworkBlocked, block_external


def test_dns_lookup_is_blocked():  # 封鎖發生在 DNS 查詢之前，離線時結果也一樣
    with pytest.raises(NetworkBlocked):
        socket.getaddrinfo("example.com", 80)


def test_socket_connect_is_blocked():
    with pytest.raises(NetworkBlocked):
        socket.create_connection(("127.0.0.1", 9), timeout=1)


def test_raw_socket_connect_is_blocked():  # 不經過 getaddrinfo 的直接連線也要擋
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        with pytest.raises(NetworkBlocked):
            s.connect(("127.0.0.1", 9))
    finally:
        s.close()


def test_psycopg_is_blocked():  # psycopg 走 libpq（C），不經過 Python socket
    with pytest.raises(NetworkBlocked):
        psycopg.connect("postgresql://127.0.0.1:1/x")


def test_psycopg_classmethod_is_blocked():
    with pytest.raises(NetworkBlocked):
        psycopg.Connection.connect("postgresql://127.0.0.1:1/x")


def test_settings_are_blocked():
    with pytest.raises(NetworkBlocked):
        bta.settings.get_settings()


def test_settings_blocked_even_through_a_copied_reference():
    # 模擬某個模組早就 `from bta.settings import get_settings`：手上是原本的函式，換掉模組屬性影響不到它，
    # 但它執行時查的 load_dotenv 是模組層的名字，所以一樣會被擋下。
    assert copied_get_settings is not bta.settings.get_settings
    with pytest.raises(NetworkBlocked):
        copied_get_settings()


@pytest.mark.parametrize("name", SECRET_ENV_VARS)
def test_block_external_clears_secret_env_vars(name):
    # 先放一個假值再執行守門；只檢查「目前沒有」的話，環境本來就沒設時會無條件通過。
    mp = pytest.MonkeyPatch()
    try:
        mp.setenv(name, "postgresql://user:pw@real-host/db")
        block_external(mp)
        assert name not in os.environ
    finally:
        mp.undo()


@pytest.mark.db
def test_db_marked_tests_are_not_blocked():
    # 不連線，只確認守門沒有套用在 db 測試上
    assert not getattr(socket.getaddrinfo, "_bta_blocked", False)


def test_guard_clears_every_env_var_settings_reads():
    # 用一個會記錄被讀取鍵名的 Mapping 呼叫 from_env，自動得到 Settings 讀的所有環境變數；
    # 之後新增設定卻忘了加進清除清單，這個測試就會失敗。
    class Recorder(dict):
        def __init__(self):
            super().__init__()
            self.keys_read = set()

        def get(self, key, default=None):
            self.keys_read.add(key)
            return default

    env = Recorder()
    bta.settings.Settings.from_env(env)
    assert env.keys_read, "from_env 應該透過 get() 讀取環境變數"
    assert env.keys_read <= set(SECRET_ENV_VARS), f"漏掉：{env.keys_read - set(SECRET_ENV_VARS)}"
