> [繁體中文版](README.zh-TW.md)

# Multi-Agent ESG Report Generation & Compliance Verification System
### Multi-Agent 驅動之自動化 ESG 報告書生成與合規驗證系統

A full-stack system that automates the drafting and compliance verification of corporate ESG sustainability reports. Given a company's annual report PDF and/or ESG data CSV, the system produces publication-quality IFRS-aligned paragraphs, runs a rule-based compliance audit, and lets users edit and export a clean final report — all without leaving the browser.

Demo video: https://youtu.be/QBRo-tYjudw?si=dY7jPoMCba0cq4TD 

---

## Background

Taiwan's Financial Supervisory Commission (FSC) has mandated listed companies to adopt **IFRS S1/S2** sustainability disclosure standards. Traditional report preparation faces three critical pain points:

| Pain Point | Description |
|---|---|
| **Data fragmentation** | ESG data is scattered across PDF reports, factory CSVs, and internal documents — manual consolidation is slow and error-prone |
| **Inconsistent writing** | Cross-department authoring leads to mismatched tone and difficulty converting hard numbers into standards-compliant qualitative descriptions |
| **Compliance barrier** | IFRS standards are complex; misinterpretation risks greenwashing liability and reputational damage |

---

## System Architecture

The system uses a **three-agent RAG pipeline** that decomposes the reporting workflow into specialist modules:

```
 Input                  Core Agent Modules                           Output
─────────  ───────────────────────────────────────────────────  ──────────────
PDF Report  ┌─ Agent 1: Data Retrieval ───────────────────────┐
CSV Data    │  Page Locator   → maps 12 IFRS indicators to     │
(either or  │                   relevant PDF pages             │  Structured
 both)      │  Data Extractor → extracts quantitative (L1) +   │  JSON Facts
            │                   qualitative (L2) fields        │
            └─────────────────────────┬───────────────────────┘
                                      │
Style KB    ┌─ Agent 2: Generation ───▼───────────────────────┐  Report
(Gemini     │  Deidentification  → strips company details from │  Draft
 embeds)    │                      user-supplied example paras │  (250–350 w
            │  Shadow Query Agent→ semantic fact description   │   Chinese)
            │  Style Retriever   → cosine-search style KB      │
            │  Generation Agent  → Claude drafts paragraph     │
            └─────────────────────────┬───────────────────────┘
                                      │
IFRS        ┌─ Agent 3: Compliance ───▼───────────────────────┐  Compliance
Checklist   │  Semantic Extractor → Claude parses output       │  Report
            │  Logic Verifier    → rule engine checks:        │  (Pass/Fail
            │    [T] Completeness · [G] Accuracy · [H] Halluc │   per item)
            └─────────────────────────────────────────────────┘
```

### Agent Details

**Agent 1 — Data Retrieval**
- `stage1_page_locator.py` — Batches PDF pages (25/call) and maps 12 IFRS indicators (E1–E4, S1–S4, G1–G4) to page numbers. Supports checkpoint/resume.
- `stage2_content_extractor.py` — Extracts quantitative (Layer 1) and qualitative (Layer 2) structured fields per indicator as JSON.
- `pipeline/csv_processor.py` — Parses Taiwan Stock Exchange ESG CSV into `fact_db` (for Agent 2) and `compliance_facts` (ground truth for Agent 3).
- PDF and CSV are both optional; at least one must be provided. If only PDF is uploaded, Layer 1 values are merged into `fact_db` for indicators missing CSV data.

**Agent 2 — Report Generation**
- `DeidentificationAgent` — If the user supplies example paragraphs (per E/S/G dimension), strips company-identifying details so they can be safely used as one-shot style templates.
- `ShadowQueryAgent` — Converts raw fact values into a 1–2 sentence semantic description of the company's ESG profile.
- `StyleRetriever` — Embeds the shadow query using Gemini `gemini-embedding-2` (free tier) and cosine-searches a pre-built style knowledge base for a stylistically similar reference paragraph.
- `GenerationAgent` — Prompts Claude Sonnet with facts + style template + SASB-specific guidance to produce a 250–350 word Chinese report paragraph.

**Agent 3 — Compliance Verification**
- `SemanticExtractor` — Claude parses the generated text back into structured fields.
- `LogicVerifier` — Python rule engine checks three dimensions against ground truth:
  - **[T] Completeness** — required fields present, correct units and citations
  - **[G] Accuracy** — numerical values match source data within tolerance
  - **[H] Hallucination** — no unauthorised metrics introduced

