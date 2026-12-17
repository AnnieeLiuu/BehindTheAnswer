# CLAUDE.md

本檔上限 80 行（`tests/test_docs.py` 會檢查）。只放每次都要知道的事；細節放 `docs/`，這裡留一行指引。

## 專案

BehindTheAnswer：給首購族的買房行情 chatbot。用實價登錄與捷運站點等政府開放資料現算答案，每個答案背後的計算都攤開可查。

- 設計文件（最高依據）：`docs/superpowers/specs/2026-12-13-behindtheanswer-housing-design.md`。GEO 版已取代，僅留作歷史。
- 第 1 期計畫：`docs/superpowers/plans/2026-12-16-phase1-housing-data.md`
- 協作流程細節：`docs/workflow.md`；系統架構圖：`docs/architecture.md`（每期結束更新完成狀態）
- Python 套件與 CLI：`bta`；uv；測試 `uv run pytest`；lint `uv run ruff check .`、`uv run ruff format --check .`

## 協作方式

- 用繁體中文溝通。
- **一次只做一個任務。** 開工前用幾句話說明這一步做什麼、為什麼這樣設計。
- 照計畫用 TDD：先寫測試、跑一次看它失敗、再寫程式、跑到通過。測試結果原樣呈現。
- **每個任務做完就停下來考使用者**：面試題形式、問設計與取捨，題數依與 AI engineer 的相關程度（見 `docs/workflow.md`「小測驗方式」）。作答紀錄只寫進私人 repo `learning-notes`，不寫進本 repo、issue 或 PR。見 `docs/workflow.md`。
- **每個任務一個 GitHub issue**，每期一個 milestone。見 `docs/workflow.md`。
- **計畫動工前要經過獨立 subagent 審查**，審查紀錄附在計畫末尾。見 `docs/workflow.md`。

## 分支與合併

- `main` 永遠保持能用。每期一個分支；期與期之間用 `fix/<主題>`、`feat/<主題>`。
- 只改文件（README、CLAUDE.md、docs、錯字）可以直接改 `main`。
- 合併條件：任務全部完成、檢查全過、CI 綠燈、整個分支審查過、開 PR。**由使用者按合併**，Claude 不自己合併、不 force push `main`。細節見 `docs/workflow.md`。

## 規則

- commit 身分一律是 `AnnieeLiuu <111739778+AnnieeLiuu@users.noreply.github.com>`（per-repo 設定；clone 後要重設）。不要用這台電腦上的其他 GitHub 帳號。
- `.env` 不進 git；機密只從環境變數讀，而且只有 `bta.settings.get_settings()` 會讀。
- 測試不碰外部系統：沒標 `db`／`live` 的測試一連外就失敗；`db` 測試只連 Neon `test` 分支。
- 多台電腦開發：開工前先 pull，離開前 commit 並 push；push 被拒時先看遠端多了什麼，不 force push。
- 本專案從零開發，只用政府開放資料與自己寫的程式；不引用任何其他公司的文件、程式碼或資料。
- 資料庫用 Neon：`dev` 分支開發、`test` 分支跑測試（`TEST_DATABASE_URL`）。

## 目前進度

只寫現在的狀態，最多 10 行；做完的事看 git 紀錄與 issue。

- 第 1 期進行中：分支 `phase1-housing-data`，milestone「第 1 期：資料管線」，issue #N 對應 Task N。Task 0–4 ✅；**下一步 Task 5（#5）**。
- 計畫末尾的 4 個待決事項先照初版預設，Task 9 跑出排除報告後定案。
- 舊 GEO 骨架保存在 tag `archive/geo-phase1`（分支已刪）。
- 平行工作線：共用 LLM harness，從 PickForMe 抽出，目前在 PickForMe 那邊補測試與修正。見 `docs/workflow.md`。
- 開始資料庫任務前，帶使用者建立 Neon 專案與 `dev`、`test` 分支並填 `.env`（網址不用貼給 Claude）。GCP 已設好：專案與 bucket 皆為 `behindtheanswer-cold`，全帳戶預算警示 US$1；換電腦要重跑 `gcloud auth application-default login`。
