import pytest

from tests._guards import block_external


@pytest.fixture(autouse=True)
def _guard_external(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """沒有 db／live 標記的測試，一律封鎖外部系統。"""
    if request.node.get_closest_marker("db") or request.node.get_closest_marker("live"):
        return
    block_external(monkeypatch)
