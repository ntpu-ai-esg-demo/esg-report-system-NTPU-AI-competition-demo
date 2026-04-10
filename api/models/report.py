"""
Pydantic models that mirror the structure of output/pipeline_report.json.
Fields use Optional / Any liberally because extracted data can be sparse.
"""
from __future__ import annotations
from typing import Any, Optional
from pydantic import BaseModel


# ── Agent 1 ───────────────────────────────────────────────────────────────────

class Layer1Field(BaseModel):
    value: Optional[Any] = None
    unit: Optional[str] = None
    source_page: Optional[int] = None
    raw_text: Optional[str] = None
    note: Optional[str] = None


class Layer2Field(BaseModel):
    answer: Optional[Any] = None   # bool | "N/A"
    evidence: Optional[str] = None
    source_page: Optional[int] = None


class Agent1Indicator(BaseModel):
    layer1: dict[str, Layer1Field] = {}
    layer2: dict[str, Layer2Field] = {}
    extraction_status: Optional[str] = None
    extractor_notes: Optional[str] = None


class Agent1Section(BaseModel):
    description: Optional[str] = None
    page_locations: dict[str, list[int]] = {}
    pdf_extracted: dict[str, Agent1Indicator] = {}
    csv_fact_db: dict[str, Any] = {}
    compliance_facts: dict[str, Any] = {}


# ── Agent 2 ───────────────────────────────────────────────────────────────────

class Agent2Record(BaseModel):
    indicator: str
    metric_code: str
    topic: str
    company: Optional[str] = None
    source_file: Optional[str] = None
    generated_text: str
    ground_truth_facts: dict[str, Any] = {}
    shadow_query: Optional[str] = None
    retrieved_style_source: Optional[str] = None
    retrieved_style_text: Optional[str] = None


class Agent2Section(BaseModel):
    description: Optional[str] = None
    records: list[Agent2Record] = []


# ── Agent 3 ───────────────────────────────────────────────────────────────────

class ErrorDetail(BaseModel):
    checkpoint_id: str
    type: str
    message: str
    suggestion: Optional[str] = None


class Agent3Record(BaseModel):
    indicator: str
    metric_code: str
    status: str  # "Pass" | "Fail"
    passed_checkpoints: list[str] = []
    failed_checkpoints: list[str] = []
    errors: list[ErrorDetail] = []


class Agent3Section(BaseModel):
    description: Optional[str] = None
    records: list[Agent3Record] = []
    overall_pass: Optional[bool] = None


# ── Meta & top-level report ───────────────────────────────────────────────────

class ReportMeta(BaseModel):
    generated_at: str
    company_id: str
    company_name: str
    industry: Optional[str] = None
    source_pdf: Optional[str] = None
    source_csv: Optional[str] = None
    demo_indicators: list[str] = []
    sasb_codes: list[str] = []


class PipelineReportResponse(BaseModel):
    meta: ReportMeta
    agent1: Agent1Section
    agent2: Agent2Section
    agent3: Agent3Section
