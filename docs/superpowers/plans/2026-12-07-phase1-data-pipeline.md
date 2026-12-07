# 第 1 期：資料管線 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 每週自動向 4 個 AI 平台問題庫裡的每一題，把原始回答、引用網址、被引用網頁內文存進 PostgreSQL。

**Architecture:** 一個 Python 套件 `bta`。`collectors/` 每個平台一個檔，都實作同一個 `Collector` 介面並回傳 `CollectedAnswer`；`runner.py` 負責一輪的排程、重試、補缺；`fetcher.py` 抓被引用網頁；`db.py` 是唯一碰資料庫的地方。由 GitHub Actions 每週觸發 CLI。

**Tech Stack:** Python 3.12、uv、pytest、ruff、psycopg 3、PostgreSQL＋pgvector（Neon：開發用 `dev` 分支、測試用 `test` 分支；CI 用 GitHub Actions 的 pgvector service container）、python-dotenv、httpx、trafilatura、openai、google-genai、PyYAML、pydantic v2、tenacity。

**Spec:** `docs/superpowers/specs/2026-12-07-behindtheanswer-design.md`

## Global Constraints

- Python 3.12；套件管理用 uv；程式碼在 `src/bta/`，測試在 `tests/`。
- 平台代號固定為 `chatgpt`、`gemini`、`google_ai_overview`、`google_ai_mode`。
- 回答狀態固定為 `ok`、`not_shown`（AI Overview 未出現）、`failed`；`failed` 與 `not_shown` 都不是「沒推薦」。
- `answers.raw` 原封不動保存平台回傳的 JSON，只新增不更新。
- 外部呼叫最多重試 3 次。
- 同一網址 7 天內只抓一次。
- 單元測試不打真實 API：用 `tests/fixtures/` 裡錄好的 JSON。真實呼叫只在 `pytest -m live` 執行。
- 開工寫每個 SDK 呼叫前，先用 Context7 查該 SDK 最新寫法（OpenAI Responses web search、google-genai Google Search grounding、SerpApi `google_ai_mode` 與 AI Overview）。
- 機密只從環境變數讀：`DATABASE_URL`、`OPENAI_API_KEY`、`GEMINI_API_KEY`、`SERPAPI_API_KEY`；`.env` 不進 git，提供 `.env.example`。

## Review Focus

1. 某題 Google 沒有顯示 AI Overview → 記為 `not_shown`，不是 `failed`，也不重試三次。（Task 5 測試）
2. 同一網頁帶不同 `utm_*` 參數或 Gemini 轉址 → 正規化成同一個網址，`pages` 只有一列。（Task 3、Task 4 測試）
3. 一輪跑到一半失敗、重跑同一輪 → 只補缺的「題目 × 平台」，不產生重複列。（Task 6 測試）
4. 被引用網頁回 403、逾時、是 PDF 或非 HTML → 記錄狀態，不中斷整批，引用本身保留。（Task 7 測試）
5. 某平台缺 API key → 該平台整批跳過並記錄 log，其他平台照跑。（Task 6 測試）

---

### Task 1: 專案骨架與題庫設定

**Files:**
- Create: `pyproject.toml`、`.gitignore`、`.env.example`、`README.md`
- Create: `src/bta/__init__.py`、`src/bta/config.py`
- Create: `data/questions.yaml`
- Test: `tests/test_config.py`

**Interfaces:**
- Produces:
  - `class Question(BaseModel): id: str; category: Literal["skincare", "tech"]; text: str`
  - `def load_questions(path: Path = Path("data/questions.yaml")) -> list[Question]`
  - `PLATFORMS: tuple[str, ...] = ("chatgpt", "gemini", "google_ai_overview", "google_ai_mode")`

- [ ] **Step 1:** `uv init --package`，加入 Tech Stack 列的相依套件與 dev 相依（pytest、ruff）；`pyproject.toml` 設 pytest marker `live`，預設 `-m "not live"`。`.env.example` 列出 `DATABASE_URL`、`TEST_DATABASE_URL`、`OPENAI_API_KEY`、`GEMINI_API_KEY`、`SERPAPI_API_KEY`；用 python-dotenv 讀 `.env`。
- [ ] **Step 2:** 寫 `data/questions.yaml`：保養品（`skincare`）15 題、3C（`tech`）15 題，台灣消費者口吻，例如「敏感肌適合哪款防曬？」「3 萬以內推薦哪台筆電？」。id 格式 `skincare-01`、`tech-01`。題目裡不出現特定品牌名。
- [ ] **Step 3: 寫失敗的測試**

