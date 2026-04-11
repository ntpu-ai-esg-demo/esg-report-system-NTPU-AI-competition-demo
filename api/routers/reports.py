"""
api/routers/reports.py

GET /reports/{company_id}           — return full pipeline_report.json
GET /reports/{company_id}/download  — download ZIP of all output files
"""

import io
import json
import zipfile
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import ValidationError

from api.models.report import PipelineReportResponse

router = APIRouter()

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
OUTPUT_DIR = PROJECT_ROOT / "output"

_OUTPUT_FILES = [
    "agent1_output.json",
    "agent2_output.json",
    "agent3_output.json",
    "pipeline_report.json",
]


def _load_report() -> dict:
    report_path = OUTPUT_DIR / "pipeline_report.json"
    if not report_path.exists():
        raise HTTPException(status_code=404, detail="No report found. Run the pipeline first.")
    try:
        return json.loads(report_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        raise HTTPException(status_code=500, detail="Report file is corrupted or unreadable.")


@router.get("/reports/{company_id}", response_model=PipelineReportResponse)
async def get_report(company_id: str) -> PipelineReportResponse:
    data = _load_report()
    report_company = data.get("meta", {}).get("company_id", "")
    if report_company.upper() != company_id.upper():
        raise HTTPException(
            status_code=404,
            detail=f"Report not found for company_id: {company_id}",
        )
    try:
        return PipelineReportResponse(**data)
    except ValidationError as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Report schema mismatch ({exc.error_count()} error(s)). "
                   "Re-run the pipeline to regenerate the report.",
        ) from exc


@router.get("/reports/{company_id}/download")
async def download_report(company_id: str) -> StreamingResponse:
    data = _load_report()
    report_company = data.get("meta", {}).get("company_id", "")
    if report_company.upper() != company_id.upper():
        raise HTTPException(
            status_code=404,
            detail=f"Report not found for company_id: {company_id}",
        )

    # Build ZIP in memory
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for filename in _OUTPUT_FILES:
            file_path = OUTPUT_DIR / filename
            if file_path.exists():
                zf.write(file_path, arcname=filename)
    buf.seek(0)

    return StreamingResponse(
        buf,
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="{company_id}_esg_report.zip"'
        },
    )
