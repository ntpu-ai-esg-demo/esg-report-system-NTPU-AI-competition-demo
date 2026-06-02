# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

### Python backend

```bash
# Install dependencies (from project root)
pip install -r requirements.txt

# Start the FastAPI server (port 8000, auto-reload)
uvicorn api.main:app --host 0.0.0.0 --port 8000 --reload

# Swagger / OpenAPI docs
open http://localhost:8000/docs

# Run the full pipeline directly (bypasses API server, CLI defaults to E1/E2/E3)
python pipeline/main.py \
  --pdf "input data/2024年永續報告書(中)台積電2330.pdf" \
  --csv "input data/2330_台積電_TSMC_esggenplus_2024.csv" \
  --company_id TSMC \
  --company_name 台積電 \
  --model claude-sonnet-4-6
```

### Frontend (React + Vite)

```bash
cd frontend
npm install        # first time only
npm run dev        # dev server with HMR (port 5173, proxies /api → :8000)
npm run build      # production build → dist/
npm run lint       # ESLint
npm run preview    # preview production build
```

### Environment variables

Create a `.env` file at the project root:

```
ANTHROPIC_API_KEY=sk-ant-...
GOOGLE_API_KEY=AIza...
```

`ANTHROPIC_API_KEY` — Agent1 page localization, Agent2 generation, Agent3 compliance verification.
`GOOGLE_API_KEY` — Agent2 style retrieval embeddings (`gemini-embedding-2` via Gemini API, free tier).

---

## Architecture

### Three-agent pipeline

All pipeline logic lives in `pipeline/main.py`. The agents are independent Python packages wired through JSON files in `output/`.

```
PDF + CSV (both optional; at least one required)
   │
   ▼
Agent1  (Agent1/)                    — PDF page localization + content extraction
   │  output/agent1_output.json
   ▼
Agent2  (Agent2/ESG_Report_Agent/)   — Modular RAG text generation
   │  output/agent2_output.json
   ▼
Agent3  (Agent3/)                    — SASB/IFRS compliance verification
      output/agent3_output.json
      output/pipeline_report.json    (full consolidated report)
```

**Agent1** — Two-stage PDF extraction:
- `stage1_page_locator.py`: Batches PDF pages (25/call) and asks an LLM to map each of 12 IFRS indicators (E1–E4, S1–S4, G1–G4) to page numbers. Returns `{"stage1": {"E1": {"relevant_pages": [...], "is_disclosed": bool}, ...}}`. Supports checkpoint/resume via `Agent1/stage1_results/checkpoint/`.
- `stage2_content_extractor.py`: Reads identified pages and extracts structured quantitative (Layer1) and qualitative (Layer2) fields per indicator using `demo_field_specs.json`.
- `pipeline/csv_processor.py`: Parses the Taiwan Stock Exchange ESG CSV format into `fact_db` (for Agent2) and `compliance_facts` (ground truth for Agent3).
- `api/routers/pipeline.py/_supplement_fact_db_from_pdf()`: If a PDF is uploaded but no CSV, merges PDF-extracted Layer1 values into `fact_db` for indicators missing CSV data.

**Agent2** — Modular RAG pipeline (`Agent2/ESG_Report_Agent/src/pipeline.py`):
1. `DeidentificationAgent` (`src/deidentification_agent.py`): If the user supplies example paragraphs (by E/S/G dimension), strips company-identifying details so they can be used as safe one-shot style templates.
2. `ShadowQueryAgent`: Converts raw fact values into a 1–2 sentence semantic description of the company's ESG profile.
3. `StyleRetriever`: Embeds the shadow query with Gemini `gemini-embedding-2` and cosine-searches `style_kb/style_kb_2026.04.07.json` (pre-computed embeddings) for a stylistically similar reference paragraph.
4. `GenerationAgent`: Prompts Claude with facts + retrieved (or user-supplied deidentified) style template + SASB-specific guidance to produce a 250–350 word Chinese report paragraph.

`fact_db` is passed in memory — no intermediate JSON file is written. Model and path config: `Agent2/ESG_Report_Agent/src/config.py`.