```python
def test_load_questions_parses_yaml(tmp_path):
    p = tmp_path / "q.yaml"
    p.write_text("- {id: skincare-01, category: skincare, text: 敏感肌防曬推薦？}\n", encoding="utf-8")
    qs = load_questions(p)
    assert qs == [Question(id="skincare-01", category="skincare", text="敏感肌防曬推薦？")]


def test_duplicate_ids_rejected(tmp_path):
    p = tmp_path / "q.yaml"
    p.write_text("- {id: a, category: tech, text: x}\n- {id: a, category: tech, text: y}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate"):
        load_questions(p)


def test_repo_question_bank_is_valid():
    qs = load_questions()
    assert sum(q.category == "skincare" for q in qs) == 15
    assert sum(q.category == "tech" for q in qs) == 15
```

- [ ] **Step 4:** `uv run pytest tests/test_config.py -v`，預期 FAIL（找不到 `load_questions`）。
- [ ] **Step 5:** 實作 `config.py`。
- [ ] **Step 6:** `uv run pytest tests/test_config.py -v` 預期 PASS；`uv run ruff check .` 無錯。
- [ ] **Step 7: Commit** `chore: scaffold project and question bank`

---

### Task 2: 資料庫 schema 與存取層

**Files:**
- Create: `src/bta/schema.sql`、`src/bta/models.py`、`src/bta/db.py`
- Test: `tests/conftest.py`、`tests/test_db.py`

**Interfaces:**
- Consumes: `Question`（Task 1）
- Produces（`db.py`，全部接收 `conn: psycopg.Connection`）：
  - `def apply_schema(conn) -> None`（可重複執行）
  - `def upsert_questions(conn, questions: list[Question]) -> None`
  - `def create_round(conn, label: str) -> int`（`label` 例 `2026-W50`，已存在則回傳既有 id）
  - `def existing_pairs(conn, round_id: int) -> set[tuple[str, str]]`（已有 `ok` 或 `not_shown` 的 (question_id, platform)）
  - `def insert_answer(conn, round_id: int, ans: CollectedAnswer) -> int`（連同 citations 一起寫，同一交易）
  - `def urls_due_for_fetch(conn, max_age_days: int = 7, limit: int = 500) -> list[str]`
  - `def insert_page(conn, page: FetchedPage) -> None`

Schema（表與關鍵欄位，型別由實作者定）：
- `questions(id PK, category, text)`
- `rounds(id PK, label UNIQUE, started_at)`
- `answers(id PK, round_id FK, question_id FK, platform, status, text, raw jsonb, error, collected_at)`；`(round_id, question_id, platform)` 上對 `status in ('ok','not_shown')` 建 partial unique index（`failed` 可以有多列，作為失敗紀錄）。
- `citations(id PK, answer_id FK, position int, url, title)`
- `pages(id PK, url, fetched_at, http_status, content_type, title, text, status)`；`status` 為 `ok`、`blocked`、`not_html`、`error`。

這個 Task 也建立 `src/bta/models.py`，定義之後所有 Task 共用的資料模型（之後只用不改）：
- `class Citation(BaseModel): url: str; title: str | None; position: int`
- `class CollectedAnswer(BaseModel): question_id: str; platform: str; status: Literal["ok","not_shown","failed"]; text: str | None; raw: dict; citations: list[Citation]; error: str | None = None`
- `class FetchedPage(BaseModel): url: str; http_status: int | None; content_type: str | None; title: str | None; text: str | None; status: Literal["ok","blocked","not_html","error"]`

- [ ] **Step 1:** `conftest.py` 提供 `conn` fixture：連 `TEST_DATABASE_URL`（Neon `test` 分支；未設定時整個 DB 測試 `pytest.skip`，並提示要設定；網址等於 `DATABASE_URL` 時拒絕執行，避免清掉開發資料），每個測試前 `apply_schema` 並 truncate 所有表。
- [ ] **Step 2: 寫失敗的測試**

