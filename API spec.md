> [繁體中文版](API%20spec.zh-TW.md)

# API Reference — ESG Report System

Base URL (development): `http://localhost:8000`  
Frontend dev server: `http://localhost:5173` (proxies `/api/*` → `:8000`)

---

## Overview

### Job state machine

```
queued
  → agent1_stage1_running   (PDF page localization)
  → agent1_stage2_running   (content extraction per indicator)
  → agent2_running          (de-identification + generation per metric)
  → agent2_completed        ← frontend transitions to EditingView here
       ↓  POST /api/pipeline/{job_id}/run-compliance
  → agent3_running          (verification per metric)
  → completed
  ↘ failed  (from any stage)

  User may return to editing and re-POST run-compliance:
  completed → agent3_running → completed
```

### Progress mapping

| Status | `progress_pct` |
|--------|----------------|
| `queued` | 0 |
| `agent1_stage1_running` | 5 |
| `agent1_stage2_running` | 15 |
| Agent2 de-identification | 38 |
| `agent2_running` — k of N metrics | 40 + (k−1)/N × 30 → 40–70 |
| `agent2_completed` | 70 |
| `agent3_running` — k of N metrics | 70 + (k−1)/N × 25 → 70–95 |
| `completed` | 100 |

---

## Endpoints

### GET /api/health

```json
{ "status": "ok" }
```

---

### POST /api/pipeline/run

Start a new pipeline job. Accepts `multipart/form-data`.

**At least one file (PDF or CSV) must be provided.** Both are optional individually.

| Field | Type | Required | Default | Notes |
|-------|------|----------|---------|-------|
| `pdf_file` | file | No\* | — | `.pdf` extension required |
| `csv_file` | file | No\* | — | `.csv` or `.xlsx` extension required |
| `company_id` | string | Yes | — | Used as output file key |
| `company_name` | string | Yes | — | Passed to all agents |
| `model` | string | No | `claude-sonnet-4-6` | Claude model ID for Agent1 + Agent2 |
| `indicators` | string (JSON array) | No | `["E1","E2","E3"]` | Subset of E1–E4, S1–S4, G1–G4 |
| `example_e` | string | No | — | User-supplied Chinese paragraph for E dimension (one-shot style) |
| `example_s` | string | No | — | User-supplied Chinese paragraph for S dimension |
| `example_g` | string | No | — | User-supplied Chinese paragraph for G dimension |

\* At least one of `pdf_file` / `csv_file` must be present.

**Behavior:**
1. Validates file extensions and indicator list.
2. Returns `409` if a job is already running.
3. Wipes `input data/`, `output/`, and Agent1 stage caches.
4. Saves uploaded files to `input data/{job_id}_input.pdf` / `…_input.csv`.
5. Enqueues `run_pipeline_job` as a background task.
6. Returns `202`.

**Response 202:**
```json
{
  "job_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "queued",
  "message": "Pipeline started. Poll /api/pipeline/status/{job_id} for progress."
}
```

**Errors:** `400` bad file type / empty indicator list / invalid JSON, `409` job already running.

---

### GET /api/pipeline/status/{job_id}

Poll for current job state and all partial results accumulated so far. Call every 3 s.

**Response 200:**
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

**Stage status values:** `"pending"` | `"running"` | `"done"` | `"error"`

**Key transitions for the frontend:**
- `status == "agent2_completed"` → `agent2_records` is fully populated; transition to EditingView.
- `status == "completed"` → all records populated; transition to ResultsView.
- `status == "failed"` → `error` field contains the exception message.

**Error:** `404` unknown `job_id`.

---

### POST /api/pipeline/{job_id}/run-compliance

Submit (possibly edited) Agent 2 records and start Agent 3. Can be called when `status` is `"agent2_completed"` or `"completed"` (re-run after editing).

