> [English](API%20spec.md)

# API 規格說明 — ESG 報告系統

Base URL（開發環境）：`http://localhost:8000`  
前端開發伺服器：`http://localhost:5173`（`/api/*` 代理至 `:8000`）

---

## 概覽

### 工作狀態機

```
queued（佇列中）
  → agent1_stage1_running   （PDF 頁面定位）
  → agent1_stage2_running   （各指標內容萃取）
  → agent2_running          （去識別化 + 各指標段落生成）
  → agent2_completed        ← 前端切換至「確認編輯」畫面
       ↓  POST /api/pipeline/{job_id}/run-compliance
  → agent3_running          （各指標合規驗證）
  → completed（完成）
  ↘ failed（失敗，任一階段均可觸發）

  使用者可返回編輯並重新提交：
  completed → agent3_running → completed
```

### 進度百分比對應

| 狀態 | `progress_pct` |
|------|----------------|
| `queued` | 0 |
| `agent1_stage1_running` | 5 |
| `agent1_stage2_running` | 15 |
| Agent2 去識別化 | 38 |
| `agent2_running` — 第 k 項，共 N 項 | 40 + (k−1)/N × 30 → 40–70 |
| `agent2_completed` | 70 |
| `agent3_running` — 第 k 項，共 N 項 | 70 + (k−1)/N × 25 → 70–95 |
| `completed` | 100 |

---

## 端點說明

### GET /api/health

健康檢查。

```json
{ "status": "ok" }
```

---

### POST /api/pipeline/run

啟動新的 Pipeline 工作。接受 `multipart/form-data`。

**PDF 與 CSV 均為選填，但至少須上傳其中一種。**

| 欄位 | 類型 | 必填 | 預設值 | 說明 |
|------|------|------|--------|------|
| `pdf_file` | 檔案 | 否\* | — | 須為 `.pdf` 副檔名 |
| `csv_file` | 檔案 | 否\* | — | 須為 `.csv` 或 `.xlsx` 副檔名 |
| `company_id` | 字串 | 是 | — | 輸出檔案的識別鍵值 |
| `company_name` | 字串 | 是 | — | 傳入各智能體的公司名稱 |
| `model` | 字串 | 否 | `claude-sonnet-4-6` | Agent 1 + Agent 2 使用的 Claude 模型 ID |
| `indicators` | 字串（JSON 陣列）| 否 | `["E1","E2","E3"]` | E1–E4、S1–S4、G1–G4 的任意子集 |
| `example_e` | 字串 | 否 | — | 使用者提供的環境面（E）範例中文段落（one-shot 風格）|
| `example_s` | 字串 | 否 | — | 使用者提供的社會面（S）範例中文段落 |
| `example_g` | 字串 | 否 | — | 使用者提供的治理面（G）範例中文段落 |

\* `pdf_file` 與 `csv_file` 至少須提供一個。

**執行流程：**
1. 驗證副檔名與指標清單。
2. 若已有工作執行中，回傳 `409`。
3. 清空 `input data/`、`output/` 與 Agent1 階段快取。
4. 將上傳檔案存至 `input data/{job_id}_input.pdf` / `…_input.csv`。
5. 以背景任務排程 `run_pipeline_job`。
6. 回傳 `202`。

**回應 202：**
```json
{
  "job_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "queued",
  "message": "Pipeline started. Poll /api/pipeline/status/{job_id} for progress."
}
```

**錯誤：** `400` 不支援的副檔名 / 空指標清單 / 無效 JSON，`409` 已有工作執行中。

---

### GET /api/pipeline/status/{job_id}

輪詢當前工作狀態與目前為止累積的所有部分結果。建議每 3 秒呼叫一次。