```python
def test_create_round_is_idempotent(conn):
    assert create_round(conn, "2026-W50") == create_round(conn, "2026-W50")


def test_insert_answer_writes_citations_and_existing_pairs(conn):
    upsert_questions(conn, [Question(id="tech-01", category="tech", text="x")])
    r = create_round(conn, "2026-W50")
    ans = CollectedAnswer(
        question_id="tech-01",
        platform="chatgpt",
        status="ok",
        text="A 很好",
        raw={"k": 1},
        citations=[Citation(url="https://a.com/x", title="A", position=0)],
    )
    insert_answer(conn, r, ans)
    assert existing_pairs(conn, r) == {("tech-01", "chatgpt")}
    assert conn.execute("select count(*) from citations").fetchone()[0] == 1


def test_failed_answers_do_not_count_as_existing(conn):
    upsert_questions(conn, [Question(id="tech-01", category="tech", text="x")])
    r = create_round(conn, "2026-W50")
    insert_answer(
        conn,
        r,
        CollectedAnswer(
            question_id="tech-01",
            platform="gemini",
            status="failed",
            text=None,
            raw={},
            citations=[],
            error="timeout",
        ),
    )
    assert existing_pairs(conn, r) == set()


def test_second_ok_answer_for_same_pair_rejected(
    conn,
): ...  # 同一 (round, question, platform) 寫兩次 ok → 拋 psycopg.errors.UniqueViolation


def test_urls_due_for_fetch_skips_recently_fetched(
    conn,
): ...  # 一個網址 3 天前抓過、一個沒抓過 → 只回傳沒抓過的那個
```

- [ ] **Step 3:** 在 `.env` 設好 `TEST_DATABASE_URL` 後跑 `uv run pytest tests/test_db.py -v`，預期 FAIL。
- [ ] **Step 4:** 實作 `schema.sql`、`models.py`、`db.py`（純 SQL，不用 ORM）。
- [ ] **Step 5:** `uv run pytest tests/test_db.py -v` 預期 PASS。
- [ ] **Step 6: Commit** `feat: add database schema and access layer`

---

### Task 3: Collector 介面與網址正規化

**Files:**
- Create: `src/bta/collectors/__init__.py`、`src/bta/collectors/base.py`、`src/bta/urls.py`
- Test: `tests/test_urls.py`

**Interfaces:**
- Consumes: `Citation`、`CollectedAnswer`（`models.py`，Task 2）、`Question`（Task 1）
- Produces:
  - `class Collector(Protocol): platform: str; required_env: tuple[str, ...]; def collect(self, question: Question) -> CollectedAnswer`
  - `def normalize_url(url: str) -> str`
  - `def dedupe_citations(cits: list[Citation]) -> list[Citation]`（依正規化後網址去重，保留第一次出現的 position 順序並重新編號 0..n-1）

- [ ] **Step 1: 寫失敗的測試**

```python
@pytest.mark.parametrize(
    "raw,expected",
    [
        ("https://Example.com/a?utm_source=x&id=3#top", "https://example.com/a?id=3"),
        ("https://example.com/a/?gclid=1&fbclid=2", "https://example.com/a/"),
        ("http://example.com/a?b=2&a=1", "http://example.com/a?a=1&b=2"),
        ("https://example.com/a?srsltid=abc", "https://example.com/a"),
    ],
)
def test_normalize_url(raw, expected):
    assert normalize_url(raw) == expected


def test_dedupe_citations_keeps_first_and_renumbers():
    cits = [
        Citation(url="https://a.com/x?utm_source=g", title="A", position=0),
        Citation(url="https://b.com", title="B", position=1),
        Citation(url="https://a.com/x", title="A2", position=2),
    ]
    out = dedupe_citations(cits)
    assert [(c.url, c.position) for c in out] == [("https://a.com/x", 0), ("https://b.com/", 1)]
```

去除的追蹤參數：所有 `utm_*`、`gclid`、`fbclid`、`srsltid`、`ref`。host 轉小寫、去 fragment、query 參數排序；路徑為空時補 `/`。

- [ ] **Step 2:** 跑 `uv run pytest tests/test_urls.py -v`，預期 FAIL。
- [ ] **Step 3:** 實作（用 `urllib.parse`）。
- [ ] **Step 4:** 預期 PASS。
- [ ] **Step 5: Commit** `feat: add collector protocol and url normalization`

