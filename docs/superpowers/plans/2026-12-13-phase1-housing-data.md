# 第 1 期：資料基礎 Implementation Plan

> **For agentic workers:** 本專案以學習為目的。一次只做一小步（一個概念），照 TDD（先寫測試→跑一次看失敗→實作→跑到通過），每一小步做完就停下來問作者概念題（見 CLAUDE.md「協作方式」）。每個 Task 開頭的「學習重點」是要確認作者懂的概念。Steps 用 checkbox（`- [ ]`）追蹤。

**Goal:** 把台北市＋新北市近 5 年的成屋買賣實價登錄，變成一個乾淨、可追溯、可重建的資料庫：原始資料在 GCS 冷層，清理後的交易（含座標與最近捷運站）在 Neon 熱層；清理規則有測試，地理編碼有成功率報告。

**Architecture:** Python 套件 `bta`。
- `cold.py`：冷層儲存介面（GCS／本機兩種實作），所有冷層讀寫只經過這裡。
- `ingest.py`：下載內政部季資料 → 轉 Parquet → 寫入冷層（不清理）。
- `cleaning.py`：純函式的清理規則（不碰 I/O），規則參數在 `config/cleaning_rules.yaml`。
- `db.py`：唯一碰 Neon 的地方（純 SQL，不用 ORM）。
- `load.py`：冷層 → 清理 → 熱層；可整批重建。
- `geocode.py`：地址正規化、Nominatim 呼叫、快取、試驗報告。
- `stations.py`：捷運站點、各線站序、最近站計算。
- `cli.py`：`bta` 指令。

**Tech Stack:** Python 3.12、uv、pytest、ruff、psycopg 3、pydantic v2、python-dotenv、PyYAML、httpx、tenacity、pyarrow、duckdb、google-cloud-storage。

**Spec:** `docs/superpowers/specs/2026-12-13-behindtheanswer-housing-design.md`（最高依據）

**分支：** 從 `main` 開 `phase1-housing-data`。

## Global Constraints

- Python 3.12；程式碼在 `src/bta/`，測試在 `tests/`。
- **單元測試不碰網路**：不打內政部、Nominatim、TDX、GCS；用 `tests/fixtures/` 的小檔案與 `httpx.MockTransport`。真實呼叫只放在 `pytest -m live`。
- **單元測試不碰 GCS**：冷層測試用 `LocalColdStore(tmp_path)`。
- DB 測試只連 `TEST_DATABASE_URL`（Neon `test` 分支）；未設定就 skip；若等於 `DATABASE_URL` 拒絕執行。
- 機密只從環境變數讀；`.env` 不進 git，提供 `.env.example`。
- 冷層只增不改：同一路徑已存在就不覆寫（除非明確 `--force`）。
- 熱層的每筆交易都帶 `source_file`、`source_row`、`rule_version`，可從冷層追回原文。
- 金額內部一律存「元」（整數），面積存「平方公尺」與「坪」；換算只在一個地方（`cleaning.py`）。
- Nominatim：每秒最多 1 次、User-Agent 從環境變數 `NOMINATIM_USER_AGENT` 讀（作者自己填，程式不寫死任何個人資訊）、結果永久快取。
- 實際資料（內政部、Nominatim、TDX）的下載與批次在作者的電腦或 GitHub Actions 跑；Claude 的雲端 session 連不到這些服務，也連不到 GCS。
- 開工寫每個外部服務呼叫前，先查該服務最新文件（內政部開放資料欄位 schema、Nominatim usage policy、TDX API、google-cloud-storage）。

## 熱層與冷層的分工（這期的核心設計）

| | 冷層（GCS） | 熱層（Neon） |
|---|---|---|
| 內容 | 內政部原始 CSV 轉成的 Parquet，所有欄位保留為字串 | 清理後的交易、地理編碼快取、站點與站序 |
| 路徑／表 | `raw/city={taipei,new_taipei}/season={113S1}/lvr_a.parquet` | `transactions`、`geocode_cache`、`stations`、`lines`、`line_stations`、`cold_files` |
| 寫入 | 只增不改 | 可重建（從冷層重跑清理） |
| 範圍 | 所有下載過的季 | 近 5 年 |

**兩種「不要」的差別（Task 5 的重點）**
- **範圍外（drop）**：純土地、純車位、透天厝、店面、辦公等 → 不進熱層，只在匯入報告計數（冷層仍有原文）。
- **品質排除（exclude）**：親友交易、車位未拆價、含增建等 → **進熱層**，`excluded = true` 並記 `exclude_reasons`，因為「背後的計算」要能顯示「排除了哪些、為什麼」。

