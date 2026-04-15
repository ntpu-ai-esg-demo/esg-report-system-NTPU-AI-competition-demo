# ESG Report System — Frontend

React 19 + Vite 8 SPA for the NTPU AI Competition ESG Report Generation System.

## Stack

- **React 19** — UI
- **Vite 8** — build tool & dev server (port 5173)
- **Plain CSS** — custom RDS design system (no external UI library)

## Getting Started

```bash
npm install
npm run dev        # dev server at http://localhost:5173 (proxies /api → :8000)
npm run build      # production build → dist/
npm run preview    # preview production build
npm run lint       # ESLint
```

> The backend must be running on port 8000. See the root `README` for backend setup.

## App State Machine

```
upload
  │  POST /api/pipeline/run
  ▼
running          ← polls GET /api/pipeline/status/{id} every 3 s
  │  status == agent2_completed
  ▼
editing          ← user reviews / edits AI-generated paragraphs
  │  POST /api/pipeline/{id}/run-compliance
  ▼
compliance_running  ← polls same status endpoint
  │  status == completed
  ▼
results          ──(返回編輯)──▶ editing
  │  重新生成報告
  ▼
upload
```

Any stage can transition to `error` on API failure.

## Components

| Component | Description |
|---|---|
| `UploadForm` | Unified drag-drop zone (PDF + CSV/XLSX), company fields, model selector, indicator checkboxes |
| `ProgressView` | Progress bar, 3 agent status cards, live streaming of Agent2/3 records as they generate |
| `EditingView` | Per-record textareas with read-only gate + warning banner. Download `.txt`, trigger compliance (current edits or upload a revised `.txt`) |
| `ResultsView` | Report cards with compliance badges, passed/failed checkpoints, compliance score bar, info tooltips, download ZIP |

## Design System

All design tokens are defined as CSS custom properties in `src/index.css`.

```
Colour palette  teal (#4A8B8C) + earthy sand tones + warm off-white background
Spacing         4 px base scale: --space-1 (4px) … --space-16 (64px)
Typography      Noto Sans TC / PingFang TC; --text-xs (12px) … --text-2xl (28px)
Shadows         --shadow-sm, --shadow-md
Radii           --radius-sm (4px) … --radius-xl (16px)
```

Shared utility classes (available globally): `.btn`, `.btn--primary`, `.btn--secondary`, `.btn--sm`, `.section-card`, `.status-badge`, `.indicator-tag`, `.metric-code`.

## Project Structure

```
frontend/
├── public/
├── src/
│   ├── App.jsx          # state machine + API handlers
│   ├── App.css          # app shell layout
│   ├── index.css        # design system tokens + global utilities
│   ├── constants.js     # Chinese label maps (STATUS_LABELS, STAGE_STATUS_LABELS)
│   └── components/
│       ├── UploadForm.jsx / .css
│       ├── ProgressView.jsx / .css
│       ├── EditingView.jsx / .css
│       └── ResultsView.jsx / .css
├── index.html
├── vite.config.js       # dev proxy /api → http://localhost:8000
└── package.json
```

## Production Build

In production the React app is served as static files directly from FastAPI (`frontend/dist/` mounted at `/`). All `/api/*` routes still resolve to FastAPI handlers — no CORS configuration needed.

```bash
npm run build
# → dist/ is copied into the Docker image and served by uvicorn
```