---

### Task 4: ChatGPT 與 Gemini collector

**Files:**
- Create: `src/bta/collectors/chatgpt.py`、`src/bta/collectors/gemini.py`
- Create: `tests/fixtures/chatgpt_response.json`、`tests/fixtures/gemini_response.json`
- Test: `tests/test_collectors_llm.py`

**Interfaces:**
- Consumes: `Collector`、`CollectedAnswer`、`dedupe_citations`（Task 3）
- Produces:
  - `class ChatGPTCollector`（`platform="chatgpt"`，`required_env=("OPENAI_API_KEY",)`）；`def parse_chatgpt(question_id: str, raw: dict) -> CollectedAnswer`
  - `class GeminiCollector`（`platform="gemini"`，`required_env=("GEMINI_API_KEY",)`）；`def parse_gemini(question_id: str, raw: dict, resolve: Callable[[str], str]) -> CollectedAnswer`
  - `def resolve_redirect(url: str, client: httpx.Client) -> str`（對 `vertexaisearch.cloud.google.com/grounding-api-redirect/` 網址發 HEAD、不跟隨轉址、讀 `Location`；失敗回傳原網址）

做法：`collect()` 呼叫 SDK、把回應 `model_dump()` 成 dict 存進 `raw`，再交給 `parse_*`。ChatGPT 用 Responses API 的 web search 工具，引用來自 output text 的 `url_citation` annotations；Gemini 用 Google Search grounding，引用來自 `grounding_metadata.grounding_chunks[].web`。prompt 只送題目原文，不加系統提示，模擬一般人提問；台灣地區設定依各 SDK 支援方式（如 web search 的 user location）。

- [ ] **Step 1:** 用 `pytest -m live` 的小腳本各打一次真實 API，把回應存成兩個 fixture（拿掉任何金鑰）。
- [ ] **Step 2: 寫失敗的測試**

```python
def test_parse_chatgpt_extracts_text_and_citations():
    raw = json.loads(Path("tests/fixtures/chatgpt_response.json").read_text(encoding="utf-8"))
    ans = parse_chatgpt("skincare-01", raw)
    assert ans.status == "ok" and ans.platform == "chatgpt"
    assert ans.text and len(ans.citations) >= 1
    assert all("utm_" not in c.url for c in ans.citations)


def test_parse_gemini_resolves_redirects():
    raw = json.loads(Path("tests/fixtures/gemini_response.json").read_text(encoding="utf-8"))
    ans = parse_gemini("skincare-01", raw, resolve=lambda u: "https://real.example/page")
    assert ans.citations and all(c.url == "https://real.example/page" for c in ans.citations[:1])
    assert all("vertexaisearch" not in c.url for c in ans.citations)


def test_resolve_redirect_falls_back_on_error():
    transport = httpx.MockTransport(lambda req: httpx.Response(500))
    with httpx.Client(transport=transport) as c:
        assert (
            resolve_redirect("https://vertexaisearch.cloud.google.com/grounding-api-redirect/x", c)
            == "https://vertexaisearch.cloud.google.com/grounding-api-redirect/x"
        )


@pytest.mark.live
def test_live_chatgpt_smoke(): ...  # 真打一次，status == "ok"
```

- [ ] **Step 3:** 預期 FAIL。
- [ ] **Step 4:** 實作兩個 collector。
- [ ] **Step 5:** `uv run pytest tests/test_collectors_llm.py -v` 預期 PASS。
- [ ] **Step 6: Commit** `feat: add chatgpt and gemini collectors`

---

### Task 5: Google AI Overview 與 AI Mode collector（SerpApi）

**Files:**
- Create: `src/bta/collectors/serpapi.py`
- Create: `tests/fixtures/serpapi_ai_mode.json`、`tests/fixtures/serpapi_ai_overview.json`、`tests/fixtures/serpapi_no_overview.json`
- Test: `tests/test_collectors_serpapi.py`

**Interfaces:**
- Consumes: Task 3 的介面
- Produces:
  - `class AIModeCollector`（`platform="google_ai_mode"`）、`class AIOverviewCollector`（`platform="google_ai_overview"`），`required_env=("SERPAPI_API_KEY",)`
  - `def parse_ai_mode(question_id: str, raw: dict) -> CollectedAnswer`
  - `def parse_ai_overview(question_id: str, raw: dict) -> CollectedAnswer`

