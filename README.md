# BehindTheAnswer

給首購族的買房行情 chatbot。用實價登錄與捷運站點等政府開放資料「現算」答案，並把每個答案背後的計算過程攤開可查：用了哪些成交、排除了哪些交易、為什麼。

> 開發中。目前在第 1 期：把實價登錄資料整理成乾淨、可追溯的資料庫。設計見 `docs/superpowers/specs/2026-12-13-behindtheanswer-housing-design.md`。

## 開發

需要 [uv](https://docs.astral.sh/uv/) 與 Python 3.12。

```bash
uv sync                       # 安裝依賴
uv run pytest                 # 單元測試（不連任何外部系統）
uv run pytest -m db           # 資料庫測試（需要 .env 的 TEST_DATABASE_URL，只連 Neon test 分支）
uv run ruff check .           # lint
uv run ruff format --check .  # 格式檢查
```

### clone 之後

1. 設定 commit 身分（per-repo）。
2. 複製 `.env.example` 成 `.env` 並填入需要的值。
3. 啟用版控裡的 git hooks：`git config core.hooksPath .githooks`

## 資料來源與授權標示

- 不動產成交資料：內政部不動產交易實價查詢服務網（實價登錄開放資料）
- 地理編碼：© OpenStreetMap contributors（ODbL），透過 Nominatim
- 捷運站點：交通部 TDX 運輸資料流通服務
