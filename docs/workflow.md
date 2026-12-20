# 協作流程細節

CLAUDE.md 只放每次都要知道的規則；細節在這裡。

## 計畫審查

每份計畫（`docs/superpowers/plans/`）寫完後、動工前，都要派一個獨立的 subagent 審查：

- 對照設計文件與實際程式碼、資料，找錯誤、遺漏、邊界情況、前後介面不一致，以及測試能不能真的抓到錯。
- 審查意見逐條處理：採納，或說明不採納的理由。
- 在計畫末尾加「審查紀錄」，再請使用者確認。

## 改動先給使用者看過再提交

- 每個任務（或任何程式改動）做完，先跑完測試與 lint，但**不 commit**；把改動留在工作目錄，讓使用者在 VS Code 的 Source Control → Changes 逐檔看差異。
- 使用者看過並同意後，才 commit 並 push。
- 例外：使用者要換電腦或結束工作前，尚未確認的改動仍要先 commit 並 push（見「多台電腦開發」），Claude 要主動提醒。

## 用 GitHub issue 管理任務

本專案的主要目的是學習實作，每個任務都要走完以下流程：

1. **開 issue**：寫第 N 期計畫時，把每個任務各開成一個 issue，內容包括目標、為什麼這樣設計、驗收條件、**這個任務要學會的概念**。每期一個 milestone（例：「第 1 期：資料管線」）；label 用 `task`、`bug`、`learning`。
2. **實作**：開分支、TDD；PR 描述寫 `Closes #N`。
3. **學習回顧**（做完、合併前）：見下方「學習回顧」。
4. **回顧紀錄不公開**：不寫進 issue、PR 或本 repo 任何檔案。issue 只留任務本身與完成狀態。
   - 作答紀錄寫進私人 repo `AnnieeLiuu/learning-notes`（本機 `../learning-notes`，格式見其 README）。
   - 寫之前先 pull，寫完 commit 並 push。

只用在本專案；PickForMe 依它自己的 AGENTS.md。

## 學習回顧

每個任務完成後做學習回顧；題目形式、題數與紀錄格式見私人 repo `learning-notes` 的 README（本機 `../learning-notes/README.md`）。紀錄只寫進該私人 repo。

## 分支與合併

- **`main` 永遠保持能用**：測試全部通過，不放做到一半的東西。
- **開分支的時機**
  - 每一期一個分支：`phase1-housing-data`、`phase2-...`。
  - 期與期之間的獨立修正或小功能開短分支：`fix/<主題>`、`feat/<主題>`。
- **分支與 issue 的連結**
  - 單一 issue 的短分支，從 issue 建立就會自動連到 issue 側欄的 Development：`gh issue develop <N> --name fix/<主題> --checkout`。
  - 已存在的分支（例如每期的長分支）只能在網頁上連結：issue 側欄 Development 旁的齒輪 → 選分支。API（`createLinkedBranch`）只能建立新分支，無法連結已存在的分支。
  - 每期的長分支對應多個 issue：每個 commit 訊息帶 `(#N)`，issue 時間軸會顯示該 commit；PR 描述逐一寫 `Closes #N`（整期的每個 issue 都要列），合併時一起關閉。
- **可以直接改 `main`**：只改文件（README、CLAUDE.md、docs、錯字），不動程式。
- **合併回 `main` 的條件**
  1. 該分支的任務全部完成，`uv run pytest`、`uv run ruff check .`、`uv run ruff format --check .` 全部通過，CI 綠燈。
  2. 整個分支做過一次審查，而且開 PR 前跑過 `/code-review`（找 bug 與違反 CLAUDE.md 的地方）和 `/security-review`（機密外洩、注入等安全問題）。找到的問題逐條處理：修正（照 TDD，先寫能重現的測試），或在 PR 描述寫明不處理的理由。
  3. 在 GitHub 開 Pull Request，說明做了什麼、為什麼。
  4. **由使用者按合併**。Claude 不自己合併、不 force push `main`。
- **合併之後**：更新 CLAUDE.md「目前進度」，刪除已合併的分支（本機與遠端）。

## 多台電腦開發

- 開工前先 `git fetch` 並 pull 目前分支；本機落後遠端時，先同步再改東西。
- 離開前 commit 並 push，不留只存在本機的工作。
- push 被拒時，先看遠端多了什麼，不 force push、不直接蓋掉。
- clone 後要做：設定 commit 身分（見 CLAUDE.md）、`git config core.hooksPath .githooks`、重建 `.env`。

## 共用 LLM harness（平行工作線，2026-12-16 決定）

- 做一個共用的 LLM harness 套件，讓 PickForMe（`AnnieeLiuu/pickforme`）與本專案都建在它上面。
- 放在**獨立 repo**（不是 `bta.harness`），以免 PickForMe 依賴本專案。
- 做法是**從 PickForMe 既有程式抽出**（gateway／fallback、Langfuse tracing、eval runner；prompt／skill registry 只在本專案也會用到時才抽），不從零設計。
- 盤點文件在 PickForMe repo：`docs/plans/2026-12-16-harness-extraction-inventory.md`（§H 是決定，§0.1 是設計原則）。
- 第 1 期（資料管線）不呼叫 LLM，不受影響；harness 影響第 3 期（agent），在那之前要把本專案的設計文件改成依賴 harness 套件。