做法：用 httpx 直接呼叫 SerpApi REST，參數 `gl=tw`、`hl=zh-tw`。AI Overview 若需要第二次請求（`page_token`），在 `collect()` 裡處理，兩次回應都存進 `raw`。回答文字由 text blocks 串接。

- [ ] **Step 1:** 錄三個 fixture（含一題確定沒有 AI Overview 的）。
- [ ] **Step 2: 寫失敗的測試**

```python
def test_parse_ai_mode_ok(): ...  # status == "ok"、text 非空、citations >= 1
def test_parse_ai_overview_ok(): ...  # 同上
def test_missing_overview_is_not_shown():
    raw = json.loads(Path("tests/fixtures/serpapi_no_overview.json").read_text(encoding="utf-8"))
    ans = parse_ai_overview("tech-01", raw)
    assert ans.status == "not_shown" and ans.text is None and ans.citations == []


def test_serpapi_error_payload_is_failed():
    ans = parse_ai_mode("tech-01", {"error": "Invalid API key"})
    assert ans.status == "failed" and "Invalid API key" in ans.error
```

- [ ] **Step 3:** 預期 FAIL。
- [ ] **Step 4:** 實作。
- [ ] **Step 5:** 預期 PASS。
- [ ] **Step 6: Commit** `feat: add serpapi collectors for google ai overview and ai mode`

---

### Task 6: 一輪採樣執行器與 CLI

**Files:**
- Create: `src/bta/runner.py`、`src/bta/cli.py`
- Modify: `pyproject.toml`（加 `[project.scripts] bta = "bta.cli:main"`）
- Test: `tests/test_runner.py`

**Interfaces:**
- Consumes: `db.*`（Task 2）、`Collector`（Task 3）、四個 collector（Task 4、5）、`load_questions`（Task 1）
- Produces:
  - `def available_collectors(env: Mapping[str, str]) -> list[Collector]`（缺 key 的平台不列入，並 `logging.warning` 平台名與缺的變數）
  - `def run_round(conn, label: str, questions: list[Question], collectors: list[Collector]) -> RoundSummary`
  - `class RoundSummary(BaseModel): round_id: int; ok: int; not_shown: int; failed: int; skipped_existing: int`
  - CLI：`bta collect [--label 2026-W50]`（預設用當週 ISO 週）、`bta fetch-pages`（Task 7）

做法：對每個 (question, collector) 若已在 `existing_pairs` 就跳過；否則呼叫 `collect()`，例外用 tenacity 重試最多 3 次（指數退避），仍失敗就寫一筆 `status="failed"` 並繼續。`not_shown` 不重試。每筆寫入各自 commit，中途當掉不會丟掉已完成的。

- [ ] **Step 1: 寫失敗的測試**（用假的 collector）

```python
class FakeCollector:
    def __init__(self, platform, behavior):
        self.platform, self.behavior, self.calls = platform, behavior, 0

    required_env = ()

    def collect(self, q):
        self.calls += 1
        return self.behavior(q, self.calls)


def test_rerun_only_fills_missing_pairs(conn, two_questions):
    flaky = FakeCollector(
        "gemini", lambda q, n: raise_(RuntimeError()) if q.id == "tech-02" else ok(q, "gemini")
    )
    s1 = run_round(conn, "2026-W50", two_questions, [flaky])
    assert (s1.ok, s1.failed) == (1, 1)
    fixed = FakeCollector("gemini", lambda q, n: ok(q, "gemini"))
    s2 = run_round(conn, "2026-W50", two_questions, [fixed])
    assert (s2.ok, s2.skipped_existing) == (1, 1) and fixed.calls == 1


def test_retries_three_times_then_records_failed(conn, two_questions): ...  # calls == 3 每題、failed 列存在
def test_not_shown_is_not_retried(conn, two_questions): ...  # calls == 1、not_shown == 2
def test_available_collectors_skips_platform_without_key(caplog):
    cs = available_collectors({"OPENAI_API_KEY": "x"})
    assert [c.platform for c in cs] == ["chatgpt"]
    assert "SERPAPI_API_KEY" in caplog.text
```