## Review Focus

1. 同一季匯入兩次 → 冷層不重寫、熱層不重複（以交易編號 upsert）。（Task 4、6）
2. 有車位的交易 → 單價用「總價－車位價」÷「建物面積－車位面積」；車位價為 0 但有車位 → `excluded`，原因 `parking_unpriced`。（Task 5）
3. 備註含特殊交易關鍵字 → `excluded`，原因可讀；純土地／透天厝 → 不進熱層，但匯入報告有計數。（Task 5、6）
4. 清理規則改版 → `bta rebuild` 從冷層重建後，每筆 `rule_version` 都是新版。（Task 6）
5. Nominatim 失敗、逾時、只回到行政區 → 快取記錄精度與狀態，不重打、不中斷整批；批次中斷後重跑只補沒做過的。（Task 7、8）
6. 地理編碼試驗報告給出路段等級成功率，並依 70% 門檻寫出建議（距離法或路段法）。（Task 7）
7. DB 測試在 `TEST_DATABASE_URL == DATABASE_URL` 時拒絕執行。（Task 3）

---

### Task 1: 乾淨的專案骨架

**學習重點：** uv 與 lock 檔的用途、`src/` layout 為什麼比平鋪好、設定從環境變數讀（12-factor）、pytest marker 隔離會花錢／連網的測試。

**Files:**
- Create: `pyproject.toml`、`.gitignore`、`.python-version`、`.env.example`、`README.md`
- Create: `src/bta/__init__.py`、`src/bta/settings.py`、`src/bta/cli.py`
- Test: `tests/test_settings.py`

**Interfaces:**
- Produces:
  - `class Settings(BaseModel): database_url: str | None; test_database_url: str | None; gcs_bucket: str | None; cold_local_dir: Path | None; nominatim_user_agent: str | None; tdx_client_id: str | None; tdx_client_secret: str | None`
  - `def load_settings(env: Mapping[str, str] | None = None) -> Settings`（預設讀 `os.environ`，先 `load_dotenv()`）
  - `bta --help` 可執行（子指令之後各 Task 加）

說明：骨架參考舊分支 `phase1-data-pipeline` 的 `pyproject.toml`（pytest marker `live`、預設 `-m "not live"`、ruff 設定），但不帶 GEO 依賴（`openai`、`google-genai`、`trafilatura`）與題庫。CLI 用標準庫 `argparse`，不多加依賴。

- [ ] **Step 1:** `uv init --package`，加入 Tech Stack 的依賴與 dev 依賴（pytest、ruff）；`[project.scripts] bta = "bta.cli:main"`。`.env.example` 列出 `DATABASE_URL`、`TEST_DATABASE_URL`、`GCS_BUCKET`、`COLD_LOCAL_DIR`、`NOMINATIM_USER_AGENT`、`TDX_CLIENT_ID`、`TDX_CLIENT_SECRET`（值留空或示意）。`.gitignore` 加 `.env`、`data/`、`.venv/`。
- [ ] **Step 2: 寫失敗的測試**

```python
def test_load_settings_reads_env():
    s = load_settings({"DATABASE_URL": "postgresql://a", "GCS_BUCKET": "b"})
    assert s.database_url == "postgresql://a" and s.gcs_bucket == "b"
    assert s.test_database_url is None

def test_cold_local_dir_is_path():
    s = load_settings({"COLD_LOCAL_DIR": "/tmp/cold"})
    assert s.cold_local_dir == Path("/tmp/cold")
```

- [ ] **Step 3:** `uv run pytest tests/test_settings.py -v`，預期 FAIL。
- [ ] **Step 4:** 實作 `settings.py`、最小的 `cli.py`。
- [ ] **Step 5:** 預期 PASS；`uv run ruff check .` 無錯；`uv run bta --help` 有輸出。
- [ ] **Step 6:** README：一句話說明＋「第 1 期開發中」＋本機設定步驟（`uv sync`、複製 `.env.example`）。
- [ ] **Step 7: Commit** `chore: scaffold housing project`

---

### Task 2: 冷層儲存介面（GCS／本機）

**學習重點：** Protocol（介面）與依賴注入：為什麼測試能換成本機實作；物件儲存 vs 資料庫；「只增不改」怎麼用 GCS 的 generation precondition 做到；雲端認證（ADC）與為什麼不存金鑰檔。

