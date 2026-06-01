"""
api/routers/pipeline.py

POST /pipeline/run                      — upload files + start pipeline job
GET  /pipeline/status/{job_id}          — poll for progress + partial results
GET  /pipeline/jobs                     — list recent jobs
POST /pipeline/{job_id}/run-compliance  — submit (possibly edited) agent2 records → run agent3
"""

import json
import time
import uuid
from typing import List, Optional
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, File, Form, HTTPException, UploadFile
from pydantic import BaseModel

from api.job_store import (
    append_agent2_record,
    append_agent3_record,
    clear_agent3_records,
    create_job,
    get_job,
    is_any_job_running,
    list_jobs,
    set_active_job,
    set_agent2_records,
    update_job,
)
from api.models.job import JobCreatedResponse, JobStatusResponse

router = APIRouter()

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
INPUT_DATA_DIR = PROJECT_ROOT / "input data"
OUTPUT_DIR = PROJECT_ROOT / "output"


def _clear_directories() -> None:
    """Delete all files in output/, input data/, and Agent1 stage caches before a fresh run."""
    for directory in (OUTPUT_DIR, INPUT_DATA_DIR):
        if directory.exists():
            for f in directory.iterdir():
                if f.is_file():
                    f.unlink()
    # Also clear Agent1 stage1/stage2 result caches so target_indicators is respected
    for cache_dir_name in ("stage1_results", "stage2_results"):
        cache_dir = PROJECT_ROOT / "Agent1" / cache_dir_name
        if cache_dir.exists():
            for f in cache_dir.iterdir():
                if f.is_file():
                    f.unlink()
            # Clear checkpoint subdirectory too
            ckpt_dir = cache_dir / "checkpoint"
            if ckpt_dir.exists():
                for f in ckpt_dir.iterdir():
                    if f.is_file():
                        f.unlink()


# ── Agent 1 + 2 background task ────────────────────────────────────────────���──

def _supplement_fact_db_from_pdf(
    fact_db: dict,
    company_name: str,
    pdf_stage2: dict,
) -> dict:
    """
    用 PDF stage2 layer1 的抽取結果補充 fact_db 裡缺少的主題。
    優先使用 CSV 資料（較精確），PDF 資料只補空缺，不覆蓋已有資料。
    """
    from pipeline.main import INDICATOR_META

    company_data = dict(fact_db.get(company_name, {}))

    for indicator, stage2_data in pdf_stage2.items():
        meta = INDICATOR_META.get(indicator)
        if not meta:
            continue
        topic = meta["topic"]
        if topic in company_data:
            continue  # CSV 已有此主題，不覆蓋

        layer1 = stage2_data.get("layer1", {}) if isinstance(stage2_data, dict) else {}
        facts: dict = {}
        for field_key, field_data in layer1.items():
            if field_key.startswith("_"):
                continue
            if not isinstance(field_data, dict):
                continue
            value = field_data.get("value")
            unit  = field_data.get("unit", "")
            if value is not None and value not in ("not_disclosed", "N/A"):
                label = f"{value} {unit}".strip() if unit else str(value)
                facts[field_key] = label

        if facts:
            company_data[topic] = facts

    if company_data:
        result = dict(fact_db)
        result[company_name] = company_data
        return result
    return fact_db