**Request body** `application/json`:
```json
{
  "records": [
    { "metric_code": "TC-SC-110a.1", "generated_text": "edited paragraph..." },
    { "metric_code": "TC-SC-110a.2", "generated_text": "..." }
  ]
}
```

Each entry must include `metric_code` and `generated_text`. The server merges edits into stored `agent2_records` by `metric_code`, preserving all other fields.

**Behavior:**
1. Validates job exists and is in an editable state.
2. Applies `generated_text` edits to stored `agent2_records`.
3. Persists updated `output/agent2_output.json`.
4. Resets `agent3_records` and `stages.agent3` to pending.
5. Sets `status = "agent3_running"`, `progress_pct = 70`.
6. Enqueues `run_agent3_job` as a background task.

**Response 202:**
```json
{ "job_id": "...", "status": "agent3_running" }
```

**Errors:** `404` unknown job, `409` job not in editable state, `500` Agent1 output missing.

---

### GET /api/pipeline/jobs

Returns the 10 most recent jobs.

```json
{ "jobs": [ { "job_id": "...", "status": "completed", "company_id": "TSMC", ... } ] }
```

---

### GET /api/reports/{company_id}

Reads and returns `output/pipeline_report.json`. Validates `meta.company_id` matches (case-insensitive).

**Errors:** `404` file not found, `500` malformed file.

---

### GET /api/reports/{company_id}/download

Returns a ZIP archive of all four output files:
- `agent1_output.json`
- `agent2_output.json`
- `agent3_output.json`
- `pipeline_report.json`

Built in-memory via `zipfile` + `io.BytesIO`.

```
Content-Type: application/zip
Content-Disposition: attachment; filename="{company_id}_esg_report.zip"
```

**Error:** `404` if `output/pipeline_report.json` does not exist.

---

## Pydantic Schemas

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

Full mirror of `pipeline_report.json`. `passed_checkpoints` / `failed_checkpoints` naming matches `pipeline_report.json` (differs from `agent3_output.json` which uses `passed` / `failed`).

---

## Job Store (`api/job_store.py`)

In-memory dict per job. Lost on server restart (acceptable for demo).

**Internal job fields:**

| Field | Type | Notes |
|-------|------|-------|
| `job_id` | str | UUID |
| `status` | str | State machine value |
| `current_stage` | str | Human-readable stage description |
| `progress_pct` | int | 0–100 |
| `stages` | dict | Per-agent `{status, duration_seconds}` |
| `agent1_result` | dict\|None | `{page_locations, compliance_facts}` — in JobStatusResponse |
| `agent1_output_full` | dict\|None | Full Agent1 output — **not** in JobStatusResponse; kept for Agent3 re-runs |
| `agent2_records` | list | Grows as each indicator generates; user edits applied here |
| `agent3_records` | list | Grows as each record verifies; cleared on re-run |
| `error` | str\|None | Exception message if `status == "failed"` |
| `company_id` | str | |
| `created_at` | str | ISO 8601 |
| `completed_at` | str\|None | ISO 8601; set when `completed` or `failed` |

**Functions:**
- `create_job(job_id, company_id) -> dict`
- `get_job(job_id) -> dict | None`
- `update_job(job_id, **kwargs)` — merges kwargs; special keys `stages_agent1_done`, `stages_agent2_done`, `stages_agent3_done` record timing
- `append_agent2_record(job_id, record)` — appends one record to `agent2_records`
- `append_agent3_record(job_id, record)` — appends one record to `agent3_records`
- `set_agent2_records(job_id, records)` — replaces entire `agent2_records` (used by run-compliance)
- `clear_agent3_records(job_id)` — empties `agent3_records`, resets `stages.agent3` to pending
- `list_jobs(limit=10) -> list[dict]`
- `is_any_job_running() -> bool`
- `set_active_job(job_id | None)`

---

## Background Tasks

Both functions are regular `def` (blocking), run in FastAPI's thread pool.

### `run_pipeline_job` — Agents 1 + 2

