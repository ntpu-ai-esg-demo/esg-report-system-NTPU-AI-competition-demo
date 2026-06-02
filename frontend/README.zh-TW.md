> [English](README.md)

# ESG 報告系統 — 前端說明

React 19 + Vite 8 SPA，為國立臺北大學 AI 競賽 ESG 報告生成系統的前端應用。

## 技術棧

| 層級 | 技術 |
|---|---|
| UI 框架 | React 19 |
| 建置工具 | Vite 8（開發伺服器 port 5173）|
| 富文字編輯器 | TipTap v2（StarterKit + Underline + Link + TextAlign + Color + TextStyle + 自訂 ResizableImage）|
| 樣式 | 純 CSS — 自訂設計系統，無外部 UI 函式庫 |
| 字型 | Noto Sans TC（`@fontsource/noto-sans-tc`）|

## 快速開始

```bash
npm install
npm run dev        # 開發伺服器：http://localhost:5173（代理 /api → :8000）
npm run build      # 正式建置 → dist/
npm run preview    # 預覽正式建置
npm run lint       # ESLint 檢查
```

> 後端需在 port 8000 運行。後端設定請參閱根目錄 [README.zh-TW.md](../README.zh-TW.md)。

## 應用程式狀態機

```
upload（上傳）
  │  POST /api/pipeline/run
  ▼
running（生成中）        ← 每 3 秒輪詢 GET /api/pipeline/status/{id}
  │  status === 'agent2_completed'
  ▼
editing（確認編輯）      ← 使用者審閱／編輯 AI 生成段落
  │  POST /api/pipeline/{id}/run-compliance
  ▼
compliance_running（驗證中）← 輪詢同一狀態端點
  │  status === 'completed'
  ▼
results（結果）          ──（返回編輯）──▶ editing
  │  進入正式報告編輯器
  ▼
final_report（報告）     ← TipTap 富文字編輯器，PDF 匯出
  │  返回首頁 / 重新生成報告
  ▼
upload
```

任一階段遇到 API 錯誤皆可跳轉至 `error` 畫面。所有非上傳畫面均可透過步驟條或首頁按鈕返回。

## 元件說明

| 元件 | 說明 |
|---|---|
| `UploadForm` | PDF + CSV 上傳（均為選填，至少一種必填）、公司名稱/代號欄位、模型選擇器、指標勾選框（E1–E4、S1–S4、G1–G4）、各維度（E/S/G）選填範例段落輸入區 |
| `ProgressView` | 進度條、三個智能體狀態卡、Agent 2/3 記錄即時串流 |
| `EditingView` | 各指標段落文字框，含唯讀保護閘與覆蓋警告橫幅；觸發合規驗證按鈕 |
| `ResultsView` | 通過/失敗徽章、合規評分、各查核點明細 |
| `FinalReportView` | TipTap 富文字編輯器，預填 Agent 2 輸出；工具列；列印至 PDF 匯出 |

### FinalReportView 工具列

| 群組 | 功能 |
|---|---|
| 連結 | 插入/編輯超連結 |
| 文字格式 | **粗體** · *斜體* · 底線 · ~~刪除線~~ · 文字顏色 |
| 標題 | H1 · H2 · H3 |
| 清單 | 項目符號 · 編號 |
| 內容 | 引言 · 插入圖片（本機上傳；拖拉角落可縮放）|
| 對齊 | 下拉選單 → 靠左 / 置中 / 靠右 |
| 歷史 | 復原 · 重做 |

**PDF 匯出** — `window.print()` 搭配 `@media print` 樣式表，隱藏所有 UI 介面，僅輸出乾淨報告內容（不含合規元資料、SASB 代碼或系統 UI）。

## 設計系統

所有設計 token 以 CSS 自訂屬性定義在 `src/index.css`：

```
色彩     主色調青藍（#4A8B8C）· 大地沙土色系 · 暖米白背景
間距     4 px 基礎 — --space-1 (4 px) … --space-16 (64 px)
字型     Noto Sans TC；--text-2xs (10 px) … --text-4xl (48 px)
陰影     --shadow-xs / sm / md / lg / xl
圓角     --radius-sm (4 px) … --radius-full (9999 px)
層級     --z-base / sticky / modal / toast
```

全域共用類別：`.btn` / `.btn--primary` / `.btn--secondary` / `.btn--sm` / `.btn--lg` · `.section-card` · `.container`

`--header-height` 變數透過 JavaScript（`offsetHeight` 量測，掛載與視窗縮放時更新）動態設定，供 `FinalReportView` 的固定工具列使用。

## 專案結構

```
frontend/
├── public/
│   └── fonts/                    NotoSansTC-Regular/Bold .woff2（供 PDF 列印使用）
├── src/
│   ├── App.jsx                   6 狀態機 + API 處理器
│   ├── App.css                   App 外殼 — 頁首、步驟條、主區域、錯誤畫面
│   ├── index.css                 設計系統 token + 全域工具類別
│   ├── constants.js              中文標籤對應表（STATUS_LABELS 等）
│   └── components/
│       ├── UploadForm.jsx / .css
│       ├── ProgressView.jsx / .css
│       ├── EditingView.jsx / .css
│       ├── ResultsView.jsx / .css
│       └── FinalReportView.jsx / .css   TipTap 編輯器 + 列印匯出
├── index.html
├── vite.config.js                開發代理 /api → http://localhost:8000
└── package.json
```

## 主要相依套件

```json
"@tiptap/react"                    富文字編輯器框架
"@tiptap/starter-kit"              粗體、斜體、標題、清單、復原/重做…
"@tiptap/extension-underline"      底線標記
"@tiptap/extension-link"           超連結標記
"@tiptap/extension-text-align"     段落/標題對齊
"@tiptap/extension-text-style"     行內樣式包裝器（Color 必需）
"@tiptap/extension-color"          文字顏色（<span style="color:…">）
"@tiptap/extension-image"          圖片節點（擴充拖拉縮放）
"@fontsource/noto-sans-tc"         繁體中文字型（CJK 列印支援）
```

## API 整合

所有請求透過 Vite 代理（`/api → http://localhost:8000`）。主要流程：

| 動作 | 請求 |
|------|------|
| 啟動 Pipeline | `POST /api/pipeline/run`（multipart/form-data）|
| 輪詢進度 | `GET /api/pipeline/status/{job_id}` 每 3 秒 |
| 提交已編輯段落 | `POST /api/pipeline/{job_id}/run-compliance`（JSON）|
| 下載結果 | `GET /api/reports/{company_id}/download` |

完整端點規格請參閱 [API spec 中文版](../API%20spec.zh-TW.md)。

## 正式建置

正式環境中，React 應用以靜態檔案形式直接由 FastAPI 提供（`frontend/dist/` 掛載於 `/`）。所有 `/api/*` 請求直接由 FastAPI 處理，無需額外 CORS 設定。

```bash
npm run build
# → dist/ 會被複製進 Docker 映像檔並由 uvicorn 提供服務
```
