"""專案設定。

只有 get_settings() 會讀環境變數，而且要到第一次被呼叫時才讀（import 這個模組不會讀）。
其他模組一律由參數接收設定值，不自己讀 os.environ；測試因此能在不碰 .env 的情況下傳入假設定。
"""

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from functools import lru_cache

from dotenv import load_dotenv


def _get(env: Mapping[str, str], name: str) -> str | None:
    return env.get(name) or None


@dataclass(frozen=True)
class Settings:
    database_url: str | None = field(default=None, repr=False)
    test_database_url: str | None = field(default=None, repr=False)
    gcs_bucket: str | None = None
    gcp_project: str | None = None
    tdx_client_id: str | None = None
    tdx_client_secret: str | None = field(default=None, repr=False)

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> "Settings":
        return cls(
            database_url=_get(env, "DATABASE_URL"),
            test_database_url=_get(env, "TEST_DATABASE_URL"),
            gcs_bucket=_get(env, "BTA_GCS_BUCKET"),
            gcp_project=_get(env, "BTA_GCP_PROJECT"),
            tdx_client_id=_get(env, "TDX_CLIENT_ID"),
            tdx_client_secret=_get(env, "TDX_CLIENT_SECRET"),
        )


@lru_cache
def get_settings() -> Settings:
    load_dotenv()
    return Settings.from_env(os.environ)