**開工前（帶作者做）：** 建 GCP 專案、綁帳單帳戶、設預算警示（例：US$1）、在 `us-central1` 建 Standard 類別 bucket、本機 `gcloud auth application-default login`、把 bucket 名稱填進 `.env` 的 `GCS_BUCKET`。

**Files:**
- Create: `src/bta/cold.py`
- Test: `tests/test_cold.py`

**Interfaces:**
- Produces:
  - `class ColdStore(Protocol): def exists(self, key: str) -> bool; def put_file(self, key: str, src: Path) -> None; def get_file(self, key: str, dest: Path) -> Path; def list(self, prefix: str) -> list[str]`
  - `class LocalColdStore(root: Path)`、`class GcsColdStore(bucket: str)`
  - `class ColdObjectExists(Exception)`：`put_file` 遇到已存在的 key 拋出（只增不改）；`put_file(..., overwrite=True)` 才允許覆寫
  - `def open_cold_store(settings: Settings) -> ColdStore`：有 `GCS_BUCKET` 用 GCS，否則有 `COLD_LOCAL_DIR` 用本機，都沒有就報錯說明要設哪個

- [ ] **Step 1: 寫失敗的測試**（只測 `LocalColdStore` 與 `open_cold_store` 的選擇邏輯）

```python
def test_put_then_get_roundtrip(tmp_path):
    store = LocalColdStore(tmp_path / "cold")
    src = tmp_path / "a.parquet"; src.write_bytes(b"x")
    store.put_file("raw/city=taipei/season=113S1/lvr_a.parquet", src)
    assert store.exists("raw/city=taipei/season=113S1/lvr_a.parquet")
    out = store.get_file("raw/city=taipei/season=113S1/lvr_a.parquet", tmp_path / "out.parquet")
    assert out.read_bytes() == b"x"

def test_put_existing_key_rejected(tmp_path): ...      # 第二次 put 同 key → ColdObjectExists
def test_list_by_prefix(tmp_path): ...                 # 放 3 個 key，list("raw/city=taipei/") 只回傳 2 個
def test_open_cold_store_prefers_gcs(): ...            # 有 GCS_BUCKET → GcsColdStore（不實際連線）
def test_open_cold_store_requires_config(): ...        # 兩者都沒有 → ValueError，訊息提到 GCS_BUCKET

@pytest.mark.live
def test_gcs_roundtrip(): ...                           # 真的上傳、讀回、刪除一個測試物件
```

- [ ] **Step 2:** 預期 FAIL。
- [ ] **Step 3:** 實作。`GcsColdStore` 的 `put_file` 用 `if_generation_match=0` 實作「已存在就拒絕」。
- [ ] **Step 4:** 預期 PASS；作者在自己電腦跑一次 `uv run pytest -m live tests/test_cold.py`。
- [ ] **Step 5: Commit** `feat: add cold storage interface with gcs and local backends`

---

### Task 3: 熱層 schema 與存取層（Neon）

**學習重點：** schema 設計（主鍵、索引怎麼選）、upsert 與冪等性、為什麼不用 ORM、測試資料庫隔離、資料庫分支（Neon branch）。

**開工前（帶作者做）：** 建 Neon 專案與 `dev`、`test` 兩個分支，連線網址填進 `.env` 的 `DATABASE_URL`、`TEST_DATABASE_URL`（不用貼給 Claude）。

**Files:**
- Create: `src/bta/schema.sql`、`src/bta/models.py`、`src/bta/db.py`
- Test: `tests/conftest.py`、`tests/test_db.py`

**Interfaces:**
- Produces（`models.py`，之後各 Task 共用）：
  - `class Transaction(BaseModel)`：`id`（內政部編號）、`city`、`district`、`address_raw`、`trade_date: date`、`building_type`、`main_use`、`floor`、`total_floors`、`built_date: date | None`、`age_years: float | None`、`total_price: int`、`parking_price: int`、`parking_area_m2: float`、`building_area_m2: float`、`net_area_ping: float | None`、`unit_price_per_ping: float | None`（元／坪，已扣車位）、`rooms`、`halls`、`baths`、`has_parking: bool`、`excluded: bool`、`exclude_reasons: list[str]`、`source_file`、`source_row: int`、`rule_version: str`
- Produces（`db.py`，全部接收 `conn: psycopg.Connection`）：
  - `def apply_schema(conn) -> None`（可重複執行）
  - `def upsert_transactions(conn, rows: list[Transaction]) -> int`（以 `id` upsert，回傳寫入筆數）
  - `def delete_transactions_before(conn, cutoff: date) -> int`
  - `def record_cold_file(conn, key: str, season: str, city: str, rows: int, sha256: str) -> None`、`def cold_file_recorded(conn, key: str) -> bool`

