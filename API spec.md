# FastAPI Backend for ESG Report System

## Context

Frontend UX flow:
1. **Upload** — user uploads PDF + CSV
2. **Trigger** — "Start Generating ESG Report" button
3. **Progress** — stage-by-stage updates from each agent, showing partial output as it is produced
4. **Editing** — after Agent2 completes, user reviews/edits generated paragraphs before compliance check
5. **Compliance** — user triggers Agent3 (optionally uploading an edited `.txt` file instead of in-page edits)
6. **Results** — display generated content with compliance badges, download output files

The background task must emit granular per-indicator progress (not just which agent is running) and accumulate partial results in the job store so the frontend can render them progressively.

---

## Files to Create / Modify

### Create
```
api/__init__.py
api/main.py
api/job_store.py
api/routers/__init__.py
api/routers/pipeline.py    ← POST /api/pipeline/run, GET /api/pipeline/status/{job_id}
api/routers/reports.py     ← GET /api/reports/{company_id}, GET /api/reports/{company_id}/download
api/models/__init__.py
api/models/job.py
api/models/report.py
```

### Modify
- `requirements.txt` — add `fastapi>=0.111.0`, `uvicorn[standard]>=0.29.0`, `python-multipart>=0.0.9`
- `frontend/vite.config.js` — add dev proxy `/api → http://localhost:8000`

---

## Endpoints

### GET /api/health
```json
{ "status": "ok" }
```

---

### POST /api/pipeline/run  _(Steps 1 + 2)_

`multipart/form-data`:

| Field | Type | Required | Default |
|---|---|---|---|
| `pdf_file` | UploadFile | yes | — |
| `csv_file` | UploadFile | yes | — |
| `company_id` | str | yes | — |
| `company_name` | str | yes | — |
| `model` | str | no | `"claude-sonnet-4-6"` |

Behaviour:
1. Validate `.pdf` / `.csv` extensions
2. Return `409` if a job is already running
3. **Save files to `input data/` folder** (project root `input data/{job_id}_input.pdf`, `input data/{job_id}_input.csv`)
4. Create job, enqueue `run_pipeline_job` via `BackgroundTasks`
5. Return `202`

Response `202`:
```json
{ "job_id": "uuid", "status": "queued", "message": "Pipeline started. Poll /api/pipeline/status/{job_id} for progress." }
```

Errors: `400` bad file type, `409` job already running.

---

### GET /api/pipeline/status/{job_id}  _(Step 3 — poll every 3–5s)_

Returns current state **plus all partial results accumulated so far**.

**State machine:**
```
queued
  → agent1_stage1_running   (PDF page localization)
  → agent1_stage2_running   (content extraction per indicator)
  → agent2_running          (generation per SASB metric code)
  → agent2_completed        (waiting for user to review / trigger compliance)
       ↓  POST /api/pipeline/{job_id}/run-compliance
  → agent3_running          (verification per SASB metric code)
  → completed
  ↘ failed  (from any stage)

  (user may return to editing and re-POST run-compliance: completed → agent3_running → completed)
```

**`current_stage` strings** (displayed to user):
| State | `current_stage` |
|---|---|
| `queued` | `"Queued — waiting to start"` |
| `agent1_stage1_running` | `"Agent1 Stage1: Locating indicator pages in PDF"` |
| `agent1_stage2_running` | `"Agent1 Stage2: Extracting {indicator} content (page {n})"` |
| `agent2_running` | `"Agent2: Generating {indicator} ({metric_code}) [{k}/{total}]"` |
| `agent2_completed` | `"等待確認生成內容"` |
| `agent3_running` | `"Agent3: Verifying {indicator} ({metric_code}) [{k}/{total}]"` |
| `completed` | `"Pipeline complete"` |
| `failed` | `"Failed at: {last_stage}"` |

**`progress_pct` per sub-step:**
- queued=0, agent1_stage1=5, agent1_stage2=15
- agent2 per indicator: 40 + (k/total)*30 (→ 40–70 as each completes)
- agent2_completed=70 (held until user triggers compliance)
- agent3 per verification: 70 + (k/total)*25 (→ 70–95 as each completes)
- completed=100

Response `200`:
```json
{
  "job_id": "uuid",
  "status": "agent2_running",
  "current_stage": "Agent2: Generating E1 (TC-SC-110a.1) [1/4]",
  "progress_pct": 48,
  "stages": {
    "agent1": { "status": "done",    "duration_seconds": 94.1 },
    "agent2": { "status": "running", "duration_seconds": null },
    "agent3": { "status": "pending", "duration_seconds": null }
  },
  "agent1_result": {
    "page_locations": { "E1": [112, 113, 266], "E2": [...], "E3": [...] },
    "compliance_facts": { "TC-SC-110a.1": { "scope1": 1819396.29, "unit": "t-CO2e" }, ... }
  },
  "agent2_records": [
    {
      "indicator": "E1",
      "metric_code": "TC-SC-110a.1",
      "topic": "溫室氣體排放",
      "generated_text": "...",
      "shadow_query": "...",
      "retrieved_style_source": "..."
    }
  ],
  "agent3_records": [],
  "error": null,
  "company_id": "TSMC",
  "completed_at": null
}
```

