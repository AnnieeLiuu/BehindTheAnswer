# 第 1 期：買房資料管線 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.
>
> **本專案另有規定（CLAUDE.md、docs/workflow.md）**：一次只做一個任務；每個任務一個 GitHub issue；做完停下來考使用者，作答紀錄寫進私人 repo `learning-notes`，不寫進本 repo。

**Goal:** 把台北市、新北市近 5 年的實價登錄成屋買賣資料，經冷層（GCS Parquet）→ 清理 → 地理編碼 → 最近捷運站，存成 Neon 上一個乾淨、可查、每筆都能追回原文的資料庫。

**Architecture:** 原始 CSV 只做格式轉換（不清理）就存進冷層，只增不改；清理規則是純函式加一份有版本號的 YAML，從冷層「整季刪除再重建」熱層，結果可重現。座標與最近站以 `address_key` 為鍵存在獨立的表，重建交易時不會遺失。外部服務（GCS、Neon、Nominatim、TDX）都包在小介面後面；單元測試被守門機制擋住所有對外連線。

**Tech Stack:** Python 3.12、uv、pytest、ruff、psycopg 3、pyarrow、httpx、PyYAML、python-dotenv、google-cloud-storage；GitHub Actions。

**Spec:** `docs/superpowers/specs/2026-12-13-behindtheanswer-housing-design.md`（§2 非目標、§5.1–5.4、§6、§7 第 1 期、§8）

## Global Constraints

- 零成本：只用免費方案（Neon、GCS Always Free 區域＋預算警示、Nominatim、TDX、GitHub Actions）。
- 範圍：台北市（檔名代碼 `a`）＋新北市（`f`），成屋買賣檔 `<code>_lvr_land_a.csv`（zip 內檔名比對不分大小寫），交易日在近 5 年內；不匯入預售屋（`_b`）與租賃（`_c`）；**成屋檔中的預售屋分件登記也排除**（設計文件 §2 非目標）。
- 1 坪 = 3.30579 平方公尺；金額以萬元存放與顯示。
- 民國年 + 1911 = 西元年。`交易年月日` 一律 7 碼 `yyyMMdd`；`建築完成年月` 通常 7 碼，但真實資料有 `05404`、`056`、`013` 這類非 7 碼值。
- 季別格式 `114S2`＝民國 114 年第 2 季＝2025 Q2。下載網址：`https://plvr.land.moi.gov.tw/DownloadSeason?season=<季別>&type=zip&fileName=lvr_landcsv.zip`。
- CSV 為 UTF-8 含 BOM；第 1 列中文欄名、第 2 列英文欄名、第 3 列起是資料。
- 交易唯一鍵：`編號`。冷層 key 是來源追溯的依據（`source_key`＋`source_row`）。
- 冷層路徑：`raw/city=<taipei|new_taipei>/year=<YYYY>/quarter=<Q>/<原檔名>.parquet`，只增不改；Parquet metadata 存原始 CSV 的 sha256。
- `CITY_NAMES = {"taipei": "臺北市", "new_taipei": "新北市"}`。
- Nominatim：每秒最多 1 次請求、User-Agent 固定為 `BehindTheAnswer/0.1 (+https://github.com/AnnieeLiuu/BehindTheAnswer)`、結果永久快取；README 標示 © OpenStreetMap contributors（ODbL）。
- **設定不在 import 時讀取**：只有 `bta.settings.get_settings()` 會讀環境變數（第一次呼叫才讀，有快取）；其餘模組一律由參數接收設定值。機密欄位 `repr=False`。
- **測試隔離**：
  - 預設 `pytest` 不跑 `db`、`live` 標記的測試。
  - 沒有標記的測試由 `tests/_guards.py` 的 autouse fixture 封鎖：`socket.getaddrinfo`、`socket.socket.connect`、`psycopg.connect`、`bta.settings.get_settings` 一律拋 `NetworkBlocked`，並清掉 `DATABASE_URL`、`TEST_DATABASE_URL`、`BTA_GCS_BUCKET`、`TDX_*` 環境變數。
  - `db` 測試只用 `TEST_DATABASE_URL`，連上後先確認 `bta_env` 表的內容是 `'test'`，否則立刻失敗；每次跑在自己的暫存 schema。
  - `live` 測試不呼叫 `get_settings()`（它會把 `.env` 寫進 `os.environ`），改用 `tests/_env.py` 的 `read_env(name)`（`dotenv_values`，只讀不寫）。
- **三道防線，檢查內容一致**：
  1. 本機：`uv run --frozen ruff check .`、`uv run --frozen ruff format --check .`、`uv run --frozen pytest`。
  2. pre-push hook（`.githooks/pre-push`，進版控、LF 換行、可執行；clone 後執行一次 `git config core.hooksPath .githooks`）：跑上面三個指令。永遠不碰外部系統。hook 檢查的是工作目錄，不是要 push 的 commit。
  3. CI（GitHub Actions）：`check` job 跑同樣三個指令，**不設任何 secret**；`db` job 用 secret `TEST_DATABASE_URL`（Neon `test` 分支）跑 `pytest -m "db and not live"`。`main` 設 ruleset：`check` 通過才能合併。
- ruff `line-length = 110`；commit 身分 `AnnieeLiuu <111739778+AnnieeLiuu@users.noreply.github.com>`。

## Review Focus

1. **預售屋分件登記混在成屋檔裡**（114S2 新北房地交易約 34%）：建築完成日晚於交易日，會算出負屋齡 → 排除，原因 `presale_split`（Task 6）。
2. **允許的建物型態裡混有店面、辦公**（`主要用途` 為商業用、辦公用、工業用）→ 依 `主要用途` 排除，原因 `main_use`（Task 6）。
3. **規則改版後重建**：v1 保留、v2 排除的交易必須從熱層消失；同一季重建兩次結果相同（Task 8）。
4. **非 7 碼的建築完成年月**（`05404`、`056`、`013`）：不可中斷整批匯入；建築日設為 `None`，交易保留（Task 4、Task 6）。
5. **有車位但車位價格或面積為 0**：價格扣了、面積沒扣會低估單價 → 標記 `parking_unsplit`，不算單價（Task 6）。

## 檔案結構

```text
.gitattributes                    .githooks/* 用 LF；tests/fixtures/** 不轉換
.python-version                   3.12
.githooks/pre-push                pre-push hook
.github/workflows/ci.yml          check job、db job
pyproject.toml, uv.lock, README.md, .env.example
config/cleaning_rules.yaml        清理規則（版本、型態、用途、備註關鍵字、時間窗）
migrations/001_init.sql           熱層 schema
src/bta/
  settings.py                     Settings、get_settings()
  seasons.py                      季別、城市代碼、冷層 key
  cold_store.py                   ColdStore 介面、LocalColdStore、GcsColdStore
  cleaning/units.py               日期、面積、單價（純函式）
  cleaning/rules.py               清理規則（純函式＋YAML）
  geo/address.py                  地址正規化與路段 key
  geo/geocoder.py                 Nominatim client
  geo/pilot.py                    試驗抽樣與報告
  geo/nearest.py                  haversine、最近站
  db.py                           連線、migration、repository
  raw_ingest.py                   下載 → Parquet → 冷層
  pipeline.py                     冷層 → 清理 → 熱層
  stations.py                     TDX client、站點與站序
  cli.py                          `bta` 指令
tests/
  _guards.py, _env.py, conftest.py
  fixtures/（row_factory.py、lvr_sample.csv、tdx_*.json）
docs/workflow.md                  協作流程細節（從 CLAUDE.md 拆出）
docs/geocoding_pilot.md           試驗報告（Task 11 產出）
```

---

## Task 0：開工前準備（不寫程式）

- [ ] **Step 1：本計畫、CLAUDE.md、docs/workflow.md 已 commit 到 `main` 並 push**（只改文件，規則允許）。
- [ ] **Step 2：保留舊骨架再刪分支**：`git tag archive/geo-phase1 origin/phase1-data-pipeline && git push origin archive/geo-phase1`，再 `git branch -D phase1-data-pipeline && git push origin --delete phase1-data-pipeline`。之後參考舊檔一律用 `git show archive/geo-phase1:<path>`。
- [ ] **Step 3：清掉殘留快取**：刪除 `src/`、`tests/` 底下的 `__pycache__`。
- [ ] **Step 4：開分支**：`git switch main && git pull --ff-only && git switch -c phase1-housing-data && git push -u origin phase1-housing-data`
- [ ] **Step 5：GitHub**：建 milestone「第 1 期：資料管線」、label `task`／`bug`／`learning`；Task 1–13 各開一個 issue（目標、為什麼這樣設計、驗收條件、要學會的概念）。