Schema（型別由實作者定）：
- `transactions`：欄位同 `Transaction`，另加 `geocode_key`（FK 到 `geocode_cache`，可為空）、`nearest_station_id`、`nearest_station_m`；索引：`(city, district, trade_date)`、`excluded`。
- `cold_files(key PK, season, city, rows, sha256, ingested_at)`
- `geocode_cache(key PK, query, lat, lon, precision, status, provider, geocoded_at)`；`precision` 為 `house`、`road`、`district`、`none`；`status` 為 `ok`、`not_found`、`error`。
- `stations(id PK, name, lat, lon)`、`lines(id PK, name)`、`line_stations(line_id, station_id, seq, PK(line_id, seq))`

- [ ] **Step 1:** `conftest.py` 的 `conn` fixture：連 `TEST_DATABASE_URL`；未設定 `pytest.skip`；等於 `DATABASE_URL` 時 `pytest.fail` 並說明原因；每個測試前 `apply_schema` 並 truncate 所有表。
- [ ] **Step 2: 寫失敗的測試**

```python
def test_apply_schema_is_idempotent(conn):
    apply_schema(conn); apply_schema(conn)

def test_upsert_transactions_dedupes_by_id(conn):
    t = make_tx(id="RPQOMLKJ", total_price=10_000_000)
    upsert_transactions(conn, [t])
    upsert_transactions(conn, [t.model_copy(update={"total_price": 12_000_000, "rule_version": "v2"})])
    row = conn.execute("select count(*), max(total_price), max(rule_version) from transactions").fetchone()
    assert row == (1, 12_000_000, "v2")

def test_exclude_reasons_roundtrip(conn): ...          # excluded=True、reasons=["related_party"] 寫入再讀回一致
def test_delete_transactions_before(conn): ...         # 兩筆一新一舊，cutoff 之後只剩新的
def test_cold_file_recorded(conn): ...                 # 記錄前 False、記錄後 True
```

（`make_tx` 放在 `conftest.py`，產生欄位齊全的假交易。）
- [ ] **Step 3:** 預期 FAIL。
- [ ] **Step 4:** 實作 `schema.sql`、`models.py`、`db.py`。
- [ ] **Step 5:** 預期 PASS。
- [ ] **Step 6: Commit** `feat: add hot-layer schema and access layer`

---

### Task 4: 下載季資料並寫入冷層

**學習重點：** Parquet 欄式儲存 vs CSV、分區路徑（Hive-style partition）、原始資料為什麼全存字串、資料血緣（source_row）。

**Files:**
- Create: `src/bta/ingest.py`
- Create: `tests/fixtures/moi/a_lvr_land_a.csv`（手做，約 10 列，格式模仿官方：第一列中文欄名、第二列英文欄名）
- Modify: `src/bta/cli.py`（`bta ingest --season 113S1 [--force]`）
- Test: `tests/test_ingest.py`

**Interfaces:**
- Produces:
  - `CITY_CODES = {"taipei": "a", "new_taipei": "f"}`（官方檔名前綴，開工時以官方 schema 確認）
  - `def season_to_range(season: str) -> tuple[date, date]`（`113S1` → 2024-01-01～2024-03-31）
  - `def recent_seasons(today: date, years: int = 5) -> list[str]`
  - `def read_moi_csv(path: Path) -> pa.Table`（跳過英文欄名列，全部欄位為字串，加 `source_row` 欄，從 1 起算）
  - `def cold_key(city: str, season: str) -> str`
  - `def ingest_season(store: ColdStore, season: str, client: httpx.Client, force: bool = False) -> dict[str, int]`（下載 zip → 取出兩城市的成屋買賣檔 `_a.csv`（不取 `_b` 預售屋、`_c` 租賃）→ Parquet → `store.put_file`；已存在就跳過；回傳各城市列數）

- [ ] **Step 0:** 作者在自己電腦下載一季官方 zip，看實際檔名、編碼、欄位，跟 Claude 確認 fixture 的格式（只看欄名與 2～3 列，不用把整檔給 Claude）。
- [ ] **Step 1: 寫失敗的測試**