**回應 200：**
```json
{
  "job_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "agent2_running",
  "current_stage": "Agent2: Generating E1 (TC-SC-110a.1) [1/4]",
  "progress_pct": 48,
  "stages": {
    "agent1": { "status": "done",    "duration_seconds": 94.1 },
    "agent2": { "status": "running", "duration_seconds": null },
    "agent3": { "status": "pending", "duration_seconds": null }
  },
  "agent1_result": {
    "page_locations": { "E1": [112, 113, 266], "E2": [88], "E3": [95] },
    "compliance_facts": {
      "TC-SC-110a.1": { "scope1": 1819396.29, "unit": "t-CO2e" }
    }
  },
  "agent2_records": [
    {
      "indicator": "E1",
      "metric_code": "TC-SC-110a.1",
      "topic": "溫室氣體排放",
      "company": "台積電",
      "source_file": "2024年永續報告書(中)台積電2330.pdf",
      "generated_text": "...",
      "ground_truth_facts": {},
      "shadow_query": "...",
      "retrieved_style_source": "...",
      "retrieved_style_text": "..."
    }
  ],
  "agent3_records": [],
  "error": null,
  "company_id": "TSMC",
  "completed_at": null
}
```

**`stages[*].status` 可能值：** `"pending"` | `"running"` | `"done"` | `"error"`

**前端關鍵狀態轉換：**
- `status == "agent2_completed"` → `agent2_records` 已全數填入；切換至「確認編輯」畫面。
- `status == "completed"` → 所有記錄填入完畢；切換至「結果」畫面。
- `status == "failed"` → `error` 欄位包含例外訊息。

**錯誤：** `404` 未知 `job_id`。

---

### POST /api/pipeline/{job_id}/run-compliance

提交（可能已編輯的）Agent 2 記錄並啟動 Agent 3。  
當 `status` 為 `"agent2_completed"` 或 `"completed"`（允許重複驗證）時可呼叫。

**請求體** `application/json`：
```json
{
  "records": [
    { "metric_code": "TC-SC-110a.1", "generated_text": "已編輯的段落..." },
    { "metric_code": "TC-SC-110a.2", "generated_text": "..." }
  ]
}
```

每筆記錄須包含 `metric_code` 與 `generated_text`。伺服器以 `metric_code` 為鍵，將編輯後的內容合併進儲存的 `agent2_records`，其他欄位（indicator、topic、shadow_query 等）保持不變。

**執行流程：**
1. 驗證工作存在且處於可編輯狀態。
2. 將 `generated_text` 的修改套用至儲存的 `agent2_records`。
3. 同步更新 `output/agent2_output.json`。
4. 清空 `agent3_records`，重置 `stages.agent3` 為 pending 狀態。
5. 設定 `status = "agent3_running"`、`progress_pct = 70`。
6. 以背景任務排程 `run_agent3_job`。

**回應 202：**
```json
{ "job_id": "...", "status": "agent3_running" }
```

**錯誤：** `404` 未知工作，`409` 工作不在可編輯狀態，`500` Agent1 輸出遺失。

---

### GET /api/pipeline/jobs

回傳最近 10 筆工作記錄。

```json
{ "jobs": [ { "job_id": "...", "status": "completed", "company_id": "TSMC", ... } ] }
```

---

### GET /api/reports/{company_id}

讀取並回傳 `output/pipeline_report.json`。不分大小寫驗證 `meta.company_id` 是否吻合。

**錯誤：** `404` 檔案不存在，`500` 檔案格式錯誤。

---

### GET /api/reports/{company_id}/download

回傳包含四個輸出檔案的 ZIP 壓縮包：
- `agent1_output.json`
- `agent2_output.json`
- `agent3_output.json`
- `pipeline_report.json`

以 `zipfile` + `io.BytesIO` 在記憶體中建立，透過 `StreamingResponse` 傳回。

```
Content-Type: application/zip
Content-Disposition: attachment; filename="{company_id}_esg_report.zip"
```

**錯誤：** `404` 若 `output/pipeline_report.json` 不存在。

---

## Pydantic Schema

### `api/models/job.py`