---

## Task 1：乾淨骨架與延遲讀取的設定

**要學會的概念**：`pyproject.toml`、`uv.lock`、`.python-version` 各自的角色；為什麼設定要延遲讀取、由參數傳入（PickForMe Q11）；`repr=False` 為什麼能防止機密出現在錯誤訊息裡。

**Files:**
- Create: `pyproject.toml`, `.python-version`, `README.md`, `.env.example`, `src/bta/__init__.py`, `src/bta/settings.py`, `tests/test_settings.py`

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) class Settings`：`database_url: str | None`、`test_database_url: str | None`、`gcs_bucket: str | None`、`tdx_client_id: str | None`、`tdx_client_secret: str | None`；機密欄位（兩個網址、`tdx_client_secret`）用 `field(repr=False)`
  - `Settings.from_env(env: Mapping[str, str]) -> Settings`（讀 `DATABASE_URL`、`TEST_DATABASE_URL`、`BTA_GCS_BUCKET`、`TDX_CLIENT_ID`、`TDX_CLIENT_SECRET`；空字串視為 `None`）
  - `get_settings() -> Settings`（`functools.lru_cache`；呼叫時才 `load_dotenv()` 再 `from_env(os.environ)`）

- [ ] **Step 1：寫 `pyproject.toml`**：以 `git show archive/geo-phase1:pyproject.toml` 為底，`description` 改為「首購族買房行情 chatbot：用實價登錄現算答案並攤開計算過程」；dependencies 只放 `httpx`、`psycopg[binary]`、`pyarrow`、`pyyaml`、`python-dotenv`、`google-cloud-storage`；dev 放 `pytest`、`ruff`；pytest markers `db`、`live`，`addopts = "-m 'not db and not live'"`。寫 `.python-version`（`3.12`），執行 `uv sync`。
- [ ] **Step 2：寫失敗的測試** `tests/test_settings.py`

```python
def test_from_env_reads_values():
    s = Settings.from_env({"DATABASE_URL": "postgresql://x", "BTA_GCS_BUCKET": "b"})
    assert s.database_url == "postgresql://x" and s.gcs_bucket == "b" and s.tdx_client_id is None

def test_from_env_treats_empty_as_none():
    assert Settings.from_env({"DATABASE_URL": ""}).database_url is None

def test_repr_hides_secrets():
    s = Settings.from_env({"DATABASE_URL": "postgresql://u:pw@h/db", "TDX_CLIENT_SECRET": "sss"})
    assert "pw@h" not in repr(s) and "sss" not in repr(s)

def test_importing_every_module_loads_no_settings():
    code = ("import pkgutil, importlib, bta, bta.settings as s\n"
            "[importlib.import_module(m.name) for m in pkgutil.walk_packages(bta.__path__, 'bta.')]\n"
            "assert s.get_settings.cache_info().currsize == 0")
    subprocess.run([sys.executable, "-c", code], check=True, env={"PATH": os.environ["PATH"]})
```

- [ ] **Step 3：跑測試確認失敗**：`uv run pytest tests/test_settings.py -v` → FAIL（`ModuleNotFoundError: bta.settings`）
- [ ] **Step 4：實作 `src/bta/settings.py`**
- [ ] **Step 5：跑測試確認通過** → PASS；`uv run ruff check .`、`uv run ruff format --check .` 無錯誤
- [ ] **Step 6：寫 `.env.example`**（上述 5 個變數，值留空）、`README.md`（專案說明、開發指令、clone 後要做的設定、資料來源：內政部實價登錄開放資料、© OpenStreetMap contributors）
- [ ] **Step 7：Commit**

---

## Task 2：測試守門、pre-push hook、CI、CLAUDE.md 長度檢查

**要學會的概念**：為什麼測試「連不到就失敗」比「連不到就吞掉錯誤」安全（PickForMe Q13）；psycopg 透過 C 函式庫 libpq 連線，擋 Python socket 擋不到它；本機、hook、CI 三道防線各擋什麼、沒擋什麼；`--no-verify` 只是口頭規定，branch ruleset 才是真正的關卡。

**Files:**
- Create: `tests/_guards.py`, `tests/_env.py`, `tests/conftest.py`, `tests/test_guards.py`, `tests/test_docs.py`, `.githooks/pre-push`, `.gitattributes`, `.github/workflows/ci.yml`

**Interfaces:**
- Produces:
  - `tests/_guards.py`：`class NetworkBlocked(RuntimeError)`；`block_external(monkeypatch) -> None`（封鎖項目見 Global Constraints）
  - `tests/conftest.py`：autouse fixture `_guard_external(request, monkeypatch)`：測試沒有 `db`／`live` 標記就呼叫 `block_external`
  - `tests/_env.py`：`read_env(name: str) -> str | None`（先看 `os.environ`，沒有再看 `dotenv_values(".env")`；不寫入 `os.environ`）
  - `CLAUDE_MD_MAX_LINES = 80`

- [ ] **Step 1：寫失敗的測試** `tests/test_guards.py`、`tests/test_docs.py`

```python
def test_dns_lookup_is_blocked():        # 封鎖發生在 DNS 之前，離線時也穩定
    with pytest.raises(NetworkBlocked): socket.getaddrinfo("example.com", 80)

def test_socket_connect_is_blocked():
    with pytest.raises(NetworkBlocked):
        socket.create_connection(("127.0.0.1", 9), timeout=1)

def test_psycopg_is_blocked():
    with pytest.raises(NetworkBlocked): psycopg.connect("postgresql://127.0.0.1:1/x")

def test_settings_are_blocked():
    with pytest.raises(NetworkBlocked): bta.settings.get_settings()

def test_secret_env_vars_are_cleared():
    assert "DATABASE_URL" not in os.environ and "TEST_DATABASE_URL" not in os.environ

def test_claude_md_within_limit():
    lines = (REPO_ROOT / "CLAUDE.md").read_text(encoding="utf-8").splitlines()
    assert len(lines) <= CLAUDE_MD_MAX_LINES, f"CLAUDE.md 有 {len(lines)} 行，上限 80；細節請移到 docs/"
```

- [ ] **Step 2：跑測試確認失敗**：`uv run pytest tests/test_guards.py tests/test_docs.py -v` → FAIL（`NetworkBlocked` 不存在）；`test_claude_md_within_limit` 此時應 PASS（CLAUDE.md 已在 Task 0 前拆過）
- [ ] **Step 3：實作 `_guards.py`、`_env.py`、`conftest.py`**
- [ ] **Step 4：跑測試確認通過**：`uv run pytest -v` → 全部 PASS
- [ ] **Step 5：pre-push hook**：
  - 寫 `.githooks/pre-push`（`#!/bin/sh`、`set -e`，依序跑 Global Constraints 的三個指令）。
  - `.gitattributes`：`.githooks/* text eol=lf`、`tests/fixtures/** -text`。
  - `git update-index --chmod=+x .githooks/pre-push`；`git config core.hooksPath .githooks`。
  - 驗證：故意加一個會失敗的測試，`git push` 應被擋下；刪掉後再推。
- [ ] **Step 6：CI**：`.github/workflows/ci.yml`，`astral-sh/setup-uv`、`uv sync --locked`。`check` job 跑三個指令，不設任何 secret。`db` job 先寫好，加上 `if: false`，Task 7 再打開。
- [ ] **Step 7：Commit 並 push**（會經過 hook），確認 GitHub Actions 綠燈。
- [ ] **Step 8：帶使用者在 GitHub 設 ruleset**：`main` 必須 `check` 通過才能合併、禁止 force push。

---

## Task 3：季別、城市代碼與冷層儲存（ColdStore）

**要學會的概念**：用介面（Protocol）把「存在哪裡」和「怎麼處理」分開；只增不改的好處；分區路徑方便整季重建與刪除；ADC 認證與「不存金鑰檔」。

**開工前**（CLAUDE.md）：一步步帶使用者建立 GCP 專案、GCS bucket（`us-central1`、Standard）、預算警示，並在本機跑 `gcloud auth application-default login`；bucket 名稱寫進 `.env` 的 `BTA_GCS_BUCKET`。