After `status == "agent2_completed"`, `agent2_records` is fully populated and the frontend transitions to the editing view. `agent3_records` will be empty until the user triggers compliance.

After `status == "completed"`, all three result arrays are fully populated and match `pipeline_report.json`.

`stages.agent1.status` / `agent2.status` / `agent3.status` values: `"pending"` | `"running"` | `"done"` | `"error"`.

Error: `404` for unknown job_id.

---

### POST /api/pipeline/{job_id}/run-compliance  _(user-triggered Agent3)_

Accepts the user's (possibly edited) generated paragraphs and starts Agent3 in the background.

**Request body** `application/json`:
```json
{
  "records": [
    { "metric_code": "TC-SC-110a.1", "generated_text": "..." },
    { "metric_code": "TC-SC-110a.2", "generated_text": "..." }
  ]
}
```

Each entry must include `metric_code` and `generated_text`. Other fields are ignored — the server merges edits into the stored `agent2_records` by `metric_code`, preserving all other fields (indicator, topic, shadow_query, etc.).

Behaviour:
1. Validate job exists and `status` is `"agent2_completed"` or `"completed"` (re-run allowed); return `409` otherwise.
2. Apply `generated_text` edits into `job["agent2_records"]` by `metric_code`.
3. Reset Agent3 state: `agent3_records = []`, `stages.agent3 = {status:"pending", duration_seconds:null}`.
4. Set `status = "agent3_running"`, `progress_pct = 70`, `completed_at = null`.
5. Enqueue `run_agent3_job(job_id)` via `BackgroundTasks`.

Response `202`:
```json
{ "job_id": "uuid", "status": "agent3_running" }
```

Errors: `404` unknown job, `409` job not in an editable state.

---

### GET /api/reports/{company_id}  _(Step 4 — full results)_

Reads and returns `output/pipeline_report.json`. Validates `meta.company_id` matches (case-insensitive).

Errors: `404` not found, `500` malformed file.

---

### GET /api/reports/{company_id}/download  _(Step 4 — download)_

Returns a ZIP of all four output files: `agent1_output.json`, `agent2_output.json`, `agent3_output.json`, `pipeline_report.json`.

Built in memory via `zipfile` + `io.BytesIO`, returned as `StreamingResponse` with:
- `Content-Type: application/zip`
- `Content-Disposition: attachment; filename="{company_id}_esg_report.zip"`

Error: `404` if `output/pipeline_report.json` does not exist.

---

## Background Tasks — Granular Per-Indicator Loop

