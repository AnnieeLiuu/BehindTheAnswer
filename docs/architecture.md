# 系統架構

給開發與面試準備對照用。依據：設計文件 `docs/superpowers/specs/2026-12-13-behindtheanswer-housing-design.md`。
每期結束時更新「完成狀態」。✅ 已完成　🔨 進行中　⏳ 尚未開始

## 1. 全貌：四層

```mermaid
flowchart TB
    subgraph L1["① 資料層（第 1 期）：把政府資料變成乾淨、可追溯的資料庫"]
        MOI["內政部實價登錄<br/>季資料 CSV"] --> RAW["冷層匯入<br/>bta.raw_ingest ⏳"]
        RAW --> COLD[("冷層 GCS<br/>原始 Parquet，只增不改<br/>bta.cold_store ✅")]
        COLD --> CLEAN["清理<br/>bta.cleaning ✅ units／⏳ rules<br/>規則在 YAML、有版本"]
        CLEAN --> HOT[("熱層 Neon Postgres<br/>transactions／exclusions<br/>bta.db ⏳")]
        HOT --> ADDR["地址 → 路段 key<br/>bta.geo.address ⏳"]
        ADDR --> GEO["地理編碼<br/>Nominatim＋永久快取 ⏳"]
        TDX["TDX 捷運站點與站序 ⏳"] --> NEAR["最近捷運站 ⏳"]
        GEO --> NEAR
        NEAR --> HOT
    end

    subgraph L2["② 工具層（第 2 期）：確定性計算，數字保證正確，不用 LLM"]
        T1["find_comparables<br/>這間開價合理嗎"]
        T2["affordable_areas<br/>預算能買哪"]
        T3["area_stats<br/>區域行情"]
    end

    subgraph L3["③ Agent 層（第 3 期）：聽懂問題、選工具、寫回答"]
        AG["LangGraph agent<br/>追問缺少的資訊 → 選工具 → 自我檢查數字"]
        RAG["文件 RAG<br/>名詞與規則（LlamaIndex）"]
        SQL["受限 text-to-SQL<br/>唯讀、只能 SELECT、只查檢視表"]
        HARNESS["共用 LLM harness<br/>gateway・tracing・eval（從 PickForMe 抽出）"]
    end

    subgraph L4["④ 介面層（第 4 期）"]
        UI["React 網頁<br/>回答＋圖表＋「背後的計算」"]
        API["FastAPI /chat（SSE 串流）<br/>Cloud Run、限流"]
    end

    HOT --> T1 & T2 & T3
    HOT --> SQL
    T1 & T2 & T3 --> AG
    RAG --> AG
    SQL --> AG
    HARNESS -.-> AG
    AG --> API --> UI
    EVAL["評估（第 3 期）<br/>工具選擇正確率、數字一致率<br/>工具 vs 純 text-to-SQL 對照實驗"] -.-> AG
```

**一句話**：資料層把髒資料變成可信的資料庫；工具層用確定性程式算數字；agent 只負責「聽懂問題、選對工具、把結果講清楚」，**數字永遠來自工具，不由 LLM 產生**。

## 2. 一個問題從頭到尾：「這間開價合理嗎？」

```mermaid
sequenceDiagram
    actor U as 使用者
    participant UI as React
    participant API as FastAPI /chat
    participant AG as LangGraph agent
    participant LLM as LLM（經 harness gateway）
    participant T as find_comparables
    participant DB as Neon

    U->>UI: 「信義區 30 坪、屋齡 20 年，開價 2,400 萬合理嗎？」
    UI->>API: POST /chat
    API->>AG: 問題＋對話紀錄
    AG->>LLM: 判斷意圖、抽出參數
    LLM-->>AG: 工具 find_comparables，缺「開價含不含車位」
    AG-->>U: 追問：開價含車位嗎？
    U->>AG: 不含
    AG->>T: 地點、坪數、屋齡、開價
    T->>DB: 找附近、屋齡 ±5 年、坪數 ±30%、近 2 年的成交
    DB-->>T: 14 筆相似成交
    T-->>AG: 中位數、四分位、落點「偏貴 10%」、樣本數、放寬了哪些條件
    AG->>LLM: 用工具結果寫白話回答
    LLM-->>AG: 回答草稿
    AG->>AG: 自我檢查：回答裡每個數字都對得上工具輸出
    AG-->>API: 回答＋「背後的計算」（條件、排除原因、14 筆成交）
    API-->>UI: SSE 串流
    UI-->>U: 結論＋圖表＋可展開的計算過程
```

## 3. 每一塊為什麼需要

| 元件 | 為什麼需要 | 拿掉會怎樣 |
|---|---|---|
| 冷層（GCS） | 原始資料只增不改，規則改了可以整批重建；每個數字可追回原文 | 改規則要重新下載，政府資料可能已修正或下架；答案無法追溯 |
| 清理規則（YAML＋版本） | 實價登錄陷阱多（車位、親友交易、預售屋）；排除要有原因 | 數字看起來合理但錯了（設計文件的反目標） |
| 熱層（Neon） | 快速查詢清理後的資料；免費容量有限，只放需要的 | 每次查詢都要掃原始檔，太慢 |
| 地址 key＋地理編碼快取 | 「附近」需要座標；先去重，呼叫次數從幾十萬降到一兩萬 | 無法算距離；Nominatim 每秒 1 次，不去重要跑好幾天 |
| 確定性工具 | 核心題型的數字保證正確、可測試 | 交給 LLM 寫 SQL，容易算出看似合理的錯數字 |
| text-to-SQL 備援 | 核心工具以外的問題也能回答（標示為「探索性」） | 只能回答三種題型 |
| 文件 RAG | 名詞與規則（公設比、房地合一稅）要有官方出處 | LLM 憑記憶回答，可能過時或編造 |
| Agent 自我檢查 | 確保回答裡的數字都來自工具 | LLM 在改寫時可能抄錯或編出數字 |
| 共用 harness | 模型路由與 fallback、tracing、eval 與 PickForMe 共用 | 每個專案各寫一套，品質與成本無法統一觀察 |
| 評估 | 換 prompt、換模型時要有數字依據；對照實驗是作品集的主要故事 | 只能憑感覺判斷改了是變好還是變壞 |

## 4. 目前在哪裡

第 1 期（資料層）：Task 0–4 ✅，接下來是地址 key（Task 5）、清理規則（Task 6）、資料庫（Task 7）。