**Files:**
- Create: `src/bta/seasons.py`, `src/bta/cold_store.py`, `tests/test_seasons.py`, `tests/test_cold_store.py`

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True, order=True) class Season: roc_year: int; quarter: int`；`Season.parse(text: str) -> Season`；屬性 `code -> str`、`year -> int`（西元）；`Season.latest_n(end: Season, n: int) -> list[Season]`（由舊到新）
  - `CITY_CODES = {"a": "taipei", "f": "new_taipei"}`、`CITY_NAMES = {"taipei": "臺北市", "new_taipei": "新北市"}`
  - `raw_key(city: str, season: Season, csv_name: str) -> str`（副檔名改成 `.parquet`）
  - `class ColdStore(Protocol)`：`put(key: str, data: bytes) -> None`、`get(key: str) -> bytes`、`exists(key: str) -> bool`、`list(prefix: str) -> list[str]`
  - `class ColdStoreConflict(Exception)`：`put` 遇到同 key、內容不同時拋出；內容相同則不做事
  - `LocalColdStore(root: Path)`、`GcsColdStore(bucket: str)`

- [ ] **Step 1：寫失敗的測試**

```python
def test_season_parse():
    s = Season.parse("114S2")
    assert (s.roc_year, s.quarter, s.year, s.code) == (114, 2, 2025, "114S2")

@pytest.mark.parametrize("bad", ["114S5", "114Q2", "S2", ""])
def test_season_parse_rejects(bad):
    with pytest.raises(ValueError): Season.parse(bad)

def test_latest_n_spans_years():
    assert [s.code for s in Season.latest_n(Season.parse("114S2"), 3)] == ["113S4", "114S1", "114S2"]

def test_raw_key():
    assert raw_key("taipei", Season.parse("114S2"), "a_lvr_land_a.csv") == \
        "raw/city=taipei/year=2025/quarter=2/a_lvr_land_a.parquet"

def test_local_put_get_list(tmp_path):
    store = LocalColdStore(tmp_path); store.put("raw/x/1.parquet", b"abc")
    assert store.get("raw/x/1.parquet") == b"abc" and store.list("raw/") == ["raw/x/1.parquet"]

def test_put_same_content_is_noop(tmp_path):
    store = LocalColdStore(tmp_path); store.put("k", b"a"); store.put("k", b"a")
    assert store.get("k") == b"a"

def test_put_different_content_raises(tmp_path):
    store = LocalColdStore(tmp_path); store.put("k", b"a")
    with pytest.raises(ColdStoreConflict): store.put("k", b"b")

@pytest.mark.live
def test_gcs_roundtrip():   # bucket 用 read_env("BTA_GCS_BUCKET")；key 放 tmp/<uuid>，測完刪除
    ...
```

- [ ] **Step 2：跑測試確認失敗** → FAIL（模組不存在）
- [ ] **Step 3：實作**。`GcsColdStore` 用 `google.cloud.storage.Client()`（ADC），`put` 先比對既有 blob 的 md5；開工時查 google-cloud-storage 最新文件。
- [ ] **Step 4：跑測試確認通過** → PASS；`uv run pytest -m live tests/test_cold_store.py -v` → PASS
- [ ] **Step 5：Commit**

---

## Task 4：單位與日期換算（純函式）

**要學會的概念**：實價登錄的資料陷阱（民國年、日期碼數不一、平方公尺、車位含在總價裡）；為什麼單價要自己重算，不用原始的 `單價元平方公尺`；「交易日壞掉要排除」和「建築日壞掉只設為未知」為什麼處理方式不同。

**Files:**
- Create: `src/bta/cleaning/__init__.py`, `src/bta/cleaning/units.py`, `tests/cleaning/test_units.py`

**Interfaces:**
- Produces:
  - `SQM_PER_PING = 3.30579`
  - `parse_roc_date(text: str) -> date`：只接受 7 碼 `yyyMMdd`，否則拋 `ValueError`（交易日用）
  - `parse_built_date(text: str) -> date | None`：7 碼解析；空白、非 7 碼或日期不存在回 `None`（建築日用，不拋例外）
  - `sqm_to_ping(sqm: float) -> float`
  - `age_years(built: date | None, traded: date) -> float | None`：天數 ÷ 365.2425，四捨五入到 1 位；`built` 為 `None` 或晚於 `traded` 回 `None`
  - `unit_price_wan_per_ping(total_yuan: int, parking_yuan: int, building_sqm: float, parking_sqm: float) -> float`：`(總價 − 車位價) / 10000 ÷ sqm_to_ping(建物面積 − 車位面積)`；扣除後面積 ≤ 0 拋 `ValueError`

- [ ] **Step 1：寫失敗的測試**（數值為手算）

```python
def test_parse_roc_date():
    assert parse_roc_date("1140507") == date(2025, 5, 7)

@pytest.mark.parametrize("bad", ["114050", "1141332", "abcdefg", ""])
def test_parse_roc_date_rejects(bad):
    with pytest.raises(ValueError): parse_roc_date(bad)

@pytest.mark.parametrize("raw, expected", [
    ("0990729", date(2010, 7, 29)), ("", None), ("05404", None), ("056", None), ("013", None), ("1131399", None)])
def test_parse_built_date(raw, expected):
    assert parse_built_date(raw) == expected

def test_sqm_to_ping():
    assert sqm_to_ping(56.55) == pytest.approx(17.1063, abs=1e-4)

def test_age_years():
    assert age_years(date(2010, 7, 29), date(2025, 5, 7)) == 14.8
    assert age_years(None, date(2025, 5, 7)) is None
    assert age_years(date(2026, 1, 1), date(2025, 5, 7)) is None   # 建築日晚於交易日

def test_unit_price_without_parking():
    assert unit_price_wan_per_ping(13_800_000, 0, 56.55, 0.0) == pytest.approx(80.67, abs=0.01)

def test_unit_price_deducts_parking():
    assert unit_price_wan_per_ping(20_000_000, 2_000_000, 100.0, 30.0) == pytest.approx(85.01, abs=0.01)

def test_unit_price_rejects_non_positive_area():
    with pytest.raises(ValueError): unit_price_wan_per_ping(10_000_000, 0, 30.0, 30.0)
```

- [ ] **Step 2：跑測試確認失敗** → FAIL
- [ ] **Step 3：實作 `units.py`**
- [ ] **Step 4：跑測試確認通過** → PASS
- [ ] **Step 5：Commit**

---

## Task 5：地址正規化與路段 key

**要學會的概念**：Unicode 正規化（NFKC 全形轉半形）；同一條路的不同寫法要變成同一個 key（`２段`／`2段`／`二段`）；先正規化、去重，再呼叫外部服務；key 的設計決定了精度上限（只到路段）。

**Files:**
- Create: `src/bta/geo/__init__.py`, `src/bta/geo/address.py`, `tests/geo/test_address.py`

**Interfaces:**
- Produces:
  - `normalize(addr: str) -> str`：NFKC、`台` → `臺`、去空白、阿拉伯數字段號轉中文（`2段` → `二段`）
  - `road_key(addr: str, *, city_name: str, district: str) -> str | None`：回傳 `<市><區><路名[N段]>`；缺市名或區名時補上；沒有可辨識的路、街、大道時回 `None`

- [ ] **Step 1：寫失敗的測試**

```python
@pytest.mark.parametrize("raw, city_name, district, key", [
    ("臺北市大同區民權西路２９２巷２２號", "臺北市", "大同區", "臺北市大同區民權西路"),
    ("臺北市文山區興隆路一段１０１號六樓", "臺北市", "文山區", "臺北市文山區興隆路一段"),
    ("新北市林口區竹林路６０６巷１６號三樓之２", "新北市", "林口區", "新北市林口區竹林路"),
    ("新北市林口區文化三路一段５５５巷１１號八樓", "新北市", "林口區", "新北市林口區文化三路一段"),
    ("台北市大安區仁愛路３段1~30號", "臺北市", "大安區", "臺北市大安區仁愛路三段"),
    ("大安區仁愛路三段5號", "臺北市", "大安區", "臺北市大安區仁愛路三段"),
])
def test_road_key(raw, city_name, district, key):
    assert road_key(raw, city_name=city_name, district=district) == key

@pytest.mark.parametrize("raw", ["新北市新店區自強新村３號", "新北市五股區崙頂６巷２號"])
def test_address_without_road_has_no_key(raw):
    assert road_key(raw, city_name="新北市", district=raw[3:6]) is None
