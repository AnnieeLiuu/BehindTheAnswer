# BehindTheAnswer（AI 推薦透明度觀察站）設計文件

> **已取代**：本文件（GEO 版）已停止，由 [2026-12-13 買房行情 chatbot 設計](2026-12-13-behindtheanswer-housing-design.md) 取代。保留作為專案轉向的歷史紀錄。

- 日期：2026-12-07
- 狀態：已取代（2026-12-13）
- 專案名稱：BehindTheAnswer（repo：AnnieeLiuu/BehindTheAnswer；Python 套件與 CLI：`bta`）

## 1. 意圖與動機

把「問 AI 搜尋時，AI 推薦誰、根據什麼來源、不同 AI 是否一致、隨時間怎麼變」做成一個任何人都能直接點開使用的網站，同時完整展示 AI 應用工程的做法。

- 概念來自公開的 GEO（生成式搜尋能見度）產業概念，程式、文件、資料全部從零自己做。
- 第一次來的人 30 秒內要看懂這是什麼、怎麼用。使用者是一般消費者，全站不出現 GEO 術語（不寫 Mention Rate、SOV，改寫「4 個 AI 裡有 3 個推薦」「被推薦次數排行」）。
- 技術重點：**主流框架（LangChain＋LangGraph＋LlamaIndex）、完整文件 RAG、LLM 判斷＋人工標註評估、網頁介面**。

## 2. 目標、非目標、反目標

**目標**
1. 預先準備的題庫（保養品、3C 兩類，每類約 15 題，台灣繁中），定期自動問 4 個 AI，保存原始回答與引用網頁。
2. LLM 從回答抽出「推薦了哪些品牌／產品、排第幾」，並把引用來源分類；兩者都有人工標註的評估資料與準確率報告。
3. Chatbot 以 RAG 回答「為什麼這個 AI 推薦 A」，附可點的出處；數字一律經工具從資料庫取得，LLM 不自己算。
4. 網頁介面：chatbot 為主，回答內嵌小圖表與來源卡片、附建議追問；另有一頁白話總覽。
5. 訪客打開就能用：不用註冊、不用自備 API key。

**非目標（這版不做）**
- 使用者即時輸入新題目讓系統當場去問（架構上預留，之後可升級成「提交題目、排進下一輪」）。
- 帳號、付費方案、多租戶、報告／PDF。
- 品牌方視角功能（只在 README 提一句「這份資料對品牌方也有用」）。

**反目標（做了也算失敗）**
- Chatbot 說的數字和總覽頁對不上。
- 採樣失敗或 AI Overview 沒出現的情況被當成「沒推薦」算進數字（缺資料一律留空／另計）。
- Chatbot 編造出處或引用知識庫裡沒有的網頁。
- 兩個框架邊界混亂，LlamaIndex 和 LangChain 各自做了同一件事。
- demo 被亂試打爆 API 費用。

## 3. 限制

- 語言：Python 3.12（後端、管線、AI）；前端只做兩頁，React＋TypeScript。
- 成本：以低成本為前提。2 類 × 約 15 題 × 4 平台 × 每週一次 ≈ 每月 480 次採樣。SerpApi 價格開工前要查最新方案；預算不夠時先只做 ChatGPT＋Gemini。
- 公開 demo 的 `/chat` 要限流（每 IP 每天上限，預設 20 次）。
- 程式碼公開在 GitHub（AnnieeLiuu/BehindTheAnswer）。

## 4. 做法比較（已選定）

| 做法 | 內容 | 取捨 | 結果 |
|---|---|---|---|
| 1 | 全 Python，Streamlit 前端 | 最快；外觀像 demo | 不選 |
| 2 | FastAPI＋輕量網頁前端，AI 核心自己寫 | 最能講底層；但這次想練主流框架與兩者的取捨 | 不選 |
| **3** | **FastAPI＋輕量網頁前端＋框架** | 補上「會用主流框架、能講框架與自刻的取捨」；要守住框架邊界 | **選定** |

框架分工（作者決定）：
- **LangGraph／LangChain**：agent 流程、對話、所有 LLM 呼叫（含判斷）。
- **LlamaIndex**：只負責「建索引＋檢索」，對外只露出一個檢索函式，包成 LangGraph 的一個工具。之後要換掉只動一處。

## 5. 系統設計

### 5.1 資料流

```text
data/questions.yaml（題庫）
   ↓ 每週 GitHub Actions 排程
Collector（4 平台）→ answers（原始回答 jsonb，只增不改）＋ citations
   ↓
Page Fetcher → pages（被引用網頁內文，同網址 7 天內只抓一次）
   ↓
Judge（LangChain 結構化輸出）→ recommendations、source_labels（記模型與 prompt 版本）
   ↓
Indexer（LlamaIndex）→ 切塊＋嵌入 → pgvector；BM25（jieba 斷詞）
   ↓
Metrics（純 Python，確定性）←── API ──→ 網頁總覽頁
                                   ↑
                    Chat agent（LangGraph）工具：查數字、查原文
```

### 5.2 平台與採樣

| 平台代號 | 來源 |
|---|---|
| `chatgpt` | OpenAI Responses API＋web search 工具 |
| `gemini` | Gemini API＋Google Search grounding（引用網址是轉址，要還原） |
| `google_ai_overview` | SerpApi（AI Overview 不一定出現，未出現記為 `not_shown`，不是失敗） |
| `google_ai_mode` | SerpApi |

