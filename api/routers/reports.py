"""
api/routers/reports.py

GET /reports/{company_id}           — return full pipeline_report.json
GET /reports/{company_id}/download  — download ZIP containing:
                                        1. {company_id}_報告書.txt   — plain-text generated paragraphs
                                        2. {company_id}_合規報告.json — report content + compliance results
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


def _load_report() -> dict:
    report_path = OUTPUT_DIR / "pipeline_report.json"
    if not report_path.exists():
        raise HTTPException(status_code=404, detail="No report found. Run the pipeline first.")
    try:
        return json.loads(report_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        raise HTTPException(status_code=500, detail="Report file is corrupted or unreadable.")


def _build_txt(meta: dict, agent2_records: list[dict]) -> bytes:
    """Plain-text report: company header + one paragraph per indicator."""
    company_name = meta.get("company_name", meta.get("company_id", ""))
    generated_at = meta.get("generated_at", "")
    sep = "─" * 60

    lines = [
        f"{company_name}  ESG 永續報告書",
        f"生成時間：{generated_at}　　標準：SASB TC-SC",
        sep,
        "",
    ]
    for r in agent2_records:
        lines.append(f"【{r.get('indicator', '')} — {r.get('metric_code', '')}】{r.get('topic', '')}")
        lines.append("")
        lines.append(r.get("generated_text", ""))
        lines.append("")
        lines.append(sep)
        lines.append("")

    return "\n".join(lines).encode("utf-8")


def _build_compliance_json(meta: dict, agent2_records: list[dict], agent3_records: list[dict]) -> bytes:
    """Structured JSON combining generated text and compliance results per indicator."""
    a3_map = {r["metric_code"]: r for r in agent3_records}

    indicators = []
    for r in agent2_records:
        mc = r.get("metric_code", "")
        a3 = a3_map.get(mc)
        indicators.append({
            "indicator":      r.get("indicator", ""),
            "metric_code":    mc,
            "topic":          r.get("topic", ""),
            "generated_text": r.get("generated_text", ""),
            "compliance": {
                "status":              a3.get("status")              if a3 else None,
                "passed_checkpoints":  a3.get("passed_checkpoints",  a3.get("passed",  [])) if a3 else [],
                "failed_checkpoints":  a3.get("failed_checkpoints",  a3.get("failed",  [])) if a3 else [],
                "warnings":            a3.get("warnings",  [])       if a3 else [],
                "errors":              a3.get("errors",    [])        if a3 else [],
            } if a3 else None,
        })

    payload = {"meta": meta, "indicators": indicators}
    return json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")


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
    meta = data.get("meta", {})
    report_company = meta.get("company_id", "")
    if report_company.upper() != company_id.upper():
        raise HTTPException(
            status_code=404,
            detail=f"Report not found for company_id: {company_id}",
        )

    agent2_records = data.get("agent2", {}).get("records", [])
    agent3_records = data.get("agent3", {}).get("records", [])

    txt_bytes      = _build_txt(meta, agent2_records)
    combined_bytes = _build_compliance_json(meta, agent2_records, agent3_records)

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(f"{company_id}_報告書.txt",   txt_bytes)
        zf.writestr(f"{company_id}_合規報告.json", combined_bytes)
    buf.seek(0)

    return StreamingResponse(
        buf,
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="{company_id}_esg_report.zip"'
        },
    )