```

- [ ] **Step 2：跑測試確認失敗** → FAIL
- [ ] **Step 3：實作 `address.py`**（取第一個以 `路／街／大道` 結尾、可接 `N段` 的片段）
- [ ] **Step 4：跑測試確認通過** → PASS
- [ ] **Step 5：Commit**

---

## Task 6：清理規則（純函式＋YAML）

**要學會的概念**：規則寫在設定檔、程式只負責套用；每筆排除都記原因（可稽核）；規則版本號讓重建可重現；排除比例本身就是要回報的資料品質指標；設計文件的「非目標」（預售屋）怎麼落實成規則。

**Files:**
- Create: `config/cleaning_rules.yaml`, `src/bta/cleaning/rules.py`, `tests/fixtures/row_factory.py`, `tests/cleaning/test_rules.py`

**Interfaces:**
- Consumes: Task 4 全部函式；`road_key`（Task 5）；`CITY_NAMES`（Task 3）
- Produces:
  - `@dataclass(frozen=True) class CleaningRules`：`version: int`、`window_years: int`、`allowed_building_types: frozenset[str]`、`allowed_main_uses: frozenset[str]`、`note_exclusions: tuple[tuple[str, tuple[str, ...]], ...]`；`load_rules(path: Path = DEFAULT_RULES_PATH) -> CleaningRules`
  - `@dataclass(frozen=True) class CleanTransaction`：`id, season: str, city, district, address_raw, address_key: str | None, trade_date: date, building_type, main_use, floor_raw, total_floors_raw, total_price_wan: float, parking_price_wan: float, parking_count: int, parking_type: str, parking_area_sqm: float, building_area_ping: float（含車位）, net_area_ping: float（扣車位）, unit_price_wan_per_ping: float | None, parking_unsplit: bool, built_date: date | None, age_years: float | None, rooms: int | None, has_elevator: bool, source_key: str, source_row: int, rule_version: int`
  - `@dataclass(frozen=True) class Exclusion: id: str; season: str; source_key: str; source_row: int; reasons: tuple[str, ...]; rule_version: int`
  - `clean_row(row: Mapping[str, str], *, city: str, season: Season, source_key: str, source_row: int, rules: CleaningRules, as_of: date) -> CleanTransaction | Exclusion`
  - 結構性原因代碼：`not_house_and_land`、`building_type`、`main_use`、`multi_building`、`invalid_area`、`invalid_trade_date`、`built_after_trade`、`out_of_window`；另加 YAML 裡每條備註規則的 `reason`
- 規則：
  - `交易標的` 以 `房地` 開頭才保留。
  - `建物型態` 須在允許清單、`主要用途` 須在允許清單；`交易筆棟數` 解析出的建物數須為 1。
  - 交易日解析失敗 → `invalid_trade_date`；交易日早於 `as_of − window_years` 年 → `out_of_window`。
  - 建築日晚於交易日 → `built_after_trade`；建築日無法解析 → `built_date=None`，不排除。
  - 有車位（`交易標的` 含 `車位`）且車位價格或車位面積為 0 → `parking_unsplit=True`、`unit_price_wan_per_ping=None`（不排除，但不算單價）。
  - 一筆可同時有多個原因，全部記下。

`config/cleaning_rules.yaml`（初版；括號內是 114S2 台北／新北住宅類筆數，用來決定，見文末「待使用者決定」）：

```yaml
version: 1
window_years: 5
allowed_building_types:            # 114S2 的建物型態只有 5 種值；套房在舊季別才出現
  - 住宅大樓(11層含以上有電梯)
  - 華廈(10層含以下有電梯)
  - 公寓(5樓含以下無電梯)
  - 套房(1房1廳1衛)
allowed_main_uses: [住家用, 集合住宅]
note_exclusions:
  - {reason: presale_split, keywords: [預售屋、或土地及建物分件登記]}      # 968／3660
  - {reason: related_party, keywords: [親友, 員工, 共有人, 特殊關係, 配偶]}
  - {reason: debt, keywords: [債務, 債權]}
  - {reason: urgent_sale, keywords: [急買急賣]}
  - {reason: partial_share, keywords: [持分]}                               # 15／11
  - {reason: special_transaction, keywords: [瑕疵, 民情風俗, 政府機關標讓售, 都更, 重劃]}   # 15／17
  - {reason: extension, keywords: [增建, 頂樓加蓋]}                         # 1303／1790
  - {reason: unregistered_building, keywords: [未登記建物]}
```

- [ ] **Step 1：寫 fixture 與失敗的測試**。`make_row(**overrides) -> dict[str, str]`：預設值取自 114S2 文山區興隆路一段那筆（`總價元=13800000`、`建物移轉總面積平方公尺=56.55`、`建物型態=華廈(10層含以下有電梯)`、`主要用途=住家用`、`交易筆棟數=土地1建物1車位0`、`交易年月日=1140507`、`建築完成年月=0990729`），**備註改成空白**（原始資料這筆其實是親友交易，見註解）。

```python
AS_OF = date(2025, 10, 1); KW = dict(city="taipei", season=Season.parse("114S2"), source_key="k", source_row=3)

def test_valid_row_becomes_transaction(rules):
    t = clean_row(make_row(), **KW, rules=rules, as_of=AS_OF)
    assert isinstance(t, CleanTransaction) and t.unit_price_wan_per_ping == pytest.approx(80.67, abs=0.01)
    assert t.address_key == "臺北市文山區興隆路一段"

@pytest.mark.parametrize("overrides, reason", [
    ({"交易標的": "土地"}, "not_house_and_land"),
    ({"建物型態": "透天厝"}, "building_type"),
    ({"主要用途": "商業用"}, "main_use"),
    ({"交易筆棟數": "土地1建物2車位0"}, "multi_building"),
    ({"交易年月日": "114050"}, "invalid_trade_date"),
    ({"交易年月日": "1090101"}, "out_of_window"),
    ({"建築完成年月": "1150101"}, "built_after_trade"),
    ({"備註": "預售屋、或土地及建物分件登記；"}, "presale_split"),
    ({"備註": "親友、員工、共有人或其他特殊關係間之交易；"}, "related_party"),
    ({"備註": "其他增建；"}, "extension"),
    ({"建物移轉總面積平方公尺": "20.0", "車位移轉總面積平方公尺": "20.0",
      "交易標的": "房地(土地+建物)+車位", "車位總價元": "1000000"}, "invalid_area"),
])
def test_exclusion_reasons(rules, overrides, reason):
    r = clean_row(make_row(**overrides), **KW, rules=rules, as_of=AS_OF)
    assert isinstance(r, Exclusion) and reason in r.reasons

def test_multiple_reasons_all_recorded(rules):
    r = clean_row(make_row(建物型態="透天厝", 備註="急買急賣；"), **KW, rules=rules, as_of=AS_OF)
    assert set(r.reasons) == {"building_type", "urgent_sale"}

@pytest.mark.parametrize("overrides", [
    {"交易標的": "房地(土地+建物)+車位", "車位總價元": "0", "車位移轉總面積平方公尺": "12.0"},
    {"交易標的": "房地(土地+建物)+車位", "車位總價元": "1500000", "車位移轉總面積平方公尺": "0.0"},
])
def test_parking_unsplit_is_flagged_not_excluded(rules, overrides):
    t = clean_row(make_row(**overrides), **KW, rules=rules, as_of=AS_OF)
    assert t.parking_unsplit and t.unit_price_wan_per_ping is None

@pytest.mark.parametrize("built", ["", "05404"])
def test_unparseable_built_date_keeps_row(rules, built):
    t = clean_row(make_row(建築完成年月=built), **KW, rules=rules, as_of=AS_OF)
    assert isinstance(t, CleanTransaction) and t.built_date is None and t.age_years is None

def test_repo_rules_file_loads():
    assert load_rules().version == 1
