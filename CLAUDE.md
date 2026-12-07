# CLAUDE.md

## 專案

BehindTheAnswer：同一個問題問 4 個 AI 搜尋（ChatGPT、Gemini、Google AI Overview、Google AI Mode），看它們推薦誰、根據什麼來源、彼此是否一致。

- 設計文件：`docs/superpowers/specs/2026-12-07-behindtheanswer-design.md`（最高依據）
- 第 1 期計畫：`docs/superpowers/plans/2026-12-07-phase1-data-pipeline.md`
- Python 套件與 CLI 名稱：`bta`；套件管理用 uv；測試 `uv run pytest`；lint `uv run ruff check .`

## 協作方式

- **一次只做一個任務。** 開工前用幾句話說明這一步做什麼、為什麼這樣設計。
- 照計畫用 TDD：先寫測試、跑一次看它失敗、再寫程式、跑到通過。測試結果原樣呈現。
- **每個任務做完就停下來**：整理做了什麼，出 2～4 題確認理解的問題（為什麼這樣設計、某情況會怎樣、有什麼取捨），等回答、給回饋，確認懂了才進下一個任務。不要連續做多個任務。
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

- 分支：`phase1-data-pipeline`
- 第 1 期：Task 1 ✅（專案骨架與題庫）
- **下一步：Task 2（資料庫 schema 與存取層）**。開工前要先帶使用者一步步建立 Neon 專案與 `dev`、`test` 兩個分支，並把連線網址填進 `.env`（使用者不需要把網址貼給 Claude）。
- 每完成一個任務，更新這一節。
