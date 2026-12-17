"""冷層儲存：原始資料只增不改。

同一個 key 再寫一次：內容相同就不做事；內容不同就拋 ColdStoreConflict，絕不覆蓋。
正式用 GcsColdStore，測試用 LocalColdStore（本機資料夾，不碰網路）。
"""

import base64
import hashlib
from pathlib import Path, PurePosixPath
from typing import Protocol


class ColdStoreConflict(Exception):
    """同一個 key 已經有不同內容。冷層只增不改，所以不能覆蓋。"""


class ColdStore(Protocol):
    def put(self, key: str, data: bytes) -> None: ...
    def get(self, key: str) -> bytes: ...
    def exists(self, key: str) -> bool: ...
    def list(self, prefix: str) -> list[str]: ...


def _check_key(key: str) -> str:
    p = PurePosixPath(key)
    if not key or p.is_absolute() or ".." in p.parts or key.startswith("\\") or ":" in key:
        raise ValueError(f"不合法的 key：{key!r}")
    return key


class LocalColdStore:
    def __init__(self, root: Path) -> None:
        self.root = Path(root)

    def _path(self, key: str) -> Path:
        return self.root.joinpath(*PurePosixPath(_check_key(key)).parts)

    def put(self, key: str, data: bytes) -> None:
        path = self._path(key)
        if path.exists():
            if path.read_bytes() != data:
                raise ColdStoreConflict(key)
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def get(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def exists(self, key: str) -> bool:
        return self._path(key).exists()

    def list(self, prefix: str) -> list[str]:
        keys = (p.relative_to(self.root).as_posix() for p in self.root.rglob("*") if p.is_file())
        return sorted(k for k in keys if k.startswith(prefix))


class GcsColdStore:
    """Google Cloud Storage 實作。認證用 ADC（gcloud auth application-default login），不存金鑰檔。

    project 同時當作 quota project：不指定的話，用量會算到各台電腦 ADC 的預設專案，
    那個專案若沒連帳單，GCS 會回 403。
    """

    def __init__(self, bucket: str, project: str) -> None:
        from google.cloud import storage  # 延遲載入：單元測試不需要這個套件的連線設定

        client = storage.Client(project=project, client_options={"quota_project_id": project})
        self._bucket = client.bucket(bucket)
        self._client = client

    def put(self, key: str, data: bytes) -> None:
        from google.api_core.exceptions import PreconditionFailed

        blob = self._bucket.blob(_check_key(key))
        try:
            # if_generation_match=0：只有物件「不存在」時才寫入，兩個程式同時寫也不會互相覆蓋。
            blob.upload_from_string(data, if_generation_match=0)
        except PreconditionFailed:
            blob.reload()
            local_md5 = base64.b64encode(hashlib.md5(data).digest()).decode()
            if blob.md5_hash != local_md5:
                raise ColdStoreConflict(key) from None

    def get(self, key: str) -> bytes:
        return self._bucket.blob(_check_key(key)).download_as_bytes()

    def exists(self, key: str) -> bool:
        return self._bucket.blob(_check_key(key)).exists()

    def list(self, prefix: str) -> list[str]:
        return sorted(b.name for b in self._client.list_blobs(self._bucket, prefix=prefix))

    def _delete_for_tests(self, key: str) -> None:
        """只給 live 測試清理暫存物件用。冷層本身不提供刪除。"""
        if not key.startswith("tmp/"):
            raise ValueError("只能刪除 tmp/ 底下的測試物件")
        self._bucket.blob(_check_key(key)).delete()
