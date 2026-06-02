> [繁體中文版](README.zh-TW.md)

# ESG Report System — Frontend

React 19 + Vite 8 SPA for the NTPU AI Competition ESG Report Generation System.

## Stack

| Layer | Technology |
|---|---|
| UI framework | React 19 |
| Build tool | Vite 8 (dev server port 5173) |
| Rich-text editor | TipTap v2 (StarterKit + Underline + Link + TextAlign + Color + TextStyle + custom ResizableImage) |
| Styling | Plain CSS — custom design system, no external UI library |
| Fonts | Noto Sans TC (`@fontsource/noto-sans-tc`) |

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
running              ← polls GET /api/pipeline/status/{id} every 3 s
  │  status === 'agent2_completed'
  ▼
editing              ← user reviews / edits AI-generated paragraphs
  │  POST /api/pipeline/{id}/run-compliance
  ▼
compliance_running   ← polls same status endpoint
  │  status === 'completed'
  ▼
results              ──(返回編輯)──▶ editing
  │  編輯並匯出正式報告
  ▼
final_report         ← TipTap rich-text editor, print-to-PDF export
  │  返回首頁 / 重新生成報告
  ▼
upload
```

Any stage can transition to `error` on API failure. The header home button is available on all non-upload views (via the step strip or header icon).

## Components

| Component | Description |
|---|---|
| `UploadForm` | PDF + CSV file pickers (both optional; at least one required), company name/ID fields, model selector, indicator checkboxes (E1–E4, S1–S4, G1–G4), optional example paragraph textareas per E/S/G dimension |
| `ProgressView` | Progress bar, 3 agent status cards, live Agent 2/3 record streaming |
| `EditingView` | Per-record textareas with read-only gate + warning banner; trigger compliance |
| `ResultsView` | Report cards with Pass/Fail badges, compliance score, checkpoint details |
| `FinalReportView` | TipTap rich-text editor pre-filled from agent2 output; toolbar; print-to-PDF |

### FinalReportView Toolbar

| Group | Buttons |
|---|---|
| Link | insert/edit hyperlink |
| Formatting | **B** bold · *I* italic · U underline · ~~S~~ strikethrough · **A** text colour |
| Headings | H1 · H2 · H3 |
| Lists | bullet · ordered |
| Content | blockquote · insert image (local file upload; drag corners to resize) |
| Alignment | dropdown → left / centre / right |
| History | undo · redo |

**PDF export** — `window.print()` with a `@media print` stylesheet that hides all chrome and renders only the clean report content (no compliance metadata, SASB codes, or system UI).

## Design System

All design tokens live in `src/index.css` as CSS custom properties.

```
Colour      teal primary (#4A8B8C) · earthy sand tones · warm off-white background
Spacing     4 px base — --space-1 (4 px) … --space-16 (64 px)
Typography  Noto Sans TC; --text-2xs (10 px) … --text-4xl (48 px)
Shadows     --shadow-xs / sm / md / lg / xl
Radii       --radius-sm (4 px) … --radius-full (9999 px)
Z-index     --z-base / sticky / modal / toast
```

Shared classes (global): `.btn` / `.btn--primary` / `.btn--secondary` / `.btn--sm` / `.btn--lg` · `.section-card` · `.container`

The `--header-height` variable is set dynamically via JavaScript (`offsetHeight` measurement on mount + resize) and consumed by `FinalReportView`'s sticky toolbar.

## Project Structure

```
frontend/
├── public/
│   └── fonts/                    NotoSansTC-Regular/Bold .woff2 (for PDF)
├── src/
│   ├── App.jsx                   6-state machine + API handlers
│   ├── App.css                   App shell — header, step strip, main, error view
│   ├── index.css                 Design system tokens + global utilities
│   ├── constants.js              Chinese label maps (STATUS_LABELS, etc.)
│   └── components/
│       ├── UploadForm.jsx / .css
│       ├── ProgressView.jsx / .css
│       ├── EditingView.jsx / .css
│       ├── ResultsView.jsx / .css
│       └── FinalReportView.jsx / .css   TipTap editor + print export
├── index.html
├── vite.config.js                dev proxy /api → http://localhost:8000
└── package.json
```

## Key Dependencies

```json
"@tiptap/react":                   rich-text editor framework
"@tiptap/starter-kit":             bold, italic, headings, lists, undo/redo, …
"@tiptap/extension-underline":     underline mark
"@tiptap/extension-link":          hyperlink mark
"@tiptap/extension-text-align":    paragraph/heading alignment
"@tiptap/extension-text-style":    inline style wrapper (required by Color)
"@tiptap/extension-color":         text colour via <span style="color:…">
"@tiptap/extension-image":         base image node (extended with drag-resize)
"@fontsource/noto-sans-tc":        Traditional Chinese font (CJK print support)
```

## API Integration

All requests go through the Vite proxy (`/api → http://localhost:8000`). The main flows:

| Action | Request |
|--------|---------|
| Start pipeline | `POST /api/pipeline/run` (multipart/form-data) |
| Poll progress | `GET /api/pipeline/status/{job_id}` every 3 s |
| Submit edited paragraphs | `POST /api/pipeline/{job_id}/run-compliance` (JSON) |
| Download results | `GET /api/reports/{company_id}/download` |

See [../API spec.md](../API%20spec.md) for full endpoint reference.

## Production Build

In production the React app is served as static files directly from FastAPI (`frontend/dist/` mounted at `/`). All `/api/*` routes resolve to FastAPI handlers — no extra CORS configuration needed.

```bash
npm run build
# → dist/ is copied into the Docker image and served by uvicorn
```
