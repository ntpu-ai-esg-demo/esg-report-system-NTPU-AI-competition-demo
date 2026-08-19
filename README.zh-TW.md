> [English](README.md)

# Multi-Agent 驅動之 ESG 報告生成與合規驗證系統

全端系統，自動化撰寫並驗證企業 ESG 永續報告書。輸入公司年報 PDF 與 ESG 數據 CSV，系統自動產出符合 IFRS 規範的段落、執行規則型合規稽核，並提供瀏覽器內嵌的編輯與 PDF 匯出功能。

Demo video: https://youtu.be/QBRo-tYjudw?si=dY7jPoMCba0cq4TD

---

## 背景與動機

金管會已強制要求上市公司導入 **IFRS S1/S2** 永續揭露標準。傳統報告書作業面臨三大痛點：

| 痛點 | 說明 |
|---|---|
| **資料碎片化** | ESG 數據分散在 PDF 報告、工廠 CSV、內部文件，手動彙整耗時且易出錯 |
| **撰寫不一致** | 跨部門撰寫導致語調不統一，難以將硬數字轉化為合規的定性描述 |
| **合規門檻高** | IFRS 標準複雜，誤解即有漂綠法律風險與商譽損失 |

---

## 系統架構

系統採用**三階段多智能體 RAG Pipeline**，將報告撰寫工作分解為專責模組：

```
 輸入              核心智能體模組                                    輸出
───────  ──────────────────────────────────────────────────  ──────────
PDF 報告  ┌─ Agent 1：資料擷取 ──────────────────────────────┐
CSV 數據  │  頁面定位器  → 將 12 項 IFRS 指標對應至 PDF 頁碼  │  結構化
（任一或  │  內容萃取器  → 抽取定量(L1)與定性(L2)欄位        │  JSON 事實
  兩者）  └────────────────────────┬─────────────────────────┘
                                   │
風格知識庫 ┌─ Agent 2：報告生成 ───▼─────────────────────────┐  報告草稿
（Gemini  │  去識別化 → 移除使用者提供範例段落的公司資訊      │  （250–350字
 嵌入）   │  影子查詢 → 語意描述公司 ESG 輪廓               │   繁體中文）
          │  風格檢索 → 餘弦相似度搜尋風格知識庫             │
          │  生成智能體 → Claude 撰寫段落                   │
          └────────────────────────┬─────────────────────────┘
                                   │
IFRS      ┌─ Agent 3：合規驗證 ───▼─────────────────────────┐  合規報告
查核表    │  語意萃取器 → Claude 解析輸出段落                │  （逐項
          │  邏輯驗證器 → 規則引擎三維度檢核：               │   通過/失敗）
          │    [T] 完整性 · [G] 準確性 · [H] 幻覺           │
          └──────────────────────────────────────────────────┘
```

### 各智能體說明

**Agent 1 — 資料擷取**
- `stage1_page_locator.py` — 每批 25 頁批次送入 LLM，將 12 項 IFRS 指標（E1–E4、S1–S4、G1–G4）對應至 PDF 頁碼，支援斷點續傳。
- `stage2_content_extractor.py` — 讀取對應頁面，依 `demo_field_specs.json` 萃取各指標的定量（Layer 1）與定性（Layer 2）欄位。
- `pipeline/csv_processor.py` — 解析台灣證交所 ESG 數據格式，產出 `fact_db`（供 Agent 2）與 `compliance_facts`（Agent 3 基準值）。
- PDF 與 CSV 均為選填，但至少需上傳其中一種。若僅上傳 PDF，則以 Layer 1 抽取值補充 `fact_db`。

**Agent 2 — 報告生成**
- `DeidentificationAgent` — 若使用者提供範例段落（按 E/S/G 維度），先去除公司識別資訊，作為安全的 one-shot 風格模板。
- `ShadowQueryAgent` — 將原始數值轉為 1–2 句語意描述，呈現公司 ESG 輪廓。
- `StyleRetriever` — 以 Gemini `gemini-embedding-2`（免費額度）嵌入影子查詢，餘弦搜尋預建風格知識庫。
- `GenerationAgent` — 以「事實 + 風格模板 + SASB 導引」提示 Claude Sonnet，生成 250–350 字繁體中文段落。

**Agent 3 — 合規驗證**
- `SemanticExtractor` — Claude 將生成段落重新解析為結構化欄位。
- `LogicVerifier` — Python 規則引擎三維度比對基準值：
  - **[T] 完整性** — 必填欄位、正確單位與引用
  - **[G] 準確性** — 數值與原始資料的誤差在容忍範圍內
  - **[H] 幻覺** — 未引入未授權的指標