```
StageDetail         { status: str, duration_seconds: float | None }
Agent1Result        { page_locations: dict[str, list[int]], compliance_facts: dict }
Agent2Record        { indicator, metric_code, topic, company, source_file,
                      generated_text, ground_truth_facts, shadow_query,
                      retrieved_style_source, retrieved_style_text }
Agent3Record        { indicator, metric_code, status,
                      passed_checkpoints, failed_checkpoints,
                      warnings, errors: list[ErrorDetail] }
ErrorDetail         { checkpoint_id, type, message, suggestion: str | None }
JobStatusResponse   { job_id, status, current_stage, progress_pct,
                      stages: dict[str, StageDetail],
                      agent1_result: Agent1Result | None,
                      agent2_records: list[Agent2Record],
                      agent3_records: list[Agent3Record],
                      error: str | None, company_id,
                      completed_at: str | None }
JobCreatedResponse  { job_id, status: "queued", message }
```

### `api/models/report.py`

完整對應 `pipeline_report.json` 結構。  
注意：欄位名稱為 `passed_checkpoints` / `failed_checkpoints`（對應 `pipeline_report.json`），與 `agent3_output.json` 的 `passed` / `failed` 不同。

---

## 工作儲存庫（`api/job_store.py`）

記憶體字典，每個工作一筆。伺服器重啟後遺失（Demo 可接受）。

**工作內部欄位：**

| 欄位 | 類型 | 說明 |
|------|------|------|
| `job_id` | str | UUID |
| `status` | str | 狀態機值 |
| `current_stage` | str | 人類可讀的階段描述 |
| `progress_pct` | int | 0–100 |
| `stages` | dict | 各智能體 `{status, duration_seconds}` |
| `agent1_result` | dict\|None | `{page_locations, compliance_facts}`，包含在 JobStatusResponse 中 |
| `agent1_output_full` | dict\|None | Agent1 完整輸出，**不**包含在 JobStatusResponse；保留供 Agent3 重複執行使用 |
| `agent2_records` | list | 各指標生成後逐筆附加；使用者編輯套用於此 |
| `agent3_records` | list | 各記錄驗證後逐筆附加；重新執行時清空 |
| `error` | str\|None | `status == "failed"` 時的例外訊息 |
| `company_id` | str | |
| `created_at` | str | ISO 8601 |
| `completed_at` | str\|None | ISO 8601；`completed` 或 `failed` 時設定 |

**函式：**
- `create_job(job_id, company_id) -> dict`
- `get_job(job_id) -> dict | None`
- `update_job(job_id, **kwargs)` — 合併 kwargs；特殊鍵 `stages_agent1_done`、`stages_agent2_done`、`stages_agent3_done` 記錄各階段耗時
- `append_agent2_record(job_id, record)` — 附加一筆記錄至 `agent2_records`
- `append_agent3_record(job_id, record)` — 附加一筆記錄至 `agent3_records`
- `set_agent2_records(job_id, records)` — 整批替換 `agent2_records`（run-compliance 套用編輯時使用）
- `clear_agent3_records(job_id)` — 清空 `agent3_records`，重置 `stages.agent3` 為 pending
- `list_jobs(limit=10) -> list[dict]`
- `is_any_job_running() -> bool`
- `set_active_job(job_id | None)`

---

## 背景任務

兩個函式均為一般 `def`（阻塞式），在 FastAPI 執行緒池中執行。

### `run_pipeline_job` — Agent 1 + 2