def run_pipeline_job(
    job_id: str,
    pdf_path: Optional[str],
    csv_path: Optional[str],
    pdf_original_name: Optional[str],
    csv_original_name: Optional[str],
    company_id: str,
    company_name: str,
    model: str,
    indicators: List[str],
    example_e: Optional[str] = None,
    example_s: Optional[str] = None,
    example_g: Optional[str] = None,
) -> None:
    """
    Runs Agent1 and Agent2 only.  Stops at status='agent2_completed' and waits
    for the user to review / edit the generated paragraphs before Agent3 runs.

    Runs as a sync function so FastAPI executes it in a thread pool,
    keeping the event loop free for status-poll requests during the run.
    """
    try:
        # ── Dynamic imports ───────────────────────────────────────────────────
        from Agent1.stage1_page_locator import build_client
        from Agent1.stage1_page_locator import run_single_pdf as s1_run
        from Agent1.stage2_content_extractor import run_single_pdf as s2_run
        from pipeline.csv_processor import process_csv
        from pipeline.main import INDICATOR_META
        from src.pipeline import ESGPipeline

        # ── Agent 1 — Stage 1 & 2: PDF extraction (skipped if no PDF) ──────────
        t0 = time.time()
        if pdf_path is not None:
            update_job(
                job_id,
                status="agent1_stage1_running",
                current_stage="Agent1 Stage1: Locating indicator pages in PDF",
                progress_pct=5,
            )
            client = build_client(model)
            s1_result = s1_run(
                pdf_path=pdf_path,
                company_id=company_id,
                company_name=company_name,
                industry="semiconductor",
                model=model,
                client=client,
            )
            update_job(
                job_id,
                status="agent1_stage2_running",
                current_stage="Agent1 Stage2: Extracting indicator content",
                progress_pct=15,
            )
            s2_result = s2_run(
                pdf_path=pdf_path,
                company_id=company_id,
                company_name=company_name,
                industry="semiconductor",
                model=model,
                client=client,
                stage1_result=s1_result,
                target_indicators=indicators,
            )
        else:
            update_job(
                job_id,
                status="agent1_stage2_running",
                current_stage="Agent1: No PDF provided, skipping extraction",
                progress_pct=15,
            )
            s1_result = {}
            s2_result = {"stage2": {}}

        # ── CSV processing (skipped if no CSV) ───────────────────────────────
        if csv_path is not None:
            csv_data = process_csv(csv_path, company_name)
        else:
            csv_data = {"fact_db": {}, "compliance_facts": {}}

        # Build agent1_output
        pdf_stage2 = s2_result.get("stage2", {})
        fact_db = _supplement_fact_db_from_pdf(
            fact_db=csv_data["fact_db"],
            company_name=company_name,
            pdf_stage2=pdf_stage2,
        )
        agent1_output = {
            "company_id": company_id,
            "company_name": company_name,
            "industry": "semiconductor",
            "source_pdf": pdf_original_name or "",
            "source_csv": csv_original_name or "",
            "fact_db": fact_db,
            "compliance_facts": csv_data["compliance_facts"],
            "pdf_stage2": pdf_stage2,
        }

        OUTPUT_DIR.mkdir(exist_ok=True)
        with open(OUTPUT_DIR / "agent1_output.json", "w", encoding="utf-8") as f:
            json.dump(agent1_output, f, ensure_ascii=False, indent=2)

        agent1_duration = time.time() - t0
        update_job(
            job_id,
            stages_agent1_done=agent1_duration,
            agent1_result={
                "page_locations": s1_result.get("stage1", {}),
                "compliance_facts": csv_data["compliance_facts"],
            },
            agent1_output_full=agent1_output,   # stored internally for Agent3 re-run
        )

        # ── De-identify per-dimension example paragraphs (before Agent2 loop) ─
        from Agent2.ESG_Report_Agent.src.deidentification_agent import DeidentificationAgent
        dim_examples = {"E": example_e, "S": example_s, "G": example_g}
        deidentified_styles: dict = {}
        for dim, raw_text in dim_examples.items():
            if raw_text and raw_text.strip():
                dim_label = {"E": "環境面", "S": "社會面", "G": "治理面"}[dim]
                update_job(
                    job_id,
                    status="agent2_running",
                    current_stage=f"Agent2: 去識別化{dim_label}範例段落",
                    progress_pct=38,
                )
                agent = DeidentificationAgent()
                deidentified_styles[dim] = agent.deidentify(raw_text.strip())

        # ── Agent 2 — per-indicator generation ───────────────────────────────
        all_codes: list[tuple[str, str, str]] = []
        for indicator in indicators:
            meta = INDICATOR_META[indicator]
            all_codes.append((indicator, meta["sasb_primary"], meta["topic"]))
            if meta["sasb_strategy"]:
                all_codes.append((indicator, meta["sasb_strategy"], meta["topic"]))
        total_a2 = len(all_codes)

        esg_pipeline = ESGPipeline(fact_db=agent1_output["fact_db"])
        agent2_records: list[dict] = []
        t1 = time.time()

        for k, (indicator, sasb_code, topic) in enumerate(all_codes, 1):
            update_job(
                job_id,
                status="agent2_running",
                current_stage=f"Agent2: Generating {indicator} ({sasb_code}) [{k}/{total_a2}]",
                progress_pct=40 + int((k - 1) / total_a2 * 30),
            )
            try:
                dimension = indicator[0]  # "E", "S", or "G"
                custom_style = deidentified_styles.get(dimension)
                if custom_style:
                    result = esg_pipeline.run_with_custom_style(
                        company_name=company_name,
                        topic=topic,
                        metric_code=sasb_code,
                        source_file=agent1_output["source_pdf"],
                        custom_style_text=custom_style,
                    )
                else:
                    result = esg_pipeline.run_proposed(
                        company_name=company_name,
                        topic=topic,
                        metric_code=sasb_code,
                        source_file=agent1_output["source_pdf"],
                    )
                record = {
                    "indicator": indicator,
                    "metric_code": sasb_code,
                    "topic": topic,
                    "company": company_name,
                    "source_file": agent1_output["source_pdf"],
                    "generated_text": result["generated_text"],
                    "ground_truth_facts": result.get("ground_truth_facts", {}),
                    "shadow_query": result.get("shadow_query"),
                    "retrieved_style_source": result.get("retrieved_style_source"),
                    "retrieved_style_text": result.get("retrieved_style_text"),
                }
            except Exception as gen_exc:
                record = {
                    "indicator": indicator,
                    "metric_code": sasb_code,
                    "topic": topic,
                    "company": company_name,
                    "source_file": agent1_output["source_pdf"],
                    "generated_text": "",
                    "generation_error": str(gen_exc),
                    "ground_truth_facts": {},
                    "shadow_query": None,
                    "retrieved_style_source": None,
                    "retrieved_style_text": None,
                }
            agent2_records.append(record)
            append_agent2_record(job_id, record)

        with open(OUTPUT_DIR / "agent2_output.json", "w", encoding="utf-8") as f:
            json.dump(agent2_records, f, ensure_ascii=False, indent=2)
        update_job(job_id, stages_agent2_done=time.time() - t1)

        # ── Pause — wait for user to review / edit before Agent3 ────────────��
        update_job(
            job_id,
            status="agent2_completed",
            current_stage="等待確認生成內容",
            progress_pct=70,
        )

    except Exception as exc:
        update_job(
            job_id,
            status="failed",
            current_stage=f"Failed at: {get_job(job_id).get('current_stage', 'unknown')}",
            error=str(exc),
            completed_at=datetime.now().isoformat(),
        )
        raise
    finally:
        set_active_job(None)