```

- [ ] **Step 2：跑測試確認失敗** → FAIL
- [ ] **Step 3：實作 `rules.py`**
- [ ] **Step 4：跑測試確認通過** → PASS
- [ ] **Step 5：Commit**

---

## Task 7：熱層 schema 與資料庫存取

**要學會的概念**：migration 與版本表；`INSERT … ON CONFLICT` 與「先刪後寫」各適合什麼；測試用獨立 schema 隔離；為什麼座標和最近站以 `address_key` 存在獨立的表（重建交易時不會遺失）；用 `bta_env` 表正面確認連到的是測試資料庫。

**開工前**（CLAUDE.md）：一步步帶使用者建立 Neon 專案與 `dev`、`test` 分支，把連線網址填進 `.env`（使用者不需要把網址貼給 Claude）；在 `test` 分支執行 `CREATE TABLE bta_env(value text); INSERT INTO bta_env VALUES ('test');`。

**Files:**
- Create: `migrations/001_init.sql`, `src/bta/db.py`, `tests/test_db.py`
- Modify: `tests/conftest.py`（`db_conn`、`make_transaction`、`make_exclusion` fixture）、`.github/workflows/ci.yml`（打開 `db` job）

**Interfaces:**
- Consumes: `CleanTransaction`、`Exclusion`（Task 6）
- Produces:
  - `connect(url: str) -> psycopg.Connection`、`migrate(conn, migrations_dir: Path = MIGRATIONS_DIR) -> list[int]`
  - `replace_season(conn, season: str, txs: Iterable[CleanTransaction], excl: Iterable[Exclusion]) -> None`：同一個 DB transaction 內，刪除該季的 `transactions` 與 `exclusions` 再寫入
  - `delete_older_than(conn, cutoff: date) -> int`、`count_transactions(conn) -> int`、`get_transaction(conn, id: str) -> dict | None`
  - fixture `db_conn`：用 `read_env("TEST_DATABASE_URL")` 連線（沒有就 skip），先確認 `SELECT value FROM public.bta_env` 為 `'test'`，否則 `pytest.fail`；建立 `test_<uuid>` schema、`SET search_path`、`migrate`，測完 `DROP SCHEMA … CASCADE`
  - fixture `make_transaction(**overrides) -> CleanTransaction`、`make_exclusion(**overrides) -> Exclusion`（預設值同 Task 6 的 `make_row`）
- `001_init.sql`：
  - `schema_migrations(version int pk, applied_at timestamptz)`
  - `transactions`：欄位對應 `CleanTransaction`，`id` 為主鍵，`season` 建索引
  - `exclusions(id text pk, season, source_key, source_row, reasons text[], rule_version)`
  - `geocode_cache(address_key text pk, status text check (status in ('ok','not_found')), lat, lon, precision text, display_name text, queried_at timestamptz)`
  - `stations(station_id text pk, station_group text, line_id text, name_zh, name_en, lat, lon)`、`line_stations(line_id text, station_id text references stations, seq int, pk(line_id, seq))`
  - `address_nearest_station(address_key text pk, station_group text, distance_m int)`
  - view `v_transactions`：`transactions` left join `geocode_cache` 與 `address_nearest_station`
  - 第 1 期不用 PostGIS（距離在 Python 算，見「不在本計畫內」）。

- [ ] **Step 1：寫失敗的測試**（全部 `@pytest.mark.db`）

```python
def test_migrate_is_idempotent(db_conn):
    assert migrate(db_conn) == []

def test_replace_season_twice_same_result(db_conn, make_transaction):
    rows = [make_transaction(id="a"), make_transaction(id="b")]
    replace_season(db_conn, "114S2", rows, []); replace_season(db_conn, "114S2", rows, [])
    assert count_transactions(db_conn) == 2

def test_replace_season_drops_rows_no_longer_kept(db_conn, make_transaction, make_exclusion):
    replace_season(db_conn, "114S2", [make_transaction(id="a"), make_transaction(id="b")], [])
    replace_season(db_conn, "114S2", [make_transaction(id="a")], [make_exclusion(id="b")])
    assert count_transactions(db_conn) == 1 and get_transaction(db_conn, "b") is None

def test_replace_season_leaves_other_seasons(db_conn, make_transaction):
    replace_season(db_conn, "114S1", [make_transaction(id="x", season="114S1")], [])
    replace_season(db_conn, "114S2", [], [])
    assert get_transaction(db_conn, "x") is not None

def test_delete_older_than(db_conn, make_transaction):
    replace_season(db_conn, "114S2", [make_transaction(id="old", trade_date=date(2019, 1, 1)),
                                      make_transaction(id="new", trade_date=date(2025, 1, 1))], [])
    assert delete_older_than(db_conn, date(2020, 1, 1)) == 1
```

- [ ] **Step 2：跑測試確認失敗**：`uv run pytest -m db tests/test_db.py -v` → FAIL
- [ ] **Step 3：寫 `001_init.sql`、`db.py`、fixture**
- [ ] **Step 4：跑測試確認通過**：`uv run pytest -m db -v` → PASS；`uv run pytest` 仍全綠
- [ ] **Step 5：打開 CI `db` job**：帶使用者在 GitHub 設 secret `TEST_DATABASE_URL`（使用者自己貼，不經過 Claude），移除 `if: false`；push 後兩個 job 都綠燈
- [ ] **Step 6：Commit**

---

## Task 8：冷層匯入（下載 → Parquet → GCS）

**要學會的概念**：原始資料只轉格式、不清理；用原始檔的 hash 判斷「是否已匯入」，而不是比對轉出來的位元組（pyarrow 升級會改變位元組）；冪等；匯入前先驗證欄名，舊季別格式可能不同。

**Files:**
- Create: `src/bta/raw_ingest.py`, `src/bta/cli.py`, `tests/fixtures/lvr_sample.csv`, `tests/test_raw_ingest.py`
- Modify: `pyproject.toml`（`[project.scripts] bta = "bta.cli:main"`）

**Interfaces:**
- Consumes: Task 3（`ColdStore`、`Season`、`raw_key`、`CITY_CODES`）
- Produces:
  - `EXPECTED_COLUMNS: tuple[str, ...]`（114S2 的 33 個中文欄名）
  - `download_season(season: Season, dest_dir: Path, client: httpx.Client) -> Path`（存到 `data/cache/<季別>.zip`，已存在就不重下）
  - `csv_to_parquet(csv_bytes: bytes, source_name: str) -> bytes`：去 BOM、略過第 2 列英文欄名、所有欄位存字串，另加 `source_row`（CSV 實際列號，資料從 3 開始）；metadata 寫入 `source_sha256`；缺少 `EXPECTED_COLUMNS` 中的欄位時拋 `SchemaMismatch`，列出缺哪些欄
  - `ingest_raw(season: Season, zip_path: Path, store: ColdStore) -> list[str]`：取 zip 中 `a_lvr_land_a.csv`、`f_lvr_land_a.csv`（不分大小寫），回傳兩個 key；key 已存在且 `source_sha256` 相同就不寫，不同就拋 `ColdStoreConflict`
  - CLI：`bta ingest raw --season 114S2`、`bta db migrate`

`tests/fixtures/lvr_sample.csv`：真實的兩列欄名，加上從 114S2 台北檔挑出的 10 列資料：正常 1、土地 1、車位 1、親友 1、其他增建 1、車位未拆價 1、建築完成年月空白 1、多棟建物 1、預售分件 1、商業用 1。每列的預期結果寫在 `tests/fixtures/lvr_sample_expected.yaml`。「正常」那筆**不能**用興隆路那筆（它原本是親友交易）。

- [ ] **Step 1：寫失敗的測試**

```python
def test_csv_to_parquet_keeps_provenance():
    table = pq.read_table(io.BytesIO(csv_to_parquet(SAMPLE_BYTES, "a_lvr_land_a.csv")))
    assert table.column("source_row").to_pylist()[0] == 3
    assert "The villages and towns urban district" not in table.column("鄉鎮市區").to_pylist()
    assert table.schema.metadata[b"source_sha256"] == hashlib.sha256(SAMPLE_BYTES).hexdigest().encode()

def test_missing_column_raises_schema_mismatch():
    with pytest.raises(SchemaMismatch, match="電梯"): csv_to_parquet(drop_column(SAMPLE_BYTES, "電梯"), "x.csv")

def test_ingest_raw_second_run_writes_nothing(tmp_path, sample_zip):
    store = RecordingStore(LocalColdStore(tmp_path))
    keys = ingest_raw(SEASON, sample_zip, store); store.puts.clear()
    assert ingest_raw(SEASON, sample_zip, store) == keys and store.puts == []

def test_changed_source_raises_conflict(tmp_path, sample_zip, other_zip):
    store = LocalColdStore(tmp_path); ingest_raw(SEASON, sample_zip, store)
    with pytest.raises(ColdStoreConflict): ingest_raw(SEASON, other_zip, store)