```python
def test_season_to_range():
    assert season_to_range("113S1") == (date(2024, 1, 1), date(2024, 3, 31))
    assert season_to_range("113S4") == (date(2024, 10, 1), date(2024, 12, 31))

def test_recent_seasons_covers_five_years():
    ss = recent_seasons(date(2026, 12, 12))   # 民國 115 年第 4 季尚未結束 → 最新完整季為 115S3
    assert len(ss) == 20 and ss[0] == "110S4" and ss[-1] == "115S3"

def test_read_moi_csv_skips_english_header_and_numbers_rows():
    t = read_moi_csv(Path("tests/fixtures/moi/a_lvr_land_a.csv"))
    assert "鄉鎮市區" in t.column_names and "source_row" in t.column_names
    assert t.column("source_row").to_pylist()[0] == 1
    assert all(pa.types.is_string(f.type) for f in t.schema if f.name != "source_row")

def test_ingest_season_skips_existing(tmp_path): ...  # MockTransport 回傳 fixture zip；跑兩次，第二次不呼叫 put_file
```

- [ ] **Step 2:** 預期 FAIL。
- [ ] **Step 3:** 實作。
- [ ] **Step 4:** 預期 PASS。
- [ ] **Step 5:** 作者手動跑 `uv run bta ingest --season <最近一季>`，確認 GCS 上出現兩個 Parquet。
- [ ] **Step 6: Commit** `feat: ingest moi seasonal data into cold storage`

---

### Task 5: 清理規則（純函式）

**學習重點：** 純函式為什麼好測、規則放設定檔＋版本號、「範圍外 drop」與「品質 exclude」的差別、領域知識（車位拆價、特殊交易）如何變成程式與測試。

**Files:**
- Create: `src/bta/cleaning.py`、`config/cleaning_rules.yaml`
- Test: `tests/test_cleaning.py`

**Interfaces:**
- Produces:
  - `class Rules(BaseModel)`：`version: str`、`allowed_targets`（交易標的含「房地」者）、`excluded_building_types`（透天厝、店面、辦公、廠辦…）、`exclude_keywords: dict[str, list[str]]`（原因代碼 → 備註關鍵字，例 `related_party: [親友, 員工]`、`debt: [債務抵償]`、`urgent: [急買, 急賣]`、`extension: [增建, 未登記]`）
  - `def load_rules(path: Path = Path("config/cleaning_rules.yaml")) -> Rules`
  - `def roc_to_date(s: str) -> date | None`（`1130315` → 2024-03-15；空值或不合法 → None）
  - `def m2_to_ping(m2: float) -> float`（÷ 3.30579）
  - `class Dropped(BaseModel): source_row: int; reason: str`
  - `def clean_row(row: dict[str, str], *, city: str, source_file: str, rules: Rules) -> Transaction | Dropped`

規則（對應 spec 5.3）：
1. 範圍外 → `Dropped`：交易標的不含房地、建物型態在排除清單。
2. 單價重算：`(總價 − 車位總價) ÷ m2_to_ping(建物面積 − 車位面積)`。
3. 有車位（車位類別非空或車位面積 > 0）但車位總價為 0 → `excluded`，原因 `parking_unpriced`，`unit_price_per_ping` 仍算但不參與統計。
4. 備註命中關鍵字 → `excluded`，原因為對應代碼（可多個）。
5. 屋齡 =（交易日 − 建築完成日）年數；建築完成年月缺 → `None`。
6. 資料本身有問題（總價 ≤ 0、扣完車位面積 ≤ 0）→ `excluded`，原因 `invalid_numbers`。

- [ ] **Step 1: 寫失敗的測試**（每條規則至少一個手算案例）

```python
def test_roc_to_date():
    assert roc_to_date("1130315") == date(2024, 3, 15)
    assert roc_to_date("") is None and roc_to_date("1131345") is None

def test_unit_price_excludes_parking():
    row = base_row(總價元="20000000", 車位總價元="2000000",
                   建物移轉總面積平方公尺="132.2316", 車位移轉總面積平方公尺="33.0579")
    t = clean_row(row, city="taipei", source_file="f", rules=RULES)
    assert t.net_area_ping == pytest.approx(30.0)
    assert t.unit_price_per_ping == pytest.approx(600_000)

def test_parking_without_price_is_excluded(): ...       # 車位類別=坡道平面、車位總價=0 → excluded, ["parking_unpriced"]
def test_related_party_remark_is_excluded(): ...        # 備註「親友間交易」→ ["related_party"]
def test_multiple_reasons_kept(): ...                   # 親友＋車位未拆價 → 兩個原因都在
def test_land_only_is_dropped(): ...                    # 交易標的=土地 → Dropped(reason="target_not_building")
def test_townhouse_is_dropped(): ...                    # 建物型態=透天厝 → Dropped
def test_age_years(): ...                               # 建築完成 0990101、交易 1130101 → 約 14.0
def test_invalid_numbers_excluded(): ...                # 車位面積 ≥ 建物面積 → ["invalid_numbers"]
def test_rules_file_loads_and_has_version(): ...
```