**Agent3** — Two-stage compliance check (`Agent3/compliance_agent.py`):
1. Claude parses the generated text back into structured fields.
2. Python logic compares extracted values against `compliance_facts` using rules from `Agent3/compliance_checklist.json`. Checks: [T] completeness/units/citations, [G] numerical accuracy, [H] hallucination (unauthorized metrics).

### Supported indicators

All 12 indicators are supported in the API. The CLI defaults to E1/E2/E3.

| Code | SASB / GRI Code | Topic (Chinese) |
|------|-----------------|-----------------|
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

### FastAPI backend (`api/`)

```
api/
  main.py          — App factory, CORS (allows :5173), lifespan (creates input data/ + output/)
  job_store.py     — In-memory job state; single-job gate via _active_job_id
  models/
    job.py         — JobCreatedResponse, JobStatusResponse, Agent1/2/3 record schemas
    report.py      — PipelineReportResponse (mirrors pipeline_report.json structure)
  routers/
    pipeline.py    — POST /api/pipeline/run, GET /api/pipeline/status/{id},
                     POST /api/pipeline/{id}/run-compliance, GET /api/pipeline/jobs
    reports.py     — GET /api/reports/{id}, GET /api/reports/{id}/download (ZIP)
```

Key behaviors:
- **Single-job gate**: only one pipeline can run at a time; second request returns 409.
- **Directory clearing**: `input data/`, `output/`, and Agent1 stage caches are wiped at the start of each new run.
- **Optional files**: PDF and CSV are both optional; at least one must be provided. If only CSV is uploaded, Agent1 PDF extraction is skipped. If only PDF is uploaded, `_supplement_fact_db_from_pdf()` fills `fact_db` from Layer1 extractions.
- **Original filenames**: `pdf_file.filename` / `csv_file.filename` are preserved and flow through to agent outputs and `pipeline_report.json`.
- **Example paragraphs**: `example_e`, `example_s`, `example_g` (optional form fields) accept company-supplied Chinese paragraphs. `DeidentificationAgent` strips identifying info before they are used as one-shot style templates in Agent2.
- **Background task**: `run_pipeline_job()` runs sync in FastAPI's thread pool, updating job state in-memory as each agent completes. Progress: 0–5% (init) → 5–15% (Agent1) → 38% (deidentification) → 40–70% (Agent2) → 70–95% (Agent3) → 100%.
- **State is ephemeral**: job history is lost on server restart (acceptable for demo).

### Frontend (`frontend/`)

React 19 + Vite 8 SPA. Proxies `/api/*` to `localhost:8000` (configured in `vite.config.js`).

```
frontend/src/
  App.jsx               — 6-state machine: upload → running → editing →
  App.css                 compliance_running → results → final_report
  index.css             — Design system (CSS custom properties)
  constants.js          — Chinese label maps (STATUS_LABELS, STAGE_STATUS_LABELS)
  components/
    UploadForm.jsx      — PDF + CSV file pickers, company fields, model selector,
    UploadForm.css        indicator checkboxes, optional example paragraph textareas
    ProgressView.jsx    — Progress bar, 3 agent status cards, live Agent2/3 records
    ProgressView.css
    EditingView.jsx     — Per-record textareas with read-only gate + warning banner;
    EditingView.css       trigger compliance button
    ResultsView.jsx     — Compliance badges, score summary, checkpoint details
    ResultsView.css
    FinalReportView.jsx — TipTap rich-text editor pre-filled from agent2 output;
    FinalReportView.css   toolbar (bold/italic/underline/color/headings/lists/image/link);
                          print-to-PDF export
```

State machine (`view`): `'upload'` → POST `/api/pipeline/run` (202) → `'running'` → poll every 3 s → `'editing'` (after `agent2_completed`) → POST `/api/pipeline/{id}/run-compliance` → `'compliance_running'` → poll → `'results'` → `'final_report'`. Any stage can transition to `'error'`. Reset always returns to `'upload'`.

Design system: muted teal (`--color-teal-500: #4A8B8C`) + earthy sand tones + warm off-white background. All CSS custom properties in `src/index.css`. No external UI library.
