from __future__ import annotations
from typing import Any, Optional
from pydantic import BaseModel


class StageDetail(BaseModel):
    status: str  # "pending" | "running" | "done" | "error"
    duration_seconds: Optional[float] = None


class Agent1Result(BaseModel):
    page_locations: dict[str, Any]   # values: {"relevant_pages": [...], "is_disclosed": bool}
    compliance_facts: dict[str, Any]


class ErrorDetail(BaseModel):
    checkpoint_id: str
    type: str
    message: str
    suggestion: Optional[str] = None


class WarningDetail(BaseModel):
    checkpoint_id: str
    type: str
    message: str
    suggestion: Optional[str] = None


class Agent2Record(BaseModel):
    indicator: str
    metric_code: str
    topic: str
    company: str
    source_file: str = ""
    generated_text: str = ""
    generation_error: Optional[str] = None
    ground_truth_facts: dict[str, Any] = {}
    shadow_query: Optional[str] = None
    retrieved_style_source: Optional[str] = None
    retrieved_style_text: Optional[str] = None


class Agent3Record(BaseModel):
    indicator: str
    metric_code: str
    status: str  # "Pass" | "Fail"
    passed_checkpoints: list[str] = []
    failed_checkpoints: list[str] = []
    warnings: list[WarningDetail] = []
    errors: list[ErrorDetail] = []


class JobStatusResponse(BaseModel):
    job_id: str
    status: str
    current_stage: str
    progress_pct: int
    stages: dict[str, StageDetail]
    agent1_result: Optional[Agent1Result] = None
    agent2_records: list[Agent2Record] = []
    agent3_records: list[Agent3Record] = []
    error: Optional[str] = None
    company_id: str
    created_at: str
    completed_at: Optional[str] = None


class JobCreatedResponse(BaseModel):
    job_id: str
    status: str
    message: str