1. **Agent1 Stage 1** (if PDF provided): `stage1_page_locator.run_single_pdf()` → maps indicators to PDF pages.
2. **Agent1 Stage 2** (if PDF provided): `stage2_content_extractor.run_single_pdf()` → extracts Layer1/Layer2 fields.
3. **CSV processing** (if CSV provided): `pipeline.csv_processor.process_csv()` → `fact_db` + `compliance_facts`.
4. **Merge**: `_supplement_fact_db_from_pdf()` fills `fact_db` topics that are missing from CSV using PDF Layer1 values.
5. Saves `output/agent1_output.json`.
6. **De-identification** (if `example_e/s/g` provided): `DeidentificationAgent.deidentify()` strips company details from user-supplied example paragraphs.
7. **Agent2 loop** — for each `(indicator, sasb_code, topic)`:
   - If a de-identified example exists for that dimension: `ESGPipeline.run_with_custom_style()`
   - Otherwise: `ESGPipeline.run_proposed()`
   - Appends record to job store immediately (frontend sees it before loop ends).
8. Saves `output/agent2_output.json`.
9. Sets `status = "agent2_completed"` — pipeline pauses until user triggers compliance.

### `run_agent3_job` — Agent 3

1. For each record in `agent2_records` (which may contain user edits):
   - `ComplianceAgent.run()` → `{status, passed_checkpoints, failed_checkpoints, warnings, errors}`
   - Appends record to job store immediately.
2. Saves `output/agent3_output.json`.
3. Calls `pipeline.main.generate_pipeline_report()` → `output/pipeline_report.json`.
4. Sets `status = "completed"`.

---

## Frontend Integration Notes

### Vite proxy (`frontend/vite.config.js`)

```javascript
server: {
  port: 5173,
  proxy: {
    '/api': { target: 'http://localhost:8000', changeOrigin: true }
  }
}
```

No path rewrite — FastAPI routes already include `/api`.

### Polling pattern

```
POST /api/pipeline/run  →  store job_id
setInterval(3000, () => {
  GET /api/pipeline/status/{job_id}
  if status == 'agent2_completed' → transition to EditingView, stop poll
  if status == 'completed'        → transition to ResultsView, stop poll
  if status == 'failed'           → transition to ErrorView, stop poll
})
```

### Re-run compliance

After user edits paragraphs in EditingView:
```
POST /api/pipeline/{job_id}/run-compliance  { records: [...] }
→ resume polling same status endpoint
→ status 'completed' → ResultsView
```

---

## Startup

```bash
# Terminal 1 — Backend (from project root)
uvicorn api.main:app --host 0.0.0.0 --port 8000 --reload

# Terminal 2 — Frontend
cd frontend && npm run dev
```

## Verification Checklist

1. `GET /api/health` → `{ "status": "ok" }`
2. `POST /api/pipeline/run` with TSMC PDF + CSV → `202` + `job_id`; files appear in `input data/`
3. Poll `GET /api/pipeline/status/{job_id}` every 3 s:
   - Status progresses through sub-states up to `agent2_completed`
   - `agent2_records` grows by one entry after each indicator generates
   - `agent3_records` is empty at `agent2_completed`
4. `POST /api/pipeline/{job_id}/run-compliance` with edited records → `202`; status becomes `agent3_running`
5. Poll again — `agent3_records` grows; status reaches `completed`
6. `GET /api/reports/TSMC` returns full report
7. `GET /api/reports/TSMC/download` → ZIP with 4 JSON files
8. Re-run compliance: POST `/run-compliance` again from `completed` → `agent3_running` → `completed`
9. `GET http://localhost:8000/docs` → Swagger UI shows all endpoints
10. From React `fetch('/api/health')` — no CORS errors, proxied correctly
11. CSV-only run: upload CSV without PDF → Agent1 PDF steps skipped; Agent2 still generates
12. PDF-only run: upload PDF without CSV → `compliance_facts` is empty; Agent2 uses PDF Layer1 values