# ── Agent 3 background task (triggered by run-compliance endpoint) ───────��─────

def run_agent3_job(job_id: str) -> None:
    """
    Runs Agent3 compliance verification using the current agent2_records
    (which may include user edits), then generates the pipeline report.
    """
    try:
        from Agent3.compliance_agent import ComplianceAgent
        from pipeline.main import generate_pipeline_report

        job = get_job(job_id)
        agent2_records = job["agent2_records"]
        agent1_output = job["agent1_output_full"]
        compliance_facts = agent1_output["compliance_facts"]

        checklist_path = PROJECT_ROOT / "Agent3" / "compliance_checklist.json"
        compliance_agent = ComplianceAgent(str(checklist_path))
        total_a3 = len(agent2_records)

        agent3_records: list[dict] = []
        t2 = time.time()

        for k, record in enumerate(agent2_records, 1):
            metric_code = record["metric_code"]
            update_job(
                job_id,
                status="agent3_running",
                current_stage=(
                    f"Agent3: Verifying {record['indicator']} ({metric_code}) [{k}/{total_a3}]"
                ),
                progress_pct=70 + int((k - 1) / total_a3 * 25),
            )
            gt = compliance_facts.get(metric_code, {}).copy()
            gt["source_file"] = record["source_file"]
            verification = compliance_agent.run(
                {
                    "generated_text": record["generated_text"],
                    "metric_code": metric_code,
                    "ground_truth_data": gt,
                    "company": record["company"],
                }
            )
            a3_record = {
                "indicator": record["indicator"],
                "metric_code": metric_code,
                "status": verification.get("status"),
                "passed_checkpoints": verification.get("passed_checkpoints", []),
                "failed_checkpoints": verification.get("failed_checkpoints", []),
                "warnings": verification.get("warnings", []),
                "errors": verification.get("errors", []),
            }
            agent3_records.append(a3_record)
            append_agent3_record(job_id, a3_record)

        with open(OUTPUT_DIR / "agent3_output.json", "w", encoding="utf-8") as f:
            json.dump(agent3_records, f, ensure_ascii=False, indent=2)
        update_job(job_id, stages_agent3_done=time.time() - t2)

        # ── Consolidate and save pipeline_report.json ─────────────────────────
        generate_pipeline_report(agent1_output, agent2_records, agent3_records)

        update_job(
            job_id,
            status="completed",
            current_stage="Pipeline complete",
            progress_pct=100,
            completed_at=datetime.now().isoformat(),
        )

    except Exception as exc:
        update_job(
            job_id,
            status="failed",
            current_stage=f"Failed at: {get_job(job_id).get('current_stage', 'unknown')}",
            error=str(exc),
            completed_at=datetime.now().isoformat(),
        )
        raise
    finally:
        set_active_job(None)