---

## 支援指標

API 支援全部 12 項指標，使用者自行選擇；CLI 預設執行 E1/E2/E3。

| 代號 | 標準代碼 | 中文主題 |
|------|----------|----------|
| E1 | TC-SC-110a.1 / TC-SC-110a.2 | 溫室氣體排放 |
| E2 | TC-SC-130a.1 | 能源管理 |
| E3 | TC-SC-140a.1 | 水資源管理 |
| E4 | TC-SC-150a.1 | 廢棄物管理 |
| S1 | TC-SC-320a.1 | 職業健康安全 |
| S2 | TC-SC-330a.1 | 人才培育留任 |
| S3 | GRI-405-1 | 多元平等共融 |
| S4 | TC-SC-430a.1 | 供應鏈勞動標準 |
| G1 | GRI-405-1b | 董事會多元性 |
| G2 | GRI-205-3 | 商業道德反貪腐 |
| G3 | TCFD-Scenario | 風險管理與氣候情境 |
| G4 | GRI-418-1 | 資訊安全與隱私保護 |

---

## 快速開始

### 環境需求

- Python 3.10+
- Node.js 18+
- **Anthropic** API 金鑰（Claude）
- **Google** API 金鑰（Gemini 嵌入，免費額度）

### 1. 環境設定

```bash
# 複製專案
git clone <repo-url>
cd esg-report-system-NTPU-AI-competition-demo

# 建立 .env（專案根目錄）
cp .env.example .env
# 填入 ANTHROPIC_API_KEY 與 GOOGLE_API_KEY
```

`.env` 範例：
```
ANTHROPIC_API_KEY=sk-ant-...
GOOGLE_API_KEY=AIza...
```

### 2. 後端啟動

```bash
# 安裝 Python 套件
pip install -r requirements.txt

# 啟動 FastAPI 伺服器（port 8000，自動重載）
uvicorn api.main:app --host 0.0.0.0 --port 8000 --reload
```

### 3. 前端啟動

```bash
cd frontend
npm install
npm run dev     # 開發伺服器：http://localhost:5173
```

開啟 **http://localhost:5173** — 前端將所有 `/api/*` 請求代理至後端。

---

## 使用流程

```
① 上傳       上傳公司 PDF 年報和/或 ESG CSV，填入公司名稱/代號，
              選擇模型與目標指標（E1–E4、S1–S4、G1–G4 任選），
              可選擇性貼入各維度（E/S/G）自提範例段落以進行風格仿寫。

② 生成中      系統依序執行 Agent 1（PDF 擷取 + CSV 解析）→
              Agent 2（段落生成），顯示即時進度條與各指標狀態卡。

③ 確認編輯    逐篇審閱 AI 生成的段落，可直接在頁面內編輯。
              覆蓋原始輸出前系統會顯示警告。

④ 合規驗證    觸發 Agent 3 對當前（可能已編輯）段落進行合規驗證。

⑤ 驗證結果    查看各指標的通過/失敗徽章、合規評分與明細。
              「返回編輯」可重複修改並再次驗證。

⑥ 正式報告    進入富文字編輯器：預填公司標題與各主題段落。
              可自由編輯（粗體、斜體、底線、刪除線、標題、清單、
              對齊、文字顏色、圖片含拖拉縮放、引言、連結、復原/重做）。
              點選「匯出 PDF」輸出乾淨的報告，不含系統介面元素。
```

---

## API 端點摘要

| 方法 | 路徑 | 說明 |
|---|---|---|
| `GET` | `/api/health` | 健康檢查 |
| `POST` | `/api/pipeline/run` | 上傳檔案、選擇指標、啟動 Pipeline（回傳 `job_id`）|
| `GET` | `/api/pipeline/status/{job_id}` | 輪詢工作狀態與部分結果（建議每 3 秒一次）|
| `POST` | `/api/pipeline/{job_id}/run-compliance` | 以（已編輯）段落觸發 Agent 3 |
| `GET` | `/api/pipeline/jobs` | 列出近期工作 |
| `GET` | `/api/reports/{company_id}` | 取得完整 `pipeline_report.json` |
| `GET` | `/api/reports/{company_id}/download` | 下載 ZIP（4 個 JSON 輸出檔）|

完整規格：[API spec 中文版](API%20spec.zh-TW.md)

---

## 專案結構