```

（`RecordingStore` 包住另一個 store、記錄每次 `put` 的 key；`sample_zip`／`other_zip` 是把 fixture CSV 包成 zip 的 fixture，`other_zip` 改了一個字。）

- [ ] **Step 2：跑測試確認失敗** → FAIL
- [ ] **Step 3：實作 `raw_ingest.py`、`cli.py`**
- [ ] **Step 4：跑測試確認通過** → PASS
- [ ] **Step 5：驗證舊季別格式**：下載 `110S1`，對兩個檔案跑 `csv_to_parquet`；若拋 `SchemaMismatch`，把差異記進 issue，並決定欄名對照方式後再繼續
- [ ] **Step 6：Commit**

---

## Task 9：清理進熱層（含規則改版重建）

**要學會的概念**：整季「先刪後寫」讓結果可重現；`as_of` 由參數傳入，讓時間窗可以測試；排除原因的分布要回報（一筆可有多個原因，`by_reason` 加總不等於 `excluded`）。

**Files:**
- Create: `src/bta/pipeline.py`, `tests/test_pipeline.py`
- Modify: `src/bta/cli.py`（`bta ingest build --season 114S2`、`bta ingest all --seasons 20`）

**Interfaces:**
- Consumes: Task 6、Task 7、Task 8
- Produces:
  - `@dataclass class BuildReport: season: str; kept: int; excluded: int; by_reason: dict[str, int]; unknown_building_types: dict[str, int]; unknown_main_uses: dict[str, int]; no_road_key: int`
  - `build_hot(season: Season, store: ColdStore, conn, rules: CleaningRules, as_of: date) -> BuildReport`：讀該季兩個 Parquet、逐列 `clean_row`、`replace_season`；結束時 `delete_older_than(conn, as_of − window_years)`
  - `bta ingest all --seasons 20`：`Season.latest_n` 由舊到新，逐季 raw＋build，印出每季報告

- [ ] **Step 1：寫失敗的測試**（`@pytest.mark.db`）

```python
def test_build_hot_report_matches_expected(db_conn, tmp_path, sample_zip):
    store = LocalColdStore(tmp_path); ingest_raw(SEASON, sample_zip, store)
    r = build_hot(SEASON, store, db_conn, load_rules(), as_of=AS_OF)
    assert (r.kept, r.excluded) == (EXPECTED["kept"], EXPECTED["excluded"])
    assert r.by_reason["related_party"] == 1 and r.by_reason["presale_split"] == 1

def test_rebuild_with_stricter_rules_removes_rows(db_conn, tmp_path, sample_zip):
    store = LocalColdStore(tmp_path); ingest_raw(SEASON, sample_zip, store)
    r1 = build_hot(SEASON, store, db_conn, load_rules(), as_of=AS_OF)
    stricter = replace(load_rules(), version=2, allowed_main_uses=frozenset())
    build_hot(SEASON, store, db_conn, stricter, as_of=AS_OF)
    assert count_transactions(db_conn) == 0 < r1.kept
```

- [ ] **Step 2：跑測試確認失敗** → FAIL
- [ ] **Step 3：實作 `pipeline.py` 與 CLI**
- [ ] **Step 4：跑測試確認通過**（一般＋`-m db`）→ PASS
- [ ] **Step 5：實際跑一季**：連 Neon `dev`，`uv run bta db migrate`、`uv run bta ingest raw --season 114S2`、`uv run bta ingest build --season 114S2`。把台北、新北的 `BuildReport` 貼進 issue，交給使用者決定文末的待決事項。
- [ ] **Step 6：Commit**

---

## Task 10：Nominatim 地理編碼與永久快取

**要學會的概念**：遵守外部服務的使用規範（頻率、User-Agent、出處標示）；「查不到」可以快取，網路錯誤不能；遇到 429 要停下，不要硬打；用 `httpx.MockTransport` 和假時鐘測試。

**Files:**
- Create: `src/bta/geo/geocoder.py`, `tests/geo/test_geocoder.py`
- Modify: `src/bta/db.py`（`get_cached_geocode`、`save_geocode`）

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) class GeocodeResult: address_key: str; status: Literal["ok", "not_found"]; lat: float | None; lon: float | None; precision: Literal["road", "district"] | None; display_name: str | None`
  - `class NominatimGeocoder(client: httpx.Client, *, min_interval_s: float = 1.0, sleep=time.sleep, clock=time.monotonic)`；`geocode(address_key: str) -> GeocodeResult`
  - `class GeocodeUnavailable(Exception)`（網路錯誤、5xx）、`class GeocodeRateLimited(GeocodeUnavailable)`（429）；兩者都不快取
  - `geocode_cached(conn, geocoder, address_key: str) -> GeocodeResult`：先查 `geocode_cache`，沒有才呼叫並存
  - 請求：`GET https://nominatim.openstreetmap.org/search?q=<key>&format=jsonv2&countrycodes=tw&limit=1`
  - precision 對照（依回應的 `addresstype`）：`road`、`street`、`residential` 等路名類 → `road`；`suburb`、`city_district`、`quarter`、`neighbourhood`、`town`、`village` → `district`；`city`、`county`、`state` 或其他未知值 → 太粗，視為 `not_found`

- [ ] **Step 1：寫失敗的測試**（`mock_nominatim(responses)` fixture：用 `httpx.MockTransport` 依序回傳指定的 JSON 或狀態碼，並記錄 `requests`；`FakeClock`：`now()` 回傳可手動前進的時間）

```python
def test_sends_user_agent_and_parses(mock_nominatim):
    client = mock_nominatim([[{"lat": "25.03", "lon": "121.54", "addresstype": "road", "display_name": "仁愛路三段"}]])
    r = NominatimGeocoder(client).geocode("臺北市大安區仁愛路三段")
    assert (r.status, r.precision, r.lat) == ("ok", "road", 25.03)
    assert client.requests[0].headers["User-Agent"].startswith("BehindTheAnswer/0.1")

@pytest.mark.parametrize("addresstype, status", [("suburb", "ok"), ("city", "not_found"), ("weird", "not_found")])
def test_precision_mapping(mock_nominatim, addresstype, status):
    client = mock_nominatim([[{"lat": "25", "lon": "121", "addresstype": addresstype, "display_name": "x"}]])
    assert NominatimGeocoder(client).geocode("k").status == status

def test_waits_only_when_called_too_soon(mock_nominatim):
    clock = FakeClock(); sleeps = []
    g = NominatimGeocoder(mock_nominatim([[], [], []]), sleep=sleeps.append, clock=clock.now)
    g.geocode("a"); clock.advance(0.3); g.geocode("b"); clock.advance(2.0); g.geocode("c")
    assert sleeps == [pytest.approx(0.7)]

def test_429_raises_rate_limited(mock_nominatim):
    with pytest.raises(GeocodeRateLimited): NominatimGeocoder(mock_nominatim([429])).geocode("a")

@pytest.mark.db
def test_cached_result_is_not_requested_again(db_conn, mock_nominatim):
    client = mock_nominatim([[]]); g = NominatimGeocoder(client)
    geocode_cached(db_conn, g, "k"); geocode_cached(db_conn, g, "k")
    assert len(client.requests) == 1

@pytest.mark.db
def test_unavailable_is_not_cached(db_conn, mock_nominatim):
    with pytest.raises(GeocodeUnavailable): geocode_cached(db_conn, NominatimGeocoder(mock_nominatim([503])), "k")
    assert get_cached_geocode(db_conn, "k") is None
```

- [ ] **Step 2：跑測試確認失敗** → FAIL
- [ ] **Step 3：實作 `geocoder.py` 與 db 函式**
- [ ] **Step 4：跑測試確認通過**（一般＋`-m db`）→ PASS
- [ ] **Step 5：Commit**

---

## Task 11：地理編碼試驗、人工核對、批次

**要學會的概念**：先小規模試驗再全量；用資料決定設計（路段成功率 ≥ 70% → 半徑距離，否則同路段＋同行政區）；分母要說清楚（不重複 key vs. 交易筆數加權）；人工核對的抽樣方式。

**Files:**
- Create: `src/bta/geo/pilot.py`, `tests/geo/test_pilot.py`, `docs/geocoding_pilot.md`
- Modify: `src/bta/cli.py`（`bta geocode pilot --n 1000 --seed 42`、`bta geocode batch`）

