# CLAUDE.md

## 專案

BehindTheAnswer：給首購族的買房行情 chatbot。用實價登錄與捷運站點等政府開放資料現算答案，每個答案背後的計算都攤開可查。

- 設計文件：`docs/superpowers/specs/2026-12-13-behindtheanswer-housing-design.md`（最高依據）；GEO 版 `2026-12-07-...-design.md` 已取代，僅留作歷史
- 第 1 期計畫：待撰寫（GEO 版舊計畫已刪除，見 git 歷史）
- Python 套件與 CLI 名稱：`bta`；套件管理用 uv；測試 `uv run pytest`；lint `uv run ruff check .`

## 協作方式

- **一次只做一個任務。** 開工前用幾句話說明這一步做什麼、為什麼這樣設計。
- 照計畫用 TDD：先寫測試、跑一次看它失敗、再寫程式、跑到通過。測試結果原樣呈現。
- **每個任務做完就停下來**：整理做了什麼，出 2～4 題確認理解的問題（為什麼這樣設計、某情況會怎樣、有什麼取捨），等回答、給回饋，確認懂了才進下一個任務。不要連續做多個任務。
- 用繁體中文溝通。

### 用 GitHub issue 管理任務

本專案的主要目的是學習實作，每個任務都要走完以下流程：

1. **開 issue**（寫第 N 期計畫時，把每個任務各開成一個 issue）：目標、為什麼這樣設計、驗收條件、**這個任務要學會的概念**。每期一個 milestone（例：「第 1 期：資料管線」）；label 用 `task`、`bug`、`learning`。
2. **實作**：開分支、TDD；PR 描述寫 `Closes #N`。
3. **考使用者**（做完、合併前）：出 2～4 題，使用者回答後給回饋；沒答好的部分補充說明並追問，確認懂了才算完成。
4. **作答紀錄不公開**：題目、使用者的回答、回饋**不寫進 issue、PR 或本 repo 任何檔案**（repo 是公開的）。issue 只留任務本身與完成狀態。作答紀錄寫進私人 repo `AnnieeLiuu/learning-notes`（本機 `../learning-notes`，格式見其 README）；寫之前先 pull，寫完 commit 並 push。

只用在本專案；PickForMe 依它自己的 AGENTS.md。

## 分支與合併

- **`main` 永遠保持能用**：測試全部通過，不放做到一半的東西。
- **開分支的時機**
  - 每一期一個分支：`phase1-data-pipeline`、`phase2-...`。
  - 期與期之間的獨立修正或小功能開短分支：`fix/<主題>`、`feat/<主題>`。
- **可以直接改 `main`**：只改文件（README、CLAUDE.md、錯字），不動程式。
- **合併回 `main` 的條件**
  1. 該分支的任務全部完成，`uv run pytest` 與 `uv run ruff check .` 全部通過。
  2. 整個分支做過一次審查。
  3. 在 GitHub 開 Pull Request，說明做了什麼、為什麼。
  4. **由使用者按合併**，Claude 不自己合併、不 force push `main`。
- **合併之後**：更新本檔「目前進度」，刪除已合併的分支（本機與遠端）。

## 規則

- commit 身分一律是 `AnnieeLiuu <111739778+AnnieeLiuu@users.noreply.github.com>`（per-repo 設定；clone 後要重設）。不要用這台電腦上的其他 GitHub 帳號。
- `.env` 不進 git；機密只從環境變數讀。
- **多台電腦開發**（家裡電腦、公司電腦）：開工前先 `git fetch` 並 pull 目前分支；本機落後遠端時，先同步再改東西。離開前 commit 並 push，不留只存在本機的工作。push 被拒時，先看遠端多了什麼，不 force push、不直接蓋掉。
- 本專案從零開發，只用政府開放資料與自己寫的程式；不引用任何其他公司的文件、程式碼或資料。
- 資料庫用 Neon：`dev` 分支開發、`test` 分支跑測試（`TEST_DATABASE_URL`）。

## 目前進度

- 專案已從 GEO 轉向買房行情 chatbot（見新設計文件）。
- **下一步：撰寫新的第 1 期計畫**，之後從 `main` 開 `phase1-housing-data` 分支，Task 1 為乾淨骨架。
- 開始資料庫任務前，要先帶使用者一步步建立 Neon 專案與 `dev`、`test` 兩個分支，並把連線網址填進 `.env`（使用者不需要把網址貼給 Claude）；開始冷層任務前，帶使用者建立 GCP 專案、GCS bucket（免費區域）與預算警示。
- **平行工作線：共用 LLM harness（2026-12-16 決定）**
  - 做一個共用的 LLM harness 套件，讓 PickForMe（`AnnieeLiuu/pickforme`）與本專案都建在它上面。
  - 放在**獨立 repo**（不是 `bta.harness`），以免 PickForMe 依賴本專案。
  - 做法是**從 PickForMe 既有程式抽出**（gateway／fallback、Langfuse tracing、eval runner；prompt／skill registry 只在本專案也會用到時才抽），不從零設計。
  - 盤點文件在 PickForMe repo：`docs/plans/2026-12-16-harness-extraction-inventory.md`。建議順序：先在 PickForMe 補 characterization tests → tracing → gateway → eval runner。
  - 下一步：依盤點文件 §H 的待決定問題與使用者逐題決定，再設計套件介面。第 1 期（資料管線）不呼叫 LLM，不受影響；harness 影響第 3 期（agent），在那之前要把本設計文件改成依賴 harness 套件。
- 每完成一個任務，更新這一節。