- [ ] **Step 2:** 預期 FAIL。
- [ ] **Step 3:** 實作。
- [ ] **Step 4:** 預期 PASS。
- [ ] **Step 5: Commit** `feat: add cleaning rules for moi transactions`

---

### Task 6: 冷層 → 熱層載入與重建

**學習重點：** ETL／ELT、冪等重跑、從冷層重建（可重現性）、批次寫入與交易（transaction）大小、資料品質報告。

**Files:**
- Create: `src/bta/load.py`
- Modify: `src/bta/cli.py`（`bta load --season 113S1`、`bta rebuild`、`bta prune`）
- Test: `tests/test_load.py`

**Interfaces:**
- Consumes: `ColdStore`（Task 2）、`db.*`（Task 3）、`cold_key`（Task 4）、`clean_row`、`load_rules`（Task 5）
- Produces:
  - `class LoadReport(BaseModel): season: str; city: str; read: int; dropped: dict[str, int]; excluded: dict[str, int]; loaded: int; rule_version: str`
  - `def load_season(conn, store: ColdStore, season: str, rules: Rules) -> list[LoadReport]`（兩個城市各一份）
  - `def rebuild(conn, store: ColdStore, rules: Rules, seasons: list[str]) -> list[LoadReport]`
  - `def prune(conn, today: date, years: int = 5) -> int`

做法：從冷層取 Parquet（`get_file` 到暫存資料夾）→ 逐列 `clean_row` → 分批 `upsert_transactions`（每 1,000 筆一批，各自 commit）。報告印在 CLI，並寫成 JSON 留在 `data/reports/`（不進 git）。

- [ ] **Step 1: 寫失敗的測試**（`LocalColdStore` ＋ Task 4 的 fixture Parquet ＋ test DB）

```python
def test_load_season_counts(conn, cold_with_fixture):
    [r_tp, r_ntp] = load_season(conn, cold_with_fixture, "113S1", RULES)
    assert r_tp.read == r_tp.loaded + sum(r_tp.dropped.values())
    assert conn.execute("select count(*) from transactions").fetchone()[0] == r_tp.loaded + r_ntp.loaded

def test_load_twice_no_duplicates(conn, cold_with_fixture): ...   # 跑兩次，筆數不變
def test_rebuild_updates_rule_version(conn, cold_with_fixture): ...  # v1 載入後用 v2 rebuild → 全部 rule_version == "v2"
def test_prune_keeps_recent(conn): ...
def test_every_row_traceable(conn, cold_with_fixture): ...          # 隨機抽一筆，用 source_file+source_row 從冷層讀回同一個編號
```

- [ ] **Step 2:** 預期 FAIL。
- [ ] **Step 3:** 實作。
- [ ] **Step 4:** 預期 PASS。
- [ ] **Step 5:** 作者手動 `bta ingest` ＋ `bta load` 最近一季到 `dev`，看報告的 dropped／excluded 分布是否合理（例：車位未拆價比例、特殊交易比例），必要時調整 `cleaning_rules.yaml`。
- [ ] **Step 6: Commit** `feat: load cleaned transactions from cold to hot layer`

---

### Task 7: 地址正規化與地理編碼試驗

**學習重點：** 地理編碼與精度、快取作為主鍵設計、限流與重試（rate limit、exponential backoff）、先做小規模試驗再決定架構（用數據做決策）。

**Files:**
- Create: `src/bta/geocode.py`
- Modify: `src/bta/db.py`（快取讀寫）、`src/bta/cli.py`（`bta geocode-pilot --n 1000`）
- Test: `tests/test_geocode.py`

**Interfaces:**
- Produces:
  - `def normalize_address(city: str, district: str, raw: str) -> NormalizedAddress`（`NormalizedAddress(key, query, road, precision_target)`）：全形轉半形、去樓層與「之」以後、區段門牌（「1~30號」）取路段；`key` 為正規化後字串，作為快取主鍵
  - `def classify_precision(result: dict) -> Literal["house", "road", "district", "none"]`（依 Nominatim 回傳的 `addresstype`／`class`）
  - `class NominatimClient(client: httpx.Client, user_agent: str, min_interval_s: float = 1.0)`；`def geocode(self, query: str) -> GeocodeResult`（逾時、5xx、429 用 tenacity 重試最多 3 次；仍失敗回 `status="error"`）
  - `def geocode_with_cache(conn, client: NominatimClient, addr: NormalizedAddress) -> GeocodeResult`（先查 `geocode_cache`，沒有才呼叫並寫入）
  - `def pilot_report(results: list[GeocodeResult]) -> PilotReport`：成功率、精度分布、路段以上比例、建議（`distance` 若路段以上 ≥ 70%，否則 `road_match`）

