from pydantic import BaseModel
from uuid import UUID
from datetime import datetime
from typing import Optional
from app.models.service import ServiceSensitivity


class ServiceCreate(BaseModel):
    name: str
    description: Optional[str] = None
    environment: str = "prod"
    sensitivity: ServiceSensitivity = ServiceSensitivity.MEDIUM
    vertical_id: Optional[UUID] = None


class ServiceUpdate(BaseModel):
    name: Optional[str] = None
    environment: Optional[str] = None
    sensitivity: Optional[ServiceSensitivity] = None


class ServiceResponse(BaseModel):
    id: UUID
    org_id: UUID
    vertical_id: Optional[UUID]
    name: str
    description: Optional[str]
    environment: str
    sensitivity: ServiceSensitivity
    otel_endpoint: Optional[str]
    created_at: datetime
    last_seen_at: Optional[datetime]
    # runtime stats (populated by API)
    open_incident_count: int = 0
    error_rate: float = 0.0
    status: str = "healthy"

    model_config = {"from_attributes": True}


class ServiceWithToken(ServiceResponse):
    ingest_token: str          # raw token, returned only on creation
    otel_config_yaml: str = "" # ready-to-paste OTel Collector snippet


class VerticalCreate(BaseModel):
    name: str
    description: Optional[str] = None
    timezone: str = "UTC"


class VerticalUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    timezone: Optional[str] = None


class VerticalResponse(BaseModel):
    id: UUID
    org_id: UUID
    name: str
    description: Optional[str]
    timezone: str = "UTC"
    created_at: datetime
    service_count: int = 0

    model_config = {"from_attributes": True}
