import uuid

import pytest

from bta.cold_store import ColdStoreConflict, GcsColdStore, LocalColdStore
from tests._env import read_env


def test_local_put_get_list(tmp_path):
    store = LocalColdStore(tmp_path)
    store.put("raw/x/1.parquet", b"abc")
    assert store.get("raw/x/1.parquet") == b"abc"
    assert store.list("raw/") == ["raw/x/1.parquet"]


def test_local_list_filters_by_prefix_and_sorts(tmp_path):
    store = LocalColdStore(tmp_path)
    for key in ["raw/b/2", "raw/a/1", "other/3"]:
        store.put(key, b"x")
    assert store.list("raw/") == ["raw/a/1", "raw/b/2"]


def test_local_exists(tmp_path):
    store = LocalColdStore(tmp_path)
    assert not store.exists("k")
    store.put("k", b"a")
    assert store.exists("k")


def test_put_same_content_is_noop(tmp_path):
    store = LocalColdStore(tmp_path)
    store.put("k", b"a")
    store.put("k", b"a")
    assert store.get("k") == b"a"


def test_put_different_content_raises(tmp_path):
    store = LocalColdStore(tmp_path)
    store.put("k", b"a")
    with pytest.raises(ColdStoreConflict):
        store.put("k", b"b")
    assert store.get("k") == b"a"  # 原本的內容沒有被覆蓋


@pytest.mark.parametrize("bad", ["../escape", "/abs/path", "raw/../../x", ""])
def test_local_rejects_keys_outside_root(tmp_path, bad):
    with pytest.raises(ValueError):
        LocalColdStore(tmp_path).put(bad, b"x")


@pytest.mark.live
def test_gcs_roundtrip():
    bucket, project = read_env("BTA_GCS_BUCKET"), read_env("BTA_GCP_PROJECT")
    if not (bucket and project):
        pytest.skip("需要 .env 的 BTA_GCS_BUCKET 與 BTA_GCP_PROJECT")
    store = GcsColdStore(bucket, project)
    prefix = f"tmp/test-{uuid.uuid4().hex[:8]}/"
    key = prefix + "a.bin"
    try:
        store.put(key, b"hello")
        store.put(key, b"hello")  # 相同內容：不做事
        assert store.get(key) == b"hello"
        assert store.exists(key)
        assert store.list(prefix) == [key]
        with pytest.raises(ColdStoreConflict):
            store.put(key, b"changed")
    finally:
        store._delete_for_tests(key)