- [ ] **Step 1: 寫失敗的測試**

```python
@pytest.mark.parametrize("raw,road", [
    ("臺北市大安區復興南路一段1~30號", "復興南路一段"),
    ("新北市板橋區文化路二段１２３號五樓", "文化路二段"),
    ("臺北市信義區松仁路100之1號", "松仁路"),
])
def test_normalize_address_extracts_road(raw, road): ...

def test_same_segment_shares_cache_key(): ...           # 同路段兩個區段門牌 → key 相同（路段等級目標時）
def test_classify_precision(): ...                       # road / house / suburb→district / 空結果→none
def test_client_respects_rate_limit(): ...               # 假時鐘：連續兩次呼叫間隔 ≥ 1 秒
def test_error_is_cached_not_raised(conn): ...           # MockTransport 回 500 → status=error 寫入快取
def test_cache_hit_skips_http(conn): ...                 # 第二次查同 key，HTTP 沒被呼叫
def test_pilot_report_recommendation():
    assert pilot_report(fake(road=75, district=20, none=5)).recommendation == "distance"
    assert pilot_report(fake(road=60, district=30, none=10)).recommendation == "road_match"
```

- [ ] **Step 2:** 預期 FAIL。
- [ ] **Step 3:** 實作。
- [ ] **Step 4:** 預期 PASS。
- [ ] **Step 5:** 作者在 `.env` 填 `NOMINATIM_USER_AGENT`，手動跑 `uv run bta geocode-pilot --n 1000`（約 17 分鐘），報告寫到 `docs/geocoding_pilot.md`（進 git）。另外人工抽 100 筆核對座標是否落在正確路段（spec 5.9），記在同一份報告。
- [ ] **Step 6:** **停下來跟作者看報告，決定 `find_comparables` 用距離法或路段法**，結果寫回 spec 5.4。
- [ ] **Step 7: Commit** `feat: add address normalization and geocoding pilot`

---

### Task 8: 批次地理編碼並連到交易

**學習重點：** 長時間批次的可續跑設計（checkpoint）、去重降低外部呼叫量、批次失敗不中斷整體。

**Files:**
- Modify: `src/bta/geocode.py`、`src/bta/db.py`、`src/bta/cli.py`（`bta geocode --limit N`）
- Test: `tests/test_geocode_batch.py`

**Interfaces:**
- Produces:
  - `def pending_addresses(conn, limit: int) -> list[NormalizedAddress]`（熱層有、快取沒有的正規化地址，去重）
  - `def geocode_batch(conn, client: NominatimClient, limit: int) -> dict[str, int]`（每筆各自 commit；可中斷重跑）
  - `def link_transactions(conn) -> int`（依 `normalize_address` 的 key 回填 `transactions.geocode_key`）

- [ ] **Step 1: 寫失敗的測試**

```python
def test_batch_resumes(conn): ...           # 5 個地址，第 3 個時丟例外中斷；重跑只呼叫剩下 2～3 個
def test_pending_dedupes(conn): ...         # 3 筆交易同路段 → 1 個待編碼地址
def test_link_transactions(conn): ...       # 快取有座標後，交易的 geocode_key 被回填
```

- [ ] **Step 2:** 預期 FAIL。
- [ ] **Step 3:** 實作。
- [ ] **Step 4:** 預期 PASS。
- [ ] **Step 5:** 作者手動分次跑完全部（去重後約一兩萬個地址，每秒 1 次約 3～6 小時，可分多天）；最後跑 `link_transactions`，記錄有座標的交易比例到 `docs/geocoding_pilot.md`。
- [ ] **Step 6: Commit** `feat: batch geocoding with resume and transaction linking`

---

### Task 9: 捷運站點、各線站序、最近站

**學習重點：** haversine 距離、為什麼路網要存站序（之後建圖算最短路徑）、轉乘站合併的資料建模、OAuth client credentials（TDX）。

**開工前（帶作者做）：** 註冊 TDX 會員，把 Client ID／Secret 填進 `.env`。