# ── Endpoints ─────────────────────────────────────────────────────────────────

_VALID_INDICATORS = {"E1", "E2", "E3", "E4", "S1", "S2", "S3", "S4", "G1", "G2", "G3", "G4"}

@router.post("/pipeline/run", response_model=JobCreatedResponse, status_code=202)
async def run_pipeline(
    background_tasks: BackgroundTasks,
    company_id: str = Form(...),
    company_name: str = Form(...),
    model: str = Form("claude-sonnet-4-6"),
    indicators: str = Form('["E1","E2","E3"]'),
    example_e: Optional[str] = Form(None),
    example_s: Optional[str] = Form(None),
    example_g: Optional[str] = Form(None),
    pdf_file: Optional[UploadFile] = File(None),
    csv_file: Optional[UploadFile] = File(None),
) -> JobCreatedResponse:
    # At least one file required
    if pdf_file is None and csv_file is None:
        raise HTTPException(status_code=400, detail="At least one file (PDF or CSV) must be uploaded")

    # Validate file extensions when provided
    if pdf_file is not None and not (pdf_file.filename or "").lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="pdf_file must be a PDF (.pdf)")
    if csv_file is not None and not any(
        (csv_file.filename or "").lower().endswith(ext) for ext in (".csv", ".xlsx")
    ):
        raise HTTPException(status_code=400, detail="csv_file must be a CSV (.csv) or Excel (.xlsx)")

    # Parse and validate indicators
    try:
        indicator_list: List[str] = json.loads(indicators)
    except (json.JSONDecodeError, TypeError):
        raise HTTPException(status_code=400, detail="indicators must be a valid JSON array of strings")
    if not indicator_list:
        raise HTTPException(status_code=400, detail="At least one indicator must be selected")
    unsupported = [i for i in indicator_list if i not in _VALID_INDICATORS]
    if unsupported:
        raise HTTPException(status_code=400, detail=f"Unsupported indicators: {unsupported}")

    # Single-job gate
    if is_any_job_running():
        raise HTTPException(
            status_code=409,
            detail="A pipeline job is already in progress. Wait for it to complete.",
        )

    # Clear previous run's files before starting fresh
    _clear_directories()

    INPUT_DATA_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    job_id = str(uuid.uuid4())

    # Save only the files that were actually uploaded
    pdf_save_path: Optional[str] = None
    pdf_original_name: Optional[str] = None
    if pdf_file is not None:
        _p = INPUT_DATA_DIR / f"{job_id}_input.pdf"
        _p.write_bytes(await pdf_file.read())
        pdf_save_path = str(_p)
        pdf_original_name = pdf_file.filename or f"{job_id}_input.pdf"

    csv_save_path: Optional[str] = None
    csv_original_name: Optional[str] = None
    if csv_file is not None:
        _c = INPUT_DATA_DIR / f"{job_id}_input.csv"
        _c.write_bytes(await csv_file.read())
        csv_save_path = str(_c)
        csv_original_name = csv_file.filename or f"{job_id}_input.csv"

    # Create job and enqueue background task
    create_job(job_id, company_id)
    set_active_job(job_id)
    background_tasks.add_task(
        run_pipeline_job,
        job_id=job_id,
        pdf_path=pdf_save_path,
        csv_path=csv_save_path,
        pdf_original_name=pdf_original_name,
        csv_original_name=csv_original_name,
        company_id=company_id,
        company_name=company_name,
        model=model,
        indicators=indicator_list,
        example_e=example_e or None,
        example_s=example_s or None,
        example_g=example_g or None,
    )

    return JobCreatedResponse(
        job_id=job_id,
        status="queued",
        message=f"Pipeline started. Poll /api/pipeline/status/{job_id} for progress.",
    )