---

## Supported Indicators

All 12 IFRS/SASB/GRI indicators are supported. The API user selects which to generate; the CLI defaults to E1/E2/E3.

| Code | Standard Code | Topic |
|------|---------------|-------|
| E1 | TC-SC-110a.1 / TC-SC-110a.2 | GHG Emissions (溫室氣體排放) |
| E2 | TC-SC-130a.1 | Energy Management (能源管理) |
| E3 | TC-SC-140a.1 | Water Management (水資源管理) |
| E4 | TC-SC-150a.1 | Waste Management (廢棄物管理) |
| S1 | TC-SC-320a.1 | Occupational Health & Safety (職業健康安全) |
| S2 | TC-SC-330a.1 | Talent Development & Retention (人才培育留任) |
| S3 | GRI-405-1 | Diversity, Equity & Inclusion (多元平等共融) |
| S4 | TC-SC-430a.1 | Supply Chain Labor Standards (供應鏈勞動標準) |
| G1 | GRI-405-1b | Board Diversity (董事會多元性) |
| G2 | GRI-205-3 | Business Ethics & Anti-Corruption (商業道德反貪腐) |
| G3 | TCFD-Scenario | Risk Management & Climate Scenarios (風險管理與氣候情境) |
| G4 | GRI-418-1 | Information Security & Privacy (資訊安全與隱私保護) |

---

## Quick Start

### Prerequisites

- Python 3.10+
- Node.js 18+
- API keys for **Anthropic** (Claude) and **Google** (Gemini embeddings)

### 1. Environment

```bash
# Clone and enter the repo
git clone <repo-url>
cd esg-report-system-NTPU-AI-competition-demo

# Create .env at project root
cp .env.example .env
# Fill in ANTHROPIC_API_KEY and GOOGLE_API_KEY
```

### 2. Backend

```bash
# Install Python dependencies
pip install -r requirements.txt

# Start FastAPI server (port 8000, auto-reload)
uvicorn api.main:app --host 0.0.0.0 --port 8000 --reload
```

### 3. Frontend

```bash
cd frontend
npm install
npm run dev     # dev server at http://localhost:5173
```

Open **http://localhost:5173** — the frontend proxies all `/api/*` calls to the backend.

---

## User Workflow

```
① Upload         Upload company PDF and/or ESG CSV, enter company name/ID,
                 select model, choose target indicators (any of E1–E4, S1–S4,
                 G1–G4), and optionally paste example paragraphs per
                 dimension (E / S / G) for one-shot style matching.

② Running        System runs Agent 1 (PDF extraction + CSV parsing) →
                 Agent 2 (paragraph generation) with a live progress bar
                 and per-indicator status cards.

③ Editing        Review AI-generated paragraphs; edit inline. A warning
                 is shown before overwriting the original output.

④ Compliance     Trigger Agent 3 compliance verification on the current
                 (possibly edited) paragraphs.

⑤ Results        View Pass/Fail badges, compliance score, and passed/failed
                 checkpoints per indicator. "返回編輯" allows unlimited
                 re-runs with new edits.

⑥ Final Report   Open the rich-text editor: pre-filled with company title
                 and one section per topic. Edit freely with the TipTap
                 toolbar (bold, italic, underline, strikethrough, headings,
                 lists, alignment, text colour, images with drag-to-resize,
                 blockquote, links, undo/redo). Click "匯出 PDF" to print
                 a clean submission-ready PDF — no system metadata included.
```

---

