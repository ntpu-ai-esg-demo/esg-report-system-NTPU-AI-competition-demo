# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

### Python backend

```bash
# Install dependencies (from project root)
pip install -r requirements.txt

# Run the full pipeline (Agent1 → Agent2 → Agent3)
python pipeline/main.py \
  --pdf "input data/2024年永續報告書(中)台積電2330.pdf" \
  --csv "input data/2330_台積電_TSMC_esggenplus_2024.csv" \
  --company_id TSMC \
  --company_name 台積電 \
  --model claude-sonnet-4-6

# Skip Agent1 if output/agent1_output.json already exists
python pipeline/main.py \
  --pdf "input data/2024年永續報告書(中)台積電2330.pdf" \
  --csv "input data/2330_台積電_TSMC_esggenplus_2024.csv" \
  --company_id TSMC \
  --company_name 台積電 \
  --skip_agent1
```

### Frontend (React + Vite)

```bash
cd frontend
npm install        # first time only
npm run dev        # dev server with HMR (port 5173)
npm run build      # production build → dist/
npm run lint       # ESLint
npm run preview    # preview production build
```

### Environment variables

Create a `.env` file at the project root (loaded automatically by `pipeline/main.py`):

```
OPENAI_API_KEY=sk-...
ANTHROPIC_API_KEY=sk-ant-...
```

`OPENAI_API_KEY` is required for embeddings (Agent2 style retrieval) and GPT-4o (Agent3 compliance verification). `ANTHROPIC_API_KEY` is required for Claude (Agent2 generation and optionally Agent1 extraction).

---

## Architecture

### Three-agent pipeline

All pipeline execution is orchestrated by [pipeline/main.py](pipeline/main.py). The agents are independent Python packages wired together through JSON files in `output/`.

```
PDF + CSV
   │
   ▼
Agent1  (Agent1/)                 — PDF localization + content extraction
   │  output/agent1_output.json
   ▼
Agent2  (Agent2/ESG_Report_Agent/) — Modular RAG text generation
   │  output/agent2_output.json
   ▼
Agent3  (Agent3/)                  — SASB compliance verification
      output/agent3_output.json
      output/pipeline_report.json  (full consolidated report for frontend)
```

**Agent1** — Two-stage PDF extraction:
- `stage1_page_locator.py`: Batches PDF pages (25/call) and asks an LLM to map each of 12 IFRS indicators (E1–E4, S1–S4, G1–G4) to page numbers. Supports checkpoint/resume.
- `stage2_content_extractor.py`: Reads the identified pages and extracts structured quantitative (Layer1) and qualitative (Layer2) fields per indicator using `demo_field_specs.json`.
- `pipeline/csv_processor.py` parses the Taiwan Stock Exchange ESG CSV format into two objects: `fact_db` (for Agent2) and `compliance_facts` (ground truth for Agent3).

**Agent2** — Modular RAG pipeline (`Agent2/ESG_Report_Agent/src/pipeline.py`):
1. `ShadowQueryAgent`: Converts raw fact values into a 1–2 sentence semantic description of the company's industry profile.
2. `StyleRetriever`: Embeds the shadow query with OpenAI `text-embedding-3-large` and does cosine similarity search against `style_kb/style_kb_2026.04.07.json` to find a stylistically similar reference paragraph.
3. `GenerationAgent`: Prompts Claude Sonnet 4.6 with the facts + retrieved style template + SASB-specific guidance to produce a 250–350 word Chinese report paragraph.

Model and path config lives in `Agent2/ESG_Report_Agent/src/config.py`. The style knowledge base (`style_kb_2026.04.07.json`) contains pre-computed embeddings — regenerating it requires calling the OpenAI embeddings API.

**Agent3** — Two-stage compliance check (`Agent3/compliance_agent.py`):
1. GPT-4o parses the generated text back into structured fields.
2. Python logic compares extracted values against `compliance_facts` using rules from `Agent3/compliance_checklist.json`. Checks: [T] completeness, [G] ground-truth correctness, [H] hallucination (unauthorized metrics).

### Demo scope

The pipeline currently runs on three indicators only: **E1** (GHG Emissions, TC-SC-110a.1/2), **E2** (Energy, TC-SC-130a.1), **E3** (Water, TC-SC-140a.1). This is hardcoded in `DEMO_INDICATORS` in `pipeline/main.py`.

### Frontend

React 19 + Vite 8 app in `frontend/`. Currently a skeleton (`App.jsx`) — not yet connected to the backend. The intended integration path is to read `output/pipeline_report.json` which contains the full consolidated output from all three agents.

There is no API server yet; bridging the Python pipeline to the React frontend would require adding one (e.g. FastAPI).