Two background functions, both regular `def` (blocking — run in FastAPI's thread pool).

**Instead of calling `run_agent1/2/3` from `pipeline/main.py` as black boxes**, inline the inner loops to emit progress after each sub-step. Import the low-level functions directly:

```python
# Agent1 — call stage1 and stage2 separately
from Agent1.stage1_page_locator import run_single_pdf as s1_run, build_client
from Agent1.stage2_content_extractor import run_single_pdf as s2_run
from pipeline.csv_processor import process_csv
from pipeline.main import INDICATOR_META, DEMO_INDICATORS, OUTPUT_DIR, generate_pipeline_report

# Agent2 — import pipeline class directly to loop per-indicator
from src.pipeline import ESGPipeline
from src.config import FACT_DATA_PATH

# Agent3 — import agent directly to loop per-record
from Agent3.compliance_agent import ComplianceAgent
```

**`run_pipeline_job` pseudocode** (Agents 1 + 2 only; stops at `agent2_completed`):
```python
def run_pipeline_job(job_id, pdf_path, csv_path, company_id, company_name, model):
  try:
    client = build_client(model)

    # --- Agent 1 Stage 1 ---
    update_job(job_id, status="agent1_stage1_running",
               current_stage="Agent1 Stage1: Locating indicator pages in PDF", progress_pct=5)
    t0 = time.time()
    s1_result = s1_run(pdf_path, company_id, company_name, "semiconductor", model, client)

    # --- Agent 1 Stage 2 ---
    update_job(job_id, status="agent1_stage2_running",
               current_stage="Agent1 Stage2: Extracting indicator content", progress_pct=15)
    s2_result = s2_run(pdf_path, company_id, company_name, "semiconductor", model, client,
                       stage1_result=s1_result, target_indicators=DEMO_INDICATORS)
    csv_data = process_csv(csv_path, company_name)

    agent1_output = build_agent1_output(company_id, company_name, s1_result, s2_result, csv_data, pdf_path, csv_path)
    # save output/agent1_output.json
    update_job(job_id, stages_agent1_done=time.time()-t0,
               agent1_result={"page_locations": s1_result["stage1"],
                              "compliance_facts": csv_data["compliance_facts"]})

    # Write fact_db to FACT_DATA_PATH for ESGPipeline
    FACT_DATA_PATH.parent.mkdir(parents=True, exist_ok=True)
    json.dump(agent1_output["fact_db"], open(FACT_DATA_PATH, "w", encoding="utf-8"), ...)

    # --- Agent 2 — per-indicator loop ---
    esg_pipeline = ESGPipeline()
    agent2_records = []
    all_codes = []  # flatten INDICATOR_META into ordered list of (indicator, sasb_code, topic)
    for indicator in DEMO_INDICATORS:
        meta = INDICATOR_META[indicator]
        all_codes.append((indicator, meta["sasb_primary"], meta["topic"]))
        if meta["sasb_strategy"]:
            all_codes.append((indicator, meta["sasb_strategy"], meta["topic"]))
    total_a2 = len(all_codes)

    t1 = time.time()
    for k, (indicator, sasb_code, topic) in enumerate(all_codes, 1):
        update_job(job_id, status="agent2_running",
                   current_stage=f"Agent2: Generating {indicator} ({sasb_code}) [{k}/{total_a2}]",
                   progress_pct=40 + int((k-1)/total_a2 * 30))
        result = esg_pipeline.run_proposed(company_name=company_name, topic=topic,
                                           metric_code=sasb_code, source_file=agent1_output["source_pdf"])
        record = { "indicator": indicator, "metric_code": sasb_code, "topic": topic,
                   "company": company_name, "generated_text": result["generated_text"],
                   "ground_truth_facts": result.get("ground_truth_facts", {}),
                   "shadow_query": result.get("shadow_query"),
                   "retrieved_style_source": result.get("retrieved_style_source"),
                   "retrieved_style_text": result.get("retrieved_style_text") }
        agent2_records.append(record)
        append_agent2_record(job_id, record)   # job_store helper — appends to job["agent2_records"]

    # save output/agent2_output.json
    update_job(job_id, stages_agent2_done=time.time()-t1)

    # Store full agent1_output internally for Agent3 re-runs (NOT exposed in JobStatusResponse)
    update_job(job_id, agent1_output_full=agent1_output)
    update_job(job_id, status="agent2_completed", current_stage="等待確認生成內容", progress_pct=70)
    # Pipeline pauses here; user triggers Agent3 via POST /run-compliance

  except Exception as e:
    update_job(job_id, status="failed", error=str(e),
               completed_at=datetime.now().isoformat())
  finally:
    set_active_job(None)
```

**`run_agent3_job` pseudocode** (enqueued by `POST /run-compliance`):
```python
def run_agent3_job(job_id):
  try:
    job = get_job(job_id)
    agent2_records   = job["agent2_records"]      # contains user edits
    agent1_output    = job["agent1_output_full"]  # stored by run_pipeline_job
    compliance_facts = agent1_output["compliance_facts"]

    compliance_agent = ComplianceAgent(str(PROJECT_ROOT / "Agent3/compliance_checklist.json"))
    total_a3 = len(agent2_records)

    t2 = time.time()
    agent3_records = []
    for k, record in enumerate(agent2_records, 1):
        metric_code = record["metric_code"]
        update_job(job_id, status="agent3_running",
                   current_stage=f"Agent3: Verifying {record['indicator']} ({metric_code}) [{k}/{total_a3}]",
                   progress_pct=70 + int((k-1)/total_a3 * 25))
        gt = compliance_facts.get(metric_code, {}).copy()
        verification = compliance_agent.run({"generated_text": record["generated_text"],
                                             "metric_code": metric_code,
                                             "ground_truth_data": gt, "company": record["company"]})
        a3_record = { "indicator": record["indicator"], "metric_code": metric_code,
                      "status": verification.get("status"),
                      "passed_checkpoints": verification.get("passed_checkpoints", []),
                      "failed_checkpoints": verification.get("failed_checkpoints", []),
                      "errors": verification.get("errors", []) }
        agent3_records.append(a3_record)
        append_agent3_record(job_id, a3_record)

    update_job(job_id, stages_agent3_done=time.time()-t2)

    generate_pipeline_report(agent1_output, agent2_records, agent3_records)
    update_job(job_id, status="completed", current_stage="Pipeline complete", progress_pct=100,
               completed_at=datetime.now().isoformat())

  except Exception as e:
    update_job(job_id, status="failed", error=str(e),
               completed_at=datetime.now().isoformat())
  finally:
    set_active_job(None)
```

---

## Job Store (`api/job_store.py`)

Internal job dict per entry:
```python
{
  "job_id": str,
  "status": str,               # state machine value
  "current_stage": str,
  "progress_pct": int,
  "stages": {
    "agent1": { "status": str, "duration_seconds": float | None },
    "agent2": { "status": str, "duration_seconds": float | None },
    "agent3": { "status": str, "duration_seconds": float | None },
  },
  "agent1_result": dict | None,      # page_locations + compliance_facts (set after agent1 done)
  "agent1_output_full": dict | None, # full agent1_output kept for Agent3 re-runs; NOT in JobStatusResponse
  "agent2_records": list[dict],      # appended after each indicator generates; user edits applied here
  "agent3_records": list[dict],      # appended after each record verifies; cleared on re-run
  "error": str | None,
  "company_id": str,
  "created_at": str,
  "completed_at": str | None,
}
```

Functions:
- `create_job(job_id, company_id) -> dict`
- `get_job(job_id) -> dict | None`
- `update_job(job_id, **kwargs)` — merges kwargs into job dict; special keys `stages_agent1_done`, `stages_agent2_done`, `stages_agent3_done` mark stage timing
- `append_agent2_record(job_id, record)` — appends to `agent2_records`
- `append_agent3_record(job_id, record)` — appends to `agent3_records`
- `set_agent2_records(job_id, records)` — replaces entire `agent2_records` list (used by run-compliance to apply bulk edits)
- `clear_agent3_records(job_id)` — empties `agent3_records` and resets `stages.agent3` to `{status:"pending", duration_seconds:null}`
- `list_jobs(limit=10) -> list[dict]`
- `is_any_job_running() -> bool`
- `set_active_job(job_id | None)`

---

## Pydantic Models

### `api/models/job.py`
```
StageDetail:        { status: str, duration_seconds: float | None }
Agent1Result:       { page_locations: dict[str, list[int]], compliance_facts: dict }
Agent2Record:       { indicator, metric_code, topic, generated_text, shadow_query,
                      retrieved_style_source, retrieved_style_text, ground_truth_facts }
Agent3Record:       { indicator, metric_code, status, passed_checkpoints, failed_checkpoints,
                      errors: list[ErrorDetail] }
ErrorDetail:        { checkpoint_id, type, message, suggestion: str | None }
JobStatusResponse:  { job_id, status, current_stage, progress_pct,
                      stages: dict[str, StageDetail],
                      agent1_result: Agent1Result | None,
                      agent2_records: list[Agent2Record],
                      agent3_records: list[Agent3Record],
                      error: str | None, company_id, completed_at: str | None }
JobCreatedResponse: { job_id, status: "queued", message }
```

### `api/models/report.py`
Full mirror of `pipeline_report.json`. Notably `passed_checkpoints`/`failed_checkpoints` (matches `pipeline_report.json` naming, not `agent3_output.json` which uses `passed`/`failed`).

---

## `api/main.py` Key Details

```python
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "Agent2" / "ESG_Report_Agent"))
```

Lifespan creates `input data/` (already exists) — no mkdir needed; just ensure it at startup. CORS: `allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"]`.

All routers mounted under prefix `/api`.

---

## Vite Proxy (`frontend/vite.config.js`)

```javascript
server: {
  port: 5173,
  proxy: {
    '/api': { target: 'http://localhost:8000', changeOrigin: true }
  }
}
```

No path rewrite — FastAPI routes already include `/api`.

---

## `requirements.txt` Additions

```
fastapi>=0.111.0
uvicorn[standard]>=0.29.0
python-multipart>=0.0.9
```

---

## Startup

```bash
# Terminal 1 — Backend (from project root)
uvicorn api.main:app --host 0.0.0.0 --port 8000 --reload

# Terminal 2 — Frontend
cd frontend && npm run dev
```

---

## Verification

1. `GET /api/health` → `{ "status": "ok" }`
2. `POST /api/pipeline/run` with TSMC PDF + CSV → `202` + `job_id`; files appear in `input data/`
3. `GET /api/pipeline/status/{job_id}` — poll every 3s:
   - Status progresses through all sub-states up to `agent2_completed`
   - `agent2_records` grows by one entry after each indicator generates
   - `agent3_records` is empty at `agent2_completed`
4. `POST /api/pipeline/{job_id}/run-compliance` with edited records → `202`; status becomes `agent3_running`
5. Poll again — `agent3_records` grows; status reaches `completed`
6. After `status == "completed"`, `GET /api/reports/TSMC` returns full report
7. `GET /api/reports/TSMC/download` → ZIP with 4 JSON files
8. Re-running compliance: POST `/run-compliance` again from `completed` → `agent3_running` → `completed`
9. `GET http://localhost:8000/docs` → Swagger UI shows all endpoints
10. From React `fetch('/api/health')` — no CORS errors, proxied correctly
