from pydantic import BaseModel
from uuid import UUID
from datetime import datetime
from typing import Optional, List, Any
from app.models.observability import IncidentStatus, IncidentSeverity, FeedbackAction


class RankedCause(BaseModel):
    cause: str
    confidence: float
    evidence: str
    fix_command: Optional[str] = None


class IncidentResponse(BaseModel):
    id: UUID
    service_id: UUID
    service_name: str = ""
    status: IncidentStatus
    severity: IncidentSeverity
    llm_summary: Optional[str]
    ranked_causes: Optional[List[RankedCause]] = None
    correlated_signals: Optional[Any] = None
    code_context: Optional[Any] = None
    opened_at: datetime
    resolved_at: Optional[datetime]
    mttr_minutes: Optional[int]

    model_config = {"from_attributes": True}


class IncidentListItem(BaseModel):
    id: UUID
    service_id: UUID
    service_name: str = ""
    status: IncidentStatus
    severity: IncidentSeverity
    llm_summary: Optional[str]
    top_cause: Optional[str] = None
    confidence: Optional[float] = None
    opened_at: datetime
    resolved_at: Optional[datetime]
    mttr_minutes: Optional[int]

    model_config = {"from_attributes": True}


class IncidentStatusUpdate(BaseModel):
    status: IncidentStatus


class FeedbackRequest(BaseModel):
    action: FeedbackAction
    actual_root_cause: Optional[str] = None


class FeedbackResponse(BaseModel):
    id: UUID
    incident_id: UUID
    action: FeedbackAction
    created_at: datetime

    model_config = {"from_attributes": True}


class SimilarIncident(BaseModel):
    id: UUID
    service_name: str
    llm_summary: Optional[str]
    top_cause: Optional[str]
    opened_at: datetime
    similarity_score: float
