"""Typed schemas for C.O.R.E. agent recovery plans and turn results."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class RecoveryPart(BaseModel):
    part_number: str
    name: str = ""
    quantity: int = 1
    in_stock: bool = True
    available_quantity: int | None = None
    warehouse_location: str | None = None
    is_alternate: bool = False
    approval_ref: str | None = None


class RecoveryOption(BaseModel):
    name: str
    summary: str
    estimated_recovery_min: int
    safety_notes: str = ""
    compatibility_notes: str = ""
    availability_status: str = ""
    recommended: bool = False


class ExecutionStep(BaseModel):
    step: int
    instruction: str
    tool: str | None = None
    torque_nm: int | None = None
    completed: bool = False


class SourceReference(BaseModel):
    source_id: str
    title: str = ""
    type: str = "record"
    detail: str = ""


class RecoveryPlan(BaseModel):
    machine_id: str
    alarm_code: str
    finding: str
    matched_incident_number: int | None = None
    recommended_option: str
    estimated_recovery_min: int
    confidence_pct: int = Field(ge=0, le=100, default=90)
    loto_procedure_id: str = "E-12"
    parts: list[RecoveryPart] = Field(default_factory=list)
    options_compared: list[RecoveryOption] = Field(default_factory=list)
    steps: list[ExecutionStep] = Field(default_factory=list)
    sources: list[str] = Field(default_factory=list)
    considered_sources: list[str] = Field(default_factory=list)
    source_details: list[SourceReference] = Field(default_factory=list)
    draft_work_order_id: str | None = None
    requires_human_approval: bool = True


class ToolCallRecord(BaseModel):
    name: str
    args: dict[str, Any] = Field(default_factory=dict)
    response: dict[str, Any] | None = None


class AgentTurnResult(BaseModel):
    session_id: str
    reply: str
    needs_clarification: bool = False
    refused_unsafe_action: bool = False
    plan: RecoveryPlan | None = None
    tool_calls: list[ToolCallRecord] = Field(default_factory=list)
    sources: list[str] = Field(default_factory=list)
    elapsed_ms: int = 0