**Interfaces:**
- Consumes: Task 5、Task 10
- Produces:
  - `sample_keys(conn, n: int, seed: int) -> list[tuple[str, int]]`（不重複 `address_key`，以及各自對應的交易筆數）
  - `@dataclass class PilotReport: total_keys: int; ok_road: int; ok_district: int; not_found: int; road_rate: float; road_rate_weighted: float; decision: Literal["radius", "same_road"]`
  - `summarize(results: list[tuple[GeocodeResult, int]], threshold: float = 0.70) -> PilotReport`（`decision` 依 `road_rate_weighted`）
  - `bta geocode batch`：對所有尚未快取的 key 編碼；遇到 `GeocodeRateLimited` 立即停止並印出進度；可中斷後重跑（靠快取）

- [ ] **Step 1：寫失敗的測試**（`ok_road(key)`、`ok_district(key)`、`not_found(key)` 是 `tests/geo/conftest.py` 裡回傳 `GeocodeResult` 的小工具）

```python
def test_decision_uses_weighted_rate():
    rs = [(ok_road("a"), 7), (not_found("b"), 3)]
    rep = summarize(rs)
    assert rep.road_rate == pytest.approx(0.5) and rep.road_rate_weighted == pytest.approx(0.7)
    assert rep.decision == "radius"

def test_below_threshold_uses_same_road():
    assert summarize([(ok_road("a"), 6), (ok_district("b"), 4)]).decision == "same_road"
```

- [ ] **Step 2：跑測試確認失敗** → FAIL
- [ ] **Step 3：實作 `pilot.py` 與 CLI**
- [ ] **Step 4：跑測試確認通過** → PASS；Commit
- [ ] **Step 5：匯入近 5 年**：`uv run bta ingest all --seasons 20`（連 `dev`）
- [ ] **Step 6：試驗**：`uv run bta geocode pilot --n 1000 --seed 42`（約 17 分鐘）
- [ ] **Step 7：人工核對**（**使用者做**）：從 1,000 個 key 抽 100 個，在地圖上確認座標是否落在該路段，記錄正確率
- [ ] **Step 8：寫 `docs/geocoding_pilot.md`**：兩種成功率、精度分布、人工核對正確率、`decision`、`no_road_key` 筆數，以及對第 2 期 `find_comparables` 的影響。Commit
- [ ] **Step 9：跑 `uv run bta geocode batch`**（一兩萬個 key，約 3–6 小時，可分次跑；不阻擋 Task 12）

---

## Task 12：捷運站點與各線站序（TDX）

**要學會的概念**：OAuth client credentials；TDX 的站代碼依路線而不同（台北車站在板南線是 BL12、在淡水信義線是 R10），所以要另外建「站群」才能表達轉乘；外部 API 回應存成 fixture 讓測試不連網。

**開工前**：帶使用者註冊 TDX 免費帳號，把 `TDX_CLIENT_ID`、`TDX_CLIENT_SECRET` 填進 `.env`。

**Files:**
- Create: `src/bta/stations.py`, `tests/test_stations.py`, `tests/fixtures/tdx_station.json`, `tests/fixtures/tdx_station_of_line.json`
- Modify: `src/bta/db.py`（`replace_stations`、`list_stations`）、`src/bta/cli.py`（`bta stations load`）

**Interfaces:**
- Produces:
  - `OPERATORS = ("TRTC", "NTMC", "TYMC")`（台北捷運、新北捷運〔環狀線〕、桃園機場捷運；Step 1 以 TDX 實際回應確認）
  - `@dataclass(frozen=True) class Station: station_id: str; station_group: str; line_id: str; name_zh: str; name_en: str; lat: float; lon: float`（`station_group` 預設用正規化後的中文站名；若 TDX 有轉乘端點則以它為準）
  - `@dataclass(frozen=True) class LineStop: line_id: str; station_id: str; seq: int`
  - `parse_stations(payload: list[dict], line_of: Mapping[str, str]) -> list[Station]`、`parse_line_stops(payload: list[dict]) -> list[LineStop]`
  - `class TdxClient(client: httpx.Client, client_id: str, client_secret: str)`：`fetch_stations(operator) -> list[dict]`、`fetch_station_of_line(operator) -> list[dict]`
  - 端點（Step 1 以 TDX 文件確認）：token `https://tdx.transportdata.tw/auth/realms/TDXConnect/protocol/openid-connect/token`；`/api/basic/v2/Rail/Metro/Station/{operator}`、`/api/basic/v2/Rail/Metro/StationOfLine/{operator}`

- [ ] **Step 1：確認 API 並取得 fixture**：`@pytest.mark.live` 測試打一次真實 API（認證用 `read_env`），確認三個 operator 代碼、站代碼格式、有沒有轉乘端點；把回應裁成 3 條線（含 `BL`、`R`、`Y`）、每條含一個轉乘站，存成兩個 JSON 檔
- [ ] **Step 2：寫失敗的測試**

```python
def test_parse_stations(station_payload, line_of):
    s = parse_stations(station_payload, line_of)[0]
    assert s.station_id and -90 < s.lat < 90 and 120 < s.lon < 123

def test_transfer_station_shares_group_across_lines(station_payload, line_of):
    groups = defaultdict(set)
    for s in parse_stations(station_payload, line_of): groups[s.station_group].add(s.line_id)
    assert any(len(lines) >= 2 for lines in groups.values())

def test_seq_is_strictly_increasing_per_line(line_payload):
    for _, group in groupby(parse_line_stops(line_payload), key=attrgetter("line_id")):
        seqs = [s.seq for s in group]; assert seqs == sorted(set(seqs))
```

- [ ] **Step 3：跑測試確認失敗** → FAIL
- [ ] **Step 4：實作 `stations.py`、db 函式、CLI**
- [ ] **Step 5：跑測試確認通過** → PASS；實際跑 `uv run bta stations load`，確認有 `Y` 線（環狀線）與機場捷運，總站數合理
- [ ] **Step 6：Commit**

---

## Task 13：最近捷運站

**要學會的概念**：haversine 距離；站點只有一百多個，在 Python 算比引入 PostGIS 簡單；最近站以 `address_key` 為單位計算與儲存，重建交易時不用重算；為什麼只到行政區精度的地址不算距離（設計文件 §5.4）。

**Files:**
- Create: `src/bta/geo/nearest.py`, `tests/geo/test_nearest.py`
- Modify: `src/bta/db.py`（`replace_nearest_stations`）、`src/bta/cli.py`（`bta stations nearest`）

**Interfaces:**
- Consumes: `Station`（Task 12）、`geocode_cache`（Task 10）
- Produces:
  - `haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float`
  - `nearest_station(lat: float, lon: float, stations: Sequence[Station]) -> tuple[str, int]`（`station_group`、公尺，四捨五入成整數）
  - `run_nearest(conn) -> int`：對 `geocode_cache` 裡 `precision = 'road'` 的 key 計算，寫入 `address_nearest_station`，回傳筆數；`bta stations nearest` 呼叫它

- [ ] **Step 1：寫失敗的測試**

```python
def test_haversine_known_distance():   # 兩點座標的大圓距離，手算約 4,839 公尺
    assert haversine_m(25.0462, 121.5174, 25.0411, 121.5651) == pytest.approx(4839, rel=0.01)

def test_nearest_station_picks_closest():
    st = [Station("A1", "甲", "A", "甲", "A", 25.0, 121.5), Station("B1", "乙", "B", "乙", "B", 25.1, 121.6)]
    assert nearest_station(25.01, 121.51, st)[0] == "甲"

@pytest.mark.db
def test_only_road_precision_keys_get_nearest_station(db_conn, seed_geocodes_and_stations):
    run_nearest(db_conn)
    rows = dict(db_conn.execute("SELECT address_key, station_group FROM address_nearest_station").fetchall())
    assert "road_key" in rows and "district_key" not in rows
```

（`seed_geocodes_and_stations`：在 `geocode_cache` 寫入一個 `road`、一個 `district` 精度的 key，並寫入兩個站。）

- [ ] **Step 2：跑測試確認失敗** → FAIL
- [ ] **Step 3：實作 `nearest.py`、db 函式、CLI**
- [ ] **Step 4：跑測試確認通過** → PASS；實際跑 `uv run bta stations nearest`
- [ ] **Step 5：README 加資料管線流程圖**：用 Mermaid `flowchart`（GitHub 會直接畫成圖），依實際完成的程式畫出：實價登錄下載 → 冷層 GCS（Parquet，只增不改）→ 清理（規則版本、排除原因）→ 熱層 Neon → 地址 key → Nominatim 地理編碼（快取）→ 最近捷運站（TDX 站點與站序）。每個方塊標出對應的模組（例：`bta.raw_ingest`）。在 GitHub 上打開 README 確認圖有正確顯示。
- [ ] **Step 6：Commit**；更新 CLAUDE.md「目前進度」與 README；開 PR（做了什麼、為什麼、`docs/geocoding_pilot.md` 的結論；PR 描述逐一寫 `Closes #1`～`Closes #13`），由使用者按合併

