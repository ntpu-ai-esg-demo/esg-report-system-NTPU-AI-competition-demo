# Multi-Agent 驅動之自動化 ESG 報告書生成與合規驗證系統

## 一、 背景與研究緣起 (Research Background & Motivation)
隨著全球永續發展議題升溫，臺灣金管會要求企業接軌 **IFRS S1/S2**，永續資訊揭露已從「選修」轉為「必修」。然而，企業在實務上面臨三大挑戰：
1. **數據孤島化**：資料散落於 PDF 財報、工廠 CSV、內控文件等異質來源，人工彙整極其耗時且易錯。
2. **專業門檻高**：IFRS 準則複雜，企業難以將硬核數據精準對應指標，且容易產生「漂綠」商譽風險。
3. **敘事風格難統一**：跨部門協作常導致報告書語氣不一，缺乏品牌一致性。

## 二、 系統目標
本計畫開發一套 **Agentic AI (代理式 AI)** 系統原型，實現「上傳即處理，生成即合規」的半自動化編製流程：
* **精準對齊**：解決長文件與異質資料間的指標定位難題。
* **語意優化**：透過 In-Context Learning (ICL) 產出符合國際準則且具企業專屬風格的文本。
* **合規防線**：利用多代理協作進行數據校對，達成每一句話皆可溯源（Source Traceability）。

## 三、 系統架構與核心技術
本系統採用 **Multi-Agent RAG 框架**，將複雜的撰寫任務拆解為專屬代理人協作：

### 1. 定位與擷取層 (Data Extraction Layer)
* **Page Locator & Extractor**：精準掃描長篇 PDF，將非結構化資料轉化為結構化 JSON 數據，解決「大海撈針」的定位痛點。

### 2. 多代理生成層 (Generation Layer)
* **Shadow Query Agent**：自動優化檢索語義，確保事實數據 (Facts) 的完整性。
* **Style-Aware Generation Agent**：利用 **ICL 技術**，支援「企業自定義範例」，讓 AI 學習特定的撰寫風格，產出兼具專業度與品牌語氣的內容。

### 3. 合規驗證層 (Compliance Layer)
* **Compliance Verification Agent**：結合規則引擎 (Rule Engine)，針對生成內容進行「邏輯檢查」與「幻覺過濾」，確保 100% 符合 IFRS 指標規範。

## 四、系統開發實作與技術規格 (Technical Implementation)
本系統已完成全端原型開發，採用現代化 Web 架構，確保系統的穩定性與可擴展性。

### 1. 專案目錄結構 (Project Structure)
採用模組化設計，將 API 邏輯、資料模型與 AI 代理功能清晰解耦，便於後續維護與橫向擴展：

```text
esg-report-system/
├── api/                # FastAPI 後端核心邏輯
│   ├── main.py         # 系統入口點、CORS 與 Lifespan 設定
│   ├── job_store.py    # 任務狀態管理中心 (In-memory state management)
│   ├── routers/        # 業務邏輯路由 (Pipeline 觸發、狀態輪詢、報告下載)
│   └── models/         # Pydantic 資料模型 (確保資料一致性與型別安全)
├── frontend/           # React + Vite 前端框架
│   ├── src/            # 核心組件 (UploadForm, ProgressView, ResultsView)
│   └── vite.config.js  # API 代理伺服器配置 (解決跨域串接)
├── input data/         # 原始上傳文件存放區 (PDF/CSV)
└── output/             # 生成之結構化 JSON 與 ZIP 成果存檔區
```

### 2. 關鍵技術說明 (Core Technical Features)
* **非同步任務流水線 (Async BackgroundTasks)**：由於 AI Agent 處理長文件需耗時數分鐘，系統採用 FastAPI 的 BackgroundTasks 機制。當用戶點擊生成後，後端會立刻回傳任務代碼並於背景啟動分析，確保網頁介面不卡死。

* **逐項指標進度追蹤 (Per-indicator Polling)**：不同於傳統 API 需等待完整結果，本系統實作了細粒度的進度更新。後台 Agent 每完成一項 IFRS 指標的撰寫，便會即時更新狀態，讓前端能以「逐項增長」的方式展示進度，極大提升用戶體感速度。

* **Pydantic 資料規範化**：透過 Pydantic Models 強制約束 AI 輸出的 JSON 格式，確保從數據擷取到合規驗證的過程中，欄位名稱與型別完全符合 pipeline_report.json 的規格，解決 LLM 輸出格式不穩定的問題。

## 五、 Demo 流程與技術實作 (Demo Workflow)
我們已實作完整的全端原型系統，展示以 **台積電 (TSMC)** 為案例的生成流程：
1.  **非同步流水線 (Async Pipeline)**：採用 FastAPI `BackgroundTasks` 技術，用戶上傳文件後即可獲得號碼牌，系統於背景執行耗時的 AI 分析。
2.  **即時進度輪詢 (Live Polling)**：前端 React 介面提供 **Per-indicator (逐項指標)** 的即時進度條，用戶可看著報告一段一段產生。
3.  **成果交付**：系統自動產出結構化 JSON 並提供完整包（包含 3 個 Agent 的原始輸出）的 ZIP 下載，供稽核人員比對。

系統可透過以下終端機指令執行：

Terminal 1 - backend
`cd /workspaces/esg-report-system-NTPU-AI-competition-demo
uvicorn api.main:app --host 0.0.0.0 --port 8000 --reload`

Terminal 2 - frontend
`cd /workspaces/esg-report-system-NTPU-AI-competition-demo/frontend
npm run dev`

## 六、 競爭分析 (Competitive Analysis)
| 比較項目 | 傳統顧問/人工 | 通用型 AI (ChatGPT) | 本計畫系統 (EcoSynthesize) |
| :--- | :--- | :--- | :--- |
| **處理效率** | 極低 (週/月) | 高 (分鐘) | **極高 (秒級/分鐘級)** |
| **數據溯源** | 困難 | 無 (易產生幻覺) | **強 (精準標註原始頁碼與來源)** |
| **專業風格** | 高成本達成 | 語氣生硬/通用 | **強 (支援 ICL 自定義風格)** |
| **合規校對** | 人力複核 | 無法進行規則檢核 | **強 (內建合規檢核代理)** |

##  七、 商業價值與可行性
* **低導入門檻**：採模組化 API 架構，企業不需改動既有 ERP 系統，僅需上傳原始文件即可啟動。
* **成本效益**：預計可降低 70% 以上的人力編製成本，並大幅減少揭露錯誤導致的法律與商譽風險。
* **技術成熟度**：已完成全端原型開發，並透過消融實驗證實 Multi-Agent 協作能有效降低 LLM 幻覺。

## 八、 團隊優勢 (Team Capabilities)
* **Agentic AI 實作力**：具備 FastAPI 非同步架構與多代理系統設計經驗，能穩定處理長文本任務。
* **風格遷移技術**：精通 ICL 與提示工程，能解決企業最在意的「機器人語氣」問題。

## 九、 未來展望
1.  **多模態處理 (VLM)**：預計導入視覺語言模型，自動辨識電費單、發票等掃描件或複雜表格。
2.  **橫向指標拓展**：延伸至 TNFD (自然相關財務揭露) 或特定產業（如金融、石化）的專屬模版。
3.  **資安地端化**：開發輕量化模型部署方案，滿足企業對 ESG 敏感數據的隱私保護需求。