## API Reference

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/api/health` | Health check |
| `POST` | `/api/pipeline/run` | Upload files, select indicators, start pipeline (returns `job_id`) |
| `GET` | `/api/pipeline/status/{job_id}` | Poll job state + partial results (3 s interval) |
| `POST` | `/api/pipeline/{job_id}/run-compliance` | Trigger Agent 3 with edited records |
| `GET` | `/api/pipeline/jobs` | List recent jobs |
| `GET` | `/api/reports/{company_id}` | Fetch full `pipeline_report.json` |
| `GET` | `/api/reports/{company_id}/download` | Download ZIP (4 JSON output files) |

Full specification: [API spec.md](API%20spec.md)

---

## Project Structure

```
├── api/                          FastAPI backend
│   ├── main.py                   App factory, CORS, SPA static file mount
│   ├── job_store.py              In-memory job state, single-job concurrency gate
│   ├── models/                   Pydantic schemas (job, report)
│   └── routers/                  pipeline.py, reports.py
│
├── pipeline/
│   ├── main.py                   CLI entry point; INDICATOR_META + DEMO_INDICATORS
│   └── csv_processor.py          Taiwan Stock Exchange ESG CSV parser
│
├── Agent1/                       PDF page localization + content extraction
│   ├── stage1_page_locator.py
│   ├── stage2_content_extractor.py
│   └── demo_field_specs.json     Field definitions for all 12 indicators
│
├── Agent2/ESG_Report_Agent/      Modular RAG generation pipeline
│   └── src/
│       ├── pipeline.py           Main orchestrator
│       ├── deidentification_agent.py  Strips company details from example paras
│       ├── shadow_query_agent.py
│       ├── style_retriever.py    Gemini gemini-embedding-2 + cosine search
│       └── generation_agent.py   Claude Sonnet paragraph generation
│
├── Agent3/                       SASB compliance verification
│   ├── compliance_agent.py
│   └── compliance_checklist.json Rules for all 12 indicators
│
├── style_kb/                     Pre-computed Gemini embedding knowledge base
│   └── style_kb_2026.04.07.json
│
├── frontend/                     React 19 + Vite 8 SPA
│   └── src/
│       ├── App.jsx               6-state machine (upload → running → editing →
│       │                          compliance_running → results → final_report)
│       ├── index.css             Design system (CSS custom properties)
│       └── components/
│           ├── UploadForm.jsx    File upload, company fields, indicator selector,
│           │                      example paragraph textareas
│           ├── ProgressView.jsx  Live progress bar + agent status cards
│           ├── EditingView.jsx   Paragraph review and inline editing
│           ├── ResultsView.jsx   Compliance badges and score summary
│           └── FinalReportView.jsx  TipTap rich-text editor + print-to-PDF
│
├── Dockerfile                    Two-stage build (Node → Python)
├── render.yaml                   Render.com deployment config
├── .env.example                  Required environment variables
└── CLAUDE.md                     Developer guide for Claude Code
```

---

## Deployment (Render)

The app is containerised as a single service — FastAPI serves both the API and the built React frontend.

```bash
# Test locally with Docker
docker build -t esg-report-system .
docker run -p 8000:8000 --env-file .env esg-report-system
# → http://localhost:8000
```

To deploy to **Render.com**:
1. Push to GitHub
2. Create a new **Web Service**, connect the repo — Render auto-detects `render.yaml`
3. Set `ANTHROPIC_API_KEY` and `GOOGLE_API_KEY` in the Render **Environment** tab
4. Deploy

---

## Environment Variables

| Variable | Required | Purpose |
|---|---|---|
| `ANTHROPIC_API_KEY` | Yes | Claude — Agent 1 page localization, Agent 2 paragraph generation, Agent 3 compliance parsing |
| `GOOGLE_API_KEY` | Yes | Gemini `gemini-embedding-2` — Agent 2 style retrieval (free tier) |
| `CORS_ORIGINS` | No | Comma-separated extra origins for production CORS |

---

## Competitive Positioning

| Dimension | Traditional / Consultant | General AI (ChatGPT) | ESG Data Platforms | **This System** |
|---|---|---|---|---|
| Processing speed | Very slow | Fast | Medium | **Fully automated** |
| Data traceability | Difficult | None (hallucination-prone) | Partial | **Every sentence traceable** |
| Writing style | High-cost | Generic tone | No generation | **Custom ICL style matching + one-shot** |
| Compliance checking | Manual review | No rule checking | Template fill | **Built-in 3-dimension rule engine** |
| Report editing | External tools | Copy-paste | None | **Integrated rich-text editor + PDF export** |

---

## Future Roadmap

1. **Multimodal document processing (VLM)** — automate recognition of scanned utility bills, invoices, and complex tables
2. **Extended indicators** — TNFD (nature-related) and social indicators; industry-specific logic for finance and petrochemicals
3. **On-premise private deployment** — lightweight local model option for enterprises with ESG data security requirements

---
## Copyright Notice

Copyright (c) 2026 Ting-Chi Wang, Bor-Jen Chen. All rights reserved.

This repository is published under **No License (All Rights Reserved)**. The source code, documentation, and associated assets are provided solely for public viewing, portfolio demonstration, and educational review. 

**Strictly prohibited actions include:**
* Any form of copying, downloading, modification, or distribution.
* Commercial utilization or monetization of any part of this project.
* Utilizing this code for training, fine-tuning, or developing Artificial Intelligence (AI) models.

For detailed terms, please refer to the full [LICENSE](./LICENSE) file.