---

## 不在本計畫內（設計文件有提，但不屬第 1 期或刻意偏離）

- **GitHub Actions 每季自動匯入**（需要 Workload Identity Federation）：留到第 4 期部署時一起做；本期用 `bta ingest` 手動跑。
- **站數與轉乘次數演算法**：第 2 期（設計文件 §7）。
- **車位單獨價格（`_park.csv`）**：第 2 期估算車位價格時再決定；本期已存 `parking_count`、`parking_type`、`parking_area_sqm`、`parking_price_wan`。
- **DuckDB（偏離 §5.1、§6）**：DuckDB 直接讀 `gs://` 需要 HMAC 金鑰（開工時再查文件確認），和「不存金鑰檔」衝突；本期由 `ColdStore` 下載 bytes、pyarrow 讀取。DuckDB 留給手動探索資料。
- **PostGIS（偏離 §6「優先 PostGIS」）**：本期只需要「每個地址的最近站」，站點約一百多個，Python 算即可；第 2 期做半徑查詢時再評估。

- **「階段檢查」skill（第 1 期結束後的獨立任務）**：`/code-review`、`/security-review` 只檢查「做對了沒」，不會發現「該做但沒做」（例如 README 流程圖）。做法：讀外部清單補盲點（Google《The ML Test Score》、OWASP Top 10 for LLM Applications、Google SRE Production Readiness Review、Anthropic 官方 `deploy-checklist` skill），合併本專案實際漏掉過的事（README 流程圖、測試寫入正式 DB、ADC quota project）與 JD 要求，每項標出處，寫成 `.claude/skills/phase-check/`，先對第 1 期跑一次。開發中想到「之後也該檢查」的項目，先記在這一條底下。

## 待使用者決定

數字為 114S2 台北／新北「房地交易＋允許建物型態」（台北 4,594、新北 10,311 筆）。Task 9 Step 5 跑完會有正式的 `BuildReport`，屆時再定案；改規則只要改 YAML 並把 `version` 加 1。

1. **增建**：設計文件寫排除「含增建」。`增建` 1,303／1,790（約 28%／17%）、`頂樓加蓋` 195／351、`陽台外推` 1,029／1,524（另計）。初版排除 `增建`、`頂樓加蓋`，不排除 `陽台外推`。
2. **主要用途**：初版只允許 `住家用`、`集合住宅`。`住商用` 24／43、空白 79／7、`其他` 77／21、`見使用執照` 等要不要納入？
3. **特殊交易**：初版排除 `持分`（15／11）、`瑕疵`、`民情風俗`、`政府機關標讓售`、`都更`、`重劃`（合計 15／17），`配偶` 併入親友交易。`含租約`（13／31）初版不排除。
4. **預售屋分件登記**：初版依設計文件 §2 排除（968／3,660，新北約 35%）。這會讓新北樣本明顯變少，確認接受。

## 審查紀錄

**2026-12-16：獨立 subagent 審查**（唯讀；以 114S2 真實資料驗算）。結論：還不能動工，需先修正。手算數字（80.67、85.01、17.1063、14.8、4,839 m）、33 個欄名、交易日 7 碼、`編號` 不重複都驗證正確。28 項意見處理如下：

| # | 類型 | 內容 | 處理 |
|---|---|---|---|
| 1 | ERROR | 預售分件登記數量遠大於估計（新北約 34%），會產生負屋齡，且違反 §2 非目標 | 採納：`presale_split`、`built_after_trade`；`age_years` 遇負值回 `None`；列入待決 4 |
| 2 | ERROR | 允許的建物型態裡混有商業、辦公、工業用途 | 採納：`allowed_main_uses`、`main_use`；未知型態與用途列入報告；列入待決 2 |
| 3 | ERROR | `source_file` 跨季相同，exclusions 主鍵會撞、追不回冷層 | 採納：改存 `source_key`（冷層完整 key）＋`season`；exclusions 主鍵改 `id` |
| 4 | ERROR | 只有 upsert，規則改版後舊資料不會消失 | 採納：`replace_season` 整季先刪後寫；座標與最近站改以 `address_key` 存獨立表，重建不遺失 |
| 5 | ERROR | 網路守門擋不住 psycopg（libpq）、DNS，也擋不住 `.env` | 採納：封鎖 `getaddrinfo`、`psycopg.connect`、`get_settings`，清掉機密環境變數；守門測試改成離線也穩定 |
| 6 | ERROR | 先刪舊分支、後參考舊檔；計畫與 CLAUDE.md 未 commit | 採納：先打 tag `archive/geo-phase1` 再刪；Task 0 Step 1 先 commit 文件 |
| 7 | ERROR | 建築完成年月有非 7 碼值，處理方式未定義 | 採納：拆成 `parse_roc_date`（交易日，嚴格）與 `parse_built_date`（建築日，失敗回 `None`）；加真實值測試 |
| 8 | ERROR | TDX 站代碼依路線而不同，轉乘站測試會失敗 | 採納：新增 `station_group`；Step 1 先以真實回應確認 |
| 9 | ERROR | 比對 Parquet 位元組，pyarrow 升級會誤報衝突 | 採納：比對 metadata 裡的原始 CSV sha256 |
| 10 | GAP | 「近 5 年」沒有落實 | 採納：`window_years`、`out_of_window`、`as_of` 參數；`build_hot` 結束時刪舊 |
| 11 | GAP | 車位面積為 0 會低估單價 | 採納：面積或價格為 0 都標 `parking_unsplit` |
| 12 | GAP | 備註關鍵字不完整 | 採納：加 `配偶`、`持分`、特殊交易；列入待決 3 |
| 13 | GAP | 前後介面對不上、fixture 只有名字 | 採納：`CITY_NAMES`、`address_key` 移入 `clean_row`（地址任務提前到 Task 5）、兩種面積都存、補齊 fixture 定義 |
| 14 | GAP | `ingest_raw` 的冪等測試可能無條件通過 | 採納：`RecordingStore` 斷言第二次 `put` 0 次 |
| 15 | GAP | 舊季別格式沒驗證 | 採納：`EXPECTED_COLUMNS`、`SchemaMismatch`；Task 8 Step 5 驗證 110S1 |
| 16 | GAP | `db_url` 只比對主機名稱太弱 | 採納：`bta_env` 表正面確認；機密 `repr=False`；live 測試改用 `read_env` |
| 17 | GAP | hook 換行、權限、`uv run` 連網、CI 鎖版本、ruleset | 採納：`.gitattributes`、chmod、`--frozen`／`--locked`、`.python-version`、ruleset；CLAUDE.md 合併條件加 format 檢查 |
| 18 | GAP | 延遲讀取的測試太弱 | 採納：subprocess 載入所有 `bta.*` 模組後檢查 |
| 19 | GAP | 環狀線不在 TRTC 底下 | 採納：`OPERATORS` 加 `NTMC`、`TYMC`；確認有 `Y` 線 |
| 20 | SUGGESTION | 段號全形、無路名地址的真實例子 | 採納：`2段` → `二段`；測試改用無路名地址；報告列 `no_road_key` |
| 21 | SUGGESTION | Nominatim 精度對照、429、出處、時鐘測試、不快取錯誤 | 採納 |
| 22 | SUGGESTION | 成功率分母 | 採納：兩種成功率，決策用交易加權 |
| 23 | SUGGESTION | Task 1、Task 6 太大 | 採納：拆成 Task 1／2、Task 8／9 |
| 24 | SUGGESTION | `NetworkBlocked` 不要放 conftest | 採納：`tests/_guards.py` |
| 25 | SUGGESTION | 為第 2 期多存車位與樓層欄位；套房註解錯誤 | 採納 |
| 26 | SUGGESTION | 興隆路那筆原本是親友交易；`by_reason` 加總 | 採納：fixture 註明；樣本另挑正常列；概念中說明 |
| 27 | SUGGESTION | PostGIS 偏離未列出 | 採納 |
| 28 | SUGGESTION | 殘留 `__pycache__` | 採納：Task 0 Step 3 |