```
├── api/                          FastAPI 後端
│   ├── main.py                   App 工廠、CORS、靜態檔案掛載
│   ├── job_store.py              記憶體工作狀態、單工作並發閘
│   ├── models/                   Pydantic schema（job、report）
│   └── routers/                  pipeline.py、reports.py
│
├── pipeline/
│   ├── main.py                   CLI 進入點；INDICATOR_META + DEMO_INDICATORS
│   └── csv_processor.py          台灣證交所 ESG CSV 解析器
│
├── Agent1/                       PDF 頁面定位 + 內容萃取
│   ├── stage1_page_locator.py
│   ├── stage2_content_extractor.py
│   └── demo_field_specs.json     全 12 指標欄位定義
│
├── Agent2/ESG_Report_Agent/      模組化 RAG 生成 Pipeline
│   └── src/
│       ├── pipeline.py           主協調器
│       ├── deidentification_agent.py  去除範例段落的公司識別資訊
│       ├── shadow_query_agent.py
│       ├── style_retriever.py    Gemini gemini-embedding-2 + 餘弦搜尋
│       └── generation_agent.py   Claude Sonnet 段落生成
│
├── Agent3/                       SASB 合規驗證
│   ├── compliance_agent.py
│   └── compliance_checklist.json 全 12 指標規則
│
├── style_kb/                     預計算 Gemini 嵌入知識庫
│   └── style_kb_2026.04.07.json
│
├── frontend/                     React 19 + Vite 8 SPA
│   └── src/
│       ├── App.jsx               6 狀態機（上傳→生成中→確認→驗證中→結果→報告）
│       ├── index.css             設計系統（CSS 自訂屬性）
│       └── components/
│           ├── UploadForm.jsx    檔案上傳、公司欄位、指標選擇、範例段落輸入
│           ├── ProgressView.jsx  即時進度條 + 智能體狀態卡
│           ├── EditingView.jsx   段落審閱與行內編輯
│           ├── ResultsView.jsx   合規徽章與評分摘要
│           └── FinalReportView.jsx  TipTap 富文字編輯器 + PDF 匯出
│
├── Dockerfile                    兩階段建置（Node → Python）
├── render.yaml                   Render.com 部署設定
├── .env.example                  必要環境變數範本
└── CLAUDE.md                     Claude Code 開發指引
```

---

## 部署（Render.com）

系統打包為單一服務 — FastAPI 同時提供 API 與 React 前端靜態檔案。

```bash
# 本地 Docker 測試
docker build -t esg-report-system .
docker run -p 8000:8000 --env-file .env esg-report-system
# → http://localhost:8000
```

部署至 **Render.com**：
1. 推送至 GitHub
2. 建立新 **Web Service**，連接 repo — Render 自動偵測 `render.yaml`
3. 在 Render **Environment** 頁籤設定 `ANTHROPIC_API_KEY` 與 `GOOGLE_API_KEY`
4. 部署

---

## 環境變數

| 變數 | 必填 | 用途 |
|---|---|---|
| `ANTHROPIC_API_KEY` | 是 | Claude — Agent 1 頁面定位、Agent 2 段落生成、Agent 3 合規解析 |
| `GOOGLE_API_KEY` | 是 | Gemini `gemini-embedding-2` — Agent 2 風格檢索（免費額度）|
| `CORS_ORIGINS` | 否 | 正式環境額外允許的來源，以逗號分隔 |

---

## 競爭定位

| 維度 | 傳統顧問 | 泛用 AI（ChatGPT）| ESG 數據平台 | **本系統** |
|---|---|---|---|---|
| 處理速度 | 極慢 | 快 | 中 | **全自動化** |
| 資料可追溯性 | 困難 | 無（易幻覺）| 部分 | **每句皆可溯源** |
| 撰寫風格 | 高成本 | 通用語調 | 無生成 | **客製 ICL 風格匹配 + one-shot** |
| 合規驗證 | 人工審查 | 無規則檢核 | 範本填寫 | **內建三維度規則引擎** |
| 報告編輯 | 外部工具 | 複製貼上 | 無 | **整合富文字編輯器 + PDF 匯出** |

---

## 未來規劃

1. **多模態文件處理（VLM）** — 自動辨識掃描版帳單、發票與複雜表格
2. **指標擴充** — TNFD（自然相關）與社會指標；金融業、石化業的產業特定邏輯
3. **地端私有部署** — 針對 ESG 資料安全需求的企業，提供輕量本地模型選項

---
## 版權聲明
本專案採用 **No License (保留所有權利)**。原始碼僅供線上檢視與技術交流，**嚴禁任何形式的複製、修改、重製或商業行為**。詳細條款請參閱 [LICENSE](./LICENSE) 檔案。

