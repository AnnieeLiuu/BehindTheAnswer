# CLAUDE.md

## 專案

BehindTheAnswer：給首購族的買房行情 chatbot。用實價登錄與捷運站點等政府開放資料現算答案，每個答案背後的計算都攤開可查。

- 設計文件：`docs/superpowers/specs/2026-12-13-behindtheanswer-housing-design.md`（最高依據）；GEO 版 `2026-12-07-...-design.md` 已取代，僅留作歷史
- 第 1 期計畫：`docs/superpowers/plans/2026-12-13-phase1-housing-data.md`（草稿，待作者確認）
- Python 套件與 CLI 名稱：`bta`；套件管理用 uv；測試 `uv run pytest`；lint `uv run ruff check .`

## 協作方式

- **這個專案的目的是讓作者學技術、放進履歷**，不趕進度；概念紮實比做得快重要。
- **一次只做一小步。** 一個 Task 若包含多個概念，就拆成小步，每一小步只處理一個概念（計畫裡每個 Task 有「學習重點」可參考）。開工前用幾句話說明這一步做什麼、為什麼這樣設計、有哪些其他做法。
- 照計畫用 TDD：先寫測試、跑一次看它失敗、再寫程式、跑到通過。測試結果原樣呈現。
- **每一小步做完就停下來**：整理做了什麼，出 2～4 題確認理解的問題（為什麼這樣設計、某情況會怎樣、有什麼取捨、面試被問到怎麼回答），等回答、給回饋，確認懂了才進下一步。不要連續做多步。
- 作者回答有誤或模糊時，直接指出並補充，不要含糊帶過。
- 用繁體中文溝通。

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
- 本專案從零開發，只借用公開的 GEO 產業概念；不引用任何其他公司的文件、程式碼或資料。
- 資料庫用 Neon：`dev` 分支開發、`test` 分支跑測試（`TEST_DATABASE_URL`）。

## 目前進度

- 專案已從 GEO 轉向買房行情 chatbot（見新設計文件）。
- **下一步：作者確認第 1 期計畫草稿**，之後從 `main` 開 `phase1-housing-data` 分支，Task 1 為乾淨骨架。
- 開始資料庫任務前，要先帶使用者一步步建立 Neon 專案與 `dev`、`test` 兩個分支，並把連線網址填進 `.env`（使用者不需要把網址貼給 Claude）；開始冷層任務前，帶使用者建立 GCP 專案、GCS bucket（免費區域）與預算警示。
- 每完成一個任務，更新這一節。