1. **Agent1 第一階段**（若有 PDF）：`stage1_page_locator.run_single_pdf()` → 將指標對應至 PDF 頁碼。
2. **Agent1 第二階段**（若有 PDF）：`stage2_content_extractor.run_single_pdf()` → 萃取 Layer1/Layer2 欄位。
3. **CSV 處理**（若有 CSV）：`pipeline.csv_processor.process_csv()` → `fact_db` + `compliance_facts`。
4. **資料合併**：`_supplement_fact_db_from_pdf()` 以 PDF Layer1 值補充 CSV 中缺少的 `fact_db` 主題。
5. 儲存 `output/agent1_output.json`。
6. **去識別化**（若提供 `example_e/s/g`）：`DeidentificationAgent.deidentify()` 移除使用者範例段落中的公司識別資訊。
7. **Agent2 迴圈** — 對每個 `(indicator, sasb_code, topic)`：
   - 若該維度有去識別化範例：`ESGPipeline.run_with_custom_style()`
   - 否則：`ESGPipeline.run_proposed()`
   - 立即附加記錄至工作儲存庫（前端在迴圈結束前即可看到）。
8. 儲存 `output/agent2_output.json`。
9. 設定 `status = "agent2_completed"` — Pipeline 暫停，等待使用者觸發合規驗證。

### `run_agent3_job` — Agent 3

1. 對 `agent2_records` 中的每筆記錄（可能包含使用者編輯）：
   - `ComplianceAgent.run()` → `{status, passed_checkpoints, failed_checkpoints, warnings, errors}`
   - 立即附加記錄至工作儲存庫。
2. 儲存 `output/agent3_output.json`。
3. 呼叫 `pipeline.main.generate_pipeline_report()` → `output/pipeline_report.json`。
4. 設定 `status = "completed"`。

---

## 前端整合說明

### Vite 代理（`frontend/vite.config.js`）

```javascript
server: {
  port: 5173,
  proxy: {
    '/api': { target: 'http://localhost:8000', changeOrigin: true }
  }
}
```

無路徑重寫 — FastAPI 路由已包含 `/api` 前綴。

### 輪詢模式

```
POST /api/pipeline/run  →  儲存 job_id
setInterval(3000, () => {
  GET /api/pipeline/status/{job_id}
  if status == 'agent2_completed' → 切換至確認編輯畫面，停止輪詢
  if status == 'completed'        → 切換至結果畫面，停止輪詢
  if status == 'failed'           → 切換至錯誤畫面，停止輪詢
})
```

### 重新執行合規驗證

使用者在確認編輯畫面修改段落後：
```
POST /api/pipeline/{job_id}/run-compliance  { records: [...] }
→ 恢復輪詢同一狀態端點
→ status 'completed' → 結果畫面
```

---

## 啟動指令

```bash
# 終端機 1 — 後端（專案根目錄）
uvicorn api.main:app --host 0.0.0.0 --port 8000 --reload

# 終端機 2 — 前端
cd frontend && npm run dev
```

## 驗證清單

1. `GET /api/health` → `{ "status": "ok" }`
2. `POST /api/pipeline/run` 上傳台積電 PDF + CSV → `202` + `job_id`；檔案出現在 `input data/`
3. 每 3 秒輪詢 `GET /api/pipeline/status/{job_id}`：
   - 狀態依序經過各子狀態直至 `agent2_completed`
   - 每個指標生成完成後 `agent2_records` 新增一筆
   - `agent2_completed` 時 `agent3_records` 為空
4. `POST /api/pipeline/{job_id}/run-compliance` 帶已編輯記錄 → `202`；狀態變為 `agent3_running`
5. 繼續輪詢 — `agent3_records` 逐筆增加；狀態達到 `completed`
6. `GET /api/reports/TSMC` 回傳完整報告
7. `GET /api/reports/TSMC/download` → ZIP 包含 4 個 JSON 檔
8. 重新執行合規：從 `completed` 再次 POST `/run-compliance` → `agent3_running` → `completed`
9. `GET http://localhost:8000/docs` → Swagger UI 顯示所有端點
10. 從 React `fetch('/api/health')` — 無 CORS 錯誤，代理正常運作
11. 僅 CSV 執行：不上傳 PDF → Agent1 PDF 步驟跳過；Agent2 仍正常生成
12. 僅 PDF 執行：不上傳 CSV → `compliance_facts` 為空；Agent2 使用 PDF Layer1 數值
