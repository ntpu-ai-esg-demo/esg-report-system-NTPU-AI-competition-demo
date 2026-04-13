"""
api/main.py
FastAPI application entry point for the ESG Report System.

Start with:
    uvicorn api.main:app --host 0.0.0.0 --port 8000 --reload
"""

import os
import sys
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

# ── sys.path setup — must happen before any pipeline/agent imports ─────────────
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "Agent2" / "ESG_Report_Agent"))

from api.routers import pipeline as pipeline_router
from api.routers import reports as reports_router


# ── Lifespan ──────────────────────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Ensure required directories exist
    (PROJECT_ROOT / "input data").mkdir(parents=True, exist_ok=True)
    (PROJECT_ROOT / "output").mkdir(parents=True, exist_ok=True)
    yield


# ── App factory ───────────────────────────────────────────────────────────────

app = FastAPI(
    title="ESG Report System API",
    version="1.0.0",
    description="FastAPI backend for the NTPU AI Competition ESG report generation pipeline.",
    lifespan=lifespan,
)

_extra_origins = [o for o in os.getenv("CORS_ORIGINS", "").split(",") if o]
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        *_extra_origins,
    ],
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)

app.include_router(pipeline_router.router, prefix="/api")
app.include_router(reports_router.router, prefix="/api")


# ── Health check ──────────────────────────────────────────────────────────────
# Must be registered BEFORE the StaticFiles mount; mounts match by prefix and
# would intercept /api/health if added first.

@app.get("/api/health")
async def health() -> dict:
    return {"status": "ok", "timestamp": datetime.now().isoformat()}


# ── SPA static files (production) ─────────────────────────────────────────────
# Mounted last so all /api/* routes above take priority.
# html=True serves index.html for any unmatched path (React client-side routing).
_dist_dir = PROJECT_ROOT / "frontend" / "dist"
if _dist_dir.exists():
    app.mount("/", StaticFiles(directory=str(_dist_dir), html=True), name="static")
