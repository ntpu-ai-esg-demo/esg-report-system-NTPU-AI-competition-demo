"""
api/main.py
FastAPI application entry point for the ESG Report System.

Start with:
    uvicorn api.main:app --host 0.0.0.0 --port 8000 --reload
"""

import sys
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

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

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)

app.include_router(pipeline_router.router, prefix="/api")
app.include_router(reports_router.router, prefix="/api")


# ── Health check ──────────────────────────────────────────────────────────────

@app.get("/api/health")
async def health() -> dict:
    return {"status": "ok", "timestamp": datetime.now().isoformat()}