class ComplianceRunRequest(BaseModel):
    records: list[dict]  # [{metric_code: str, generated_text: str}, ...]


@router.post("/pipeline/{job_id}/run-compliance", status_code=202)
async def run_compliance(
    job_id: str,
    body: ComplianceRunRequest,
    background_tasks: BackgroundTasks,
) -> dict:
    """
    Accept (possibly edited) agent2 records and kick off Agent3.
    Can be called after agent2_completed or after a previous completed run
    (allowing the user to re-edit and re-verify).
    """
    job = get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail=f"Job not found: {job_id}")
    if job["status"] not in ("agent2_completed", "completed"):
        raise HTTPException(
            status_code=409,
            detail=f"Cannot run compliance from status '{job['status']}'. "
                   "Expected 'agent2_completed' or 'completed'.",
        )
    if job.get("agent1_output_full") is None:
        raise HTTPException(
            status_code=500,
            detail="Agent1 output not available. Re-run the full pipeline.",
        )

    # Apply the edited generated_text values to the stored agent2_records
    edit_map = {r["metric_code"]: r["generated_text"] for r in body.records}
    updated_records = [
        {**rec, "generated_text": edit_map.get(rec["metric_code"], rec["generated_text"])}
        for rec in job["agent2_records"]
    ]
    set_agent2_records(job_id, updated_records)

    # Also persist updated agent2 output
    OUTPUT_DIR.mkdir(exist_ok=True)
    with open(OUTPUT_DIR / "agent2_output.json", "w", encoding="utf-8") as f:
        json.dump(updated_records, f, ensure_ascii=False, indent=2)

    # Reset agent3 state and re-activate the job gate
    clear_agent3_records(job_id)
    update_job(
        job_id,
        status="agent3_running",
        current_stage="合規驗證中",
        progress_pct=70,
        completed_at=None,
        error=None,
    )
    set_active_job(job_id)
    background_tasks.add_task(run_agent3_job, job_id)

    return {"job_id": job_id, "status": "agent3_running"}


@router.get("/pipeline/status/{job_id}", response_model=JobStatusResponse)
async def get_pipeline_status(job_id: str) -> JobStatusResponse:
    job = get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail=f"Job not found: {job_id}")
    return JobStatusResponse(**job)


@router.get("/pipeline/jobs")
async def list_pipeline_jobs() -> dict:
    return {"jobs": list_jobs(limit=10)}
