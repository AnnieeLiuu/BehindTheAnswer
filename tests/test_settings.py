import os
import subprocess
import sys

from bta.settings import Settings


def test_from_env_reads_values():
    s = Settings.from_env({"DATABASE_URL": "postgresql://x", "BTA_GCS_BUCKET": "b", "BTA_GCP_PROJECT": "p"})
    assert s.database_url == "postgresql://x"
    assert s.gcs_bucket == "b"
    assert s.gcp_project == "p"
    assert s.tdx_client_id is None


def test_from_env_treats_empty_as_none():
    assert Settings.from_env({"DATABASE_URL": ""}).database_url is None


def test_repr_hides_secrets():
    s = Settings.from_env({"DATABASE_URL": "postgresql://u:pw@h/db", "TDX_CLIENT_SECRET": "sss"})
    assert "pw@h" not in repr(s)
    assert "sss" not in repr(s)


def test_importing_every_module_loads_no_settings():
    # 在獨立的子程序裡載入所有 bta.* 模組：若任何模組在 import 時呼叫 get_settings()，快取就不會是空的。
    code = (
        "import importlib, pkgutil, bta, bta.settings as s\n"
        "[importlib.import_module(m.name) for m in pkgutil.walk_packages(bta.__path__, 'bta.')]\n"
        "assert s.get_settings.cache_info().currsize == 0\n"
    )
    env = {k: os.environ[k] for k in ("PATH", "SYSTEMROOT") if k in os.environ}
    subprocess.run([sys.executable, "-c", code], check=True, env=env)