- 每一輪（round）＝每題 × 每平台各問一次。
- 外部呼叫最多重試 3 次；失敗記 `failed`，不進分母、不算成「沒推薦」。
- 同一輪重跑只補缺的組合，不重複。
- 某平台沒有 API key 時跳過該平台並清楚記錄，其他平台照跑。
- 網址正規化：還原轉址、去掉 `utm_*` 等追蹤參數、去掉 fragment，同一網址只存一份。

### 5.3 LLM 判斷

1. **推薦抽取**（每則回答）：輸出被推薦的品牌與產品、是否是推薦清單、排第幾、原文證據。統計以**品牌**為主要單位（較穩定），產品為次要。
2. **來源分類**（每個引用網頁）：專業評測／品牌官網／電商／論壇社群／新聞媒體／疑似業配／其他。
3. 輸出統一為 `{label, reason, evidence}`，每筆記錄模型名稱與 prompt 版本；prompt 存在 repo，改動要重跑評估。

### 5.4 指標（純 Python，不用 LLM）

- **推薦率**：某品牌在一題中，被幾個「有成功回答」的平台推薦（例：3/4）。
- **AI 一致度**：各平台推薦品牌集合的重疊程度，與第一名是否相同。
- **來源類型分布**：一題（或一個平台）引用來源的類型比例。
- **趨勢**：跨輪次變化；缺資料的輪次留空，不畫成 0。
- 總覽頁、API、chatbot 都呼叫同一份 Metrics 函式。

### 5.5 RAG 與 Chatbot

- 知識庫：原始回答＋被引用網頁內文。
- 檢索：pgvector 向量檢索＋BM25（jieba 斷詞，自訂 LlamaIndex retriever），用 reciprocal rank fusion 合併。Postgres 內建全文檢索不會斷中文，所以不用它。
- Agent 工具（LangGraph）：列題目、查某題總覽、比較平台、檢索原文（LlamaIndex）。
- 回答格式：文字＋（可選）圖表資料＋來源卡片＋2～3 個建議追問；串流回傳（SSE）。
- 範圍外的問題要說明不知道，不編造。

### 5.6 評估

| 對象 | 標註資料 | 指標 |
|---|---|---|
| 推薦抽取 | 約 60 則回答，人工標註品牌與排名 | 品牌 precision／recall／F1、排名正確率 |
| 來源分類 | 約 100 個引用網頁 | 準確率、混淆矩陣 |
| 檢索 | 約 20 題，標註應該找到的網頁 | hit@k、MRR |
| Chatbot | 約 20 題 | 數字與 Metrics 一致 100%、工具選擇正確率、範圍外拒答 |

標註由作者人工完成（提供標註用的小工具）。報告輸出到 `docs/eval_report.md`。可加一個對照實驗：自訂混合檢索 vs LlamaIndex 預設檢索。

### 5.7 介面

- 首頁：題目類別卡片（保養品、3C）＋熱門題目＋聊天框。
- 聊天：回答內嵌小圖表（Recharts）、來源卡片（標題、網域、來源類型、哪個 AI 引用）、建議追問。
- 總覽頁（每題）：推薦排行、AI 一致度、來源類型分布、趨勢；全部白話。

## 6. 技術選擇（實作者可依最新文件微調）

- 後端：FastAPI；套件管理 uv；測試 pytest；lint ruff。
- 資料庫：PostgreSQL＋pgvector（Neon 免費方案：`main` 分支放正式資料、`dev` 開發、`test` 跑測試；CI 用 GitHub Actions 的 Postgres 容器）。原始回答直接存 `jsonb`，資料量小，不另外用物件儲存。
- 網頁抓取：httpx＋trafilatura 抽正文。
- LLM：判斷與 agent 預設 Gemini Flash 系列（成本低），嵌入預設 OpenAI `text-embedding-3-small`；模型寫在 `config/models.yaml`，可換。
- 排程：GitHub Actions 每週一次。
- 部署：後端 Cloud Run，前端 Cloudflare Pages。
- 可觀測：LangSmith 或 Langfuse 二選一，放在後期，非必要。

## 7. 分期（每期一份開發計畫）

| 期 | 內容 | 完成時能展示 |
|---|---|---|
| 1 | 專案骨架、資料庫、4 平台採樣、網頁抓取、每週排程 | 資料自動累積 |
| 2 | LLM 判斷、Metrics、標註工具與評估報告 | 準確率報告 |
| 3 | LlamaIndex 索引與混合檢索、LangGraph agent、FastAPI `/chat` 串流與總覽 API | 用 API 就能問答 |
| 4 | React 前端、限流、部署、README 作品說明 | 可點開的 demo |

## 8. 留給實作者的決定

- 各 SDK 的確切呼叫方式（開工時用 Context7 查最新文件）。
- 切塊大小、top-k、RRF 參數（以檢索評估調整）。
- 前端視覺細節（第 4 期再一起看 mockup）。

## 9. 待作者確認

- ~~專案名稱~~（已定：BehindTheAnswer）
- 每月 API 預算上限，決定是否一開始就做 4 個平台。
- 題目清單：第 1 期先由實作者擬一版 30 題，作者再修改。
