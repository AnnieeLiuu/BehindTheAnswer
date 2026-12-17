"""給 db／live 測試讀取設定值用。只讀、不寫入 os.environ，避免影響其他測試。

不用 bta.settings.get_settings()：它會呼叫 load_dotenv()，把 .env 整份寫進 os.environ。
"""

import os
from pathlib import Path

from dotenv import dotenv_values

DEFAULT_ENV_FILE = Path(__file__).resolve().parents[1] / ".env"


def read_env(name: str, env_file: Path = DEFAULT_ENV_FILE) -> str | None:
    value = os.environ.get(name)
    if value:
        return value
    if env_file.exists():
        return dotenv_values(env_file).get(name) or None
    return None