測試裡把 tenacity 等待設為 0，避免拖慢。

- [ ] **Step 2:** 預期 FAIL。
- [ ] **Step 3:** 實作 `runner.py`、`cli.py`。
- [ ] **Step 4:** `uv run pytest tests/test_runner.py -v` 預期 PASS。
- [ ] **Step 5:** 手動驗證：只設 `OPENAI_API_KEY`，用 2 題的臨時題庫跑 `uv run bta collect --label manual-test`，確認 `answers` 有 2 列 `ok`。
- [ ] **Step 6: Commit** `feat: add round runner with retry and resume`

---

### Task 7: 被引用網頁抓取

**Files:**
- Create: `src/bta/fetcher.py`
- Modify: `src/bta/cli.py`
- Test: `tests/test_fetcher.py`

**Interfaces:**
- Consumes: `urls_due_for_fetch`、`insert_page`、`FetchedPage`（Task 2）
- Produces:
  - `def fetch_page(url: str, client: httpx.Client) -> FetchedPage`
  - `def fetch_due_pages(conn, client: httpx.Client, limit: int = 500) -> dict[str, int]`（回傳各 status 計數）

做法：逾時 15 秒、跟隨轉址、User-Agent 用通用名稱 `BehindTheAnswer/0.1`；`text/html` 才用 trafilatura 抽正文與標題；401/403/429 記 `blocked`；非 HTML 記 `not_html`；其他例外記 `error`。同網域之間間隔 1 秒。

- [ ] **Step 1: 寫失敗的測試**（`httpx.MockTransport`）

```python
@pytest.mark.parametrize(
    "resp,status",
    [
        (
            httpx.Response(
                200,
                headers={"content-type": "text/html"},
                text="<html><title>T</title><body><article><p>"
                + "內文" * 100
                + "</p></article></body></html>",
            ),
            "ok",
        ),
        (httpx.Response(403), "blocked"),
        (httpx.Response(200, headers={"content-type": "application/pdf"}, content=b"%PDF"), "not_html"),
    ],
)
def test_fetch_page_status(resp, status):
    with httpx.Client(transport=httpx.MockTransport(lambda r: resp)) as c:
        assert fetch_page("https://a.com/x", c).status == status


def test_timeout_is_error_not_crash():
    def boom(r):
        raise httpx.ReadTimeout("t")

    with httpx.Client(transport=httpx.MockTransport(boom)) as c:
        assert fetch_page("https://a.com/x", c).status == "error"


def test_fetch_due_pages_continues_after_failures(conn): ...  # 3 個網址其中 1 個 403 → 3 列 pages、計數正確
```

- [ ] **Step 2:** 預期 FAIL。
- [ ] **Step 3:** 實作，並接上 `bta fetch-pages`。
- [ ] **Step 4:** `uv run pytest -v` 全部 PASS。
- [ ] **Step 5: Commit** `feat: add cited page fetcher`

---

### Task 8: 每週排程與 README

**Files:**
- Create: `.github/workflows/weekly-collect.yml`、`.github/workflows/ci.yml`
- Modify: `README.md`

- [ ] **Step 1:** `ci.yml`：push／PR 時起 pgvector service container，跑 `uv run ruff check .` 與 `uv run pytest`。
- [ ] **Step 2:** `weekly-collect.yml`：`schedule: cron "0 1 * * 1"`（台灣時間週一 09:00）＋`workflow_dispatch`；依序 `bta collect`、`bta fetch-pages`；機密從 GitHub Secrets 讀。
- [ ] **Step 3:** README 寫：專案一句話、目前進度（第 1 期）、本機啟動步驟（建立 Neon 專案與 `dev`／`test` 分支、`.env`、`uv run bta collect`）。作品說明的完整版留到第 4 期。
- [ ] **Step 4:** 驗證：push 後 CI 綠燈；在 GitHub 手動觸發 weekly workflow 一次，確認 Neon 資料庫有新的一輪資料。
- [ ] **Step 5: Commit** `ci: add tests and weekly collection workflow`

---

## 之後的計畫

第 2 期（LLM 判斷、Metrics、評估）、第 3 期（RAG 與 agent）、第 4 期（前端與部署）在第 1 期完成、看過真實資料後再各寫一份，因為判斷的 prompt 與標註格式要依實際回答長相決定。