**Files:**
- Create: `src/bta/stations.py`、`tests/fixtures/tdx/station.json`、`tests/fixtures/tdx/station_of_line.json`
- Modify: `src/bta/db.py`、`src/bta/cli.py`（`bta stations`、`bta nearest`）
- Test: `tests/test_stations.py`

**Interfaces:**
- Produces:
  - `def parse_stations(raw: list[dict]) -> list[Station]`、`def parse_line_stations(raw: list[dict]) -> tuple[list[Line], list[LineStation]]`
  - 同名轉乘站合併成一個 `station_id`（例：台北車站在紅線與藍線是同一站），讓第 2 期能直接用 `line_stations` 建圖
  - `def haversine_m(a: tuple[float, float], b: tuple[float, float]) -> float`
  - `def nearest_station(point, stations) -> tuple[str, float]`
  - `def fill_nearest_stations(conn) -> int`（只處理有路段以上精度座標的交易；行政區精度不算）

範圍：台北捷運（TRTC）＋環狀線（NTMC）必做；機場捷運、淡海輕軌、安坑輕軌視 TDX 資料方便度加入。【實作者判斷】

- [ ] **Step 1:** 作者在自己電腦用 TDX 抓一次，存成兩個 fixture（拿掉 token）。
- [ ] **Step 2: 寫失敗的測試**

```python
def test_haversine_known_distance():
    # 兩點約為台北車站與市政府站（實際座標以 fixture 為準），直線約 4.9 公里
    assert haversine_m((25.0478, 121.5170), (25.0411, 121.5651)) == pytest.approx(4_903, abs=5)

def test_transfer_station_merged(): ...          # 紅線與藍線的台北車站 → 同一個 station_id
def test_line_order_preserved(): ...             # 每條線 seq 連續、從 1 開始
def test_nearest_station(): ...                  # 三個假站，點最靠近 B → ("B", 距離)
def test_district_precision_skipped(conn): ...   # precision=district 的交易不填最近站
```

- [ ] **Step 3:** 預期 FAIL。
- [ ] **Step 4:** 實作。
- [ ] **Step 5:** 預期 PASS；作者手動跑 `bta stations`、`bta nearest`，抽幾筆確認合理。
- [ ] **Step 6: Commit** `feat: add mrt stations, line order and nearest station`

---

### Task 10: CI、每季自動匯入、README

**學習重點：** CI 的角色、排程工作、Workload Identity Federation（keyless 認證）vs 服務帳號金鑰、GitHub Secrets。

**開工前（帶作者做）：** 在 GCP 設 Workload Identity Federation 讓 GitHub Actions 能寫 bucket（不存金鑰檔）；把 `DATABASE_URL`（Neon `main` 分支）、`TEST_DATABASE_URL`、`NOMINATIM_USER_AGENT`、TDX 憑證放進 GitHub Secrets。

**Files:**
- Create: `.github/workflows/ci.yml`、`.github/workflows/quarterly-import.yml`
- Modify: `README.md`、`CLAUDE.md`（目前進度）

- [ ] **Step 1:** `ci.yml`：push／PR 時跑 `uv run ruff check .` 與 `uv run pytest`（DB 測試連 Neon `test` 分支）。
- [ ] **Step 2:** `quarterly-import.yml`：每季初排程＋`workflow_dispatch`；依序 `bta ingest`（最新一季）、`bta load`、`bta prune`、`bta geocode --limit 3000`（只補新地址）、`bta nearest`。Actions 單次最長 6 小時，地理編碼量要控制在內。
- [ ] **Step 3:** README：專案一句話、資料來源與授權標示、冷熱分層圖、本機啟動步驟、地理編碼試驗結果連結。
- [ ] **Step 4:** 驗證：CI 綠燈；手動觸發一次 quarterly workflow，GCS 與 Neon 都有新資料。
- [ ] **Step 5: Commit** `ci: add tests and quarterly import workflow`

---

## 第 1 期完成的定義

- `uv run pytest`、`uv run ruff check .` 全部通過。
- GCS 冷層有近 5 年（20 季）× 2 城市的 Parquet；Neon `main` 有清理後交易，每筆可追溯。
- `docs/geocoding_pilot.md` 有試驗成功率、精度分布、人工核對結果、距離法／路段法的決定。
- 有座標的交易都填了最近捷運站與距離；`line_stations` 可供第 2 期算站數。

## 之後的計畫

第 2 期（三個核心工具與 REST 端點）在第 1 期完成、看過真實資料分布後再寫，因為相似條件與放寬順序要用實際資料試算。
