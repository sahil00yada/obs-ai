from pydantic import BaseModel
from typing import Optional, Dict, Any, List
from datetime import datetime


class LogIngestPayload(BaseModel):
    level: str = "info"
    message: str
    timestamp: Optional[datetime] = None
    meta: Optional[Dict[str, Any]] = None


class MetricIngestPayload(BaseModel):
    metric_name: str
    value: float
    timestamp: Optional[datetime] = None
    labels: Optional[Dict[str, str]] = None


class OTLPMetricDataPoint(BaseModel):
    metric_name: str
    value: float
    timestamp_ms: Optional[int] = None
    labels: Optional[Dict[str, str]] = None


class OTLPPayload(BaseModel):
    """Simplified OTLP HTTP payload for direct metric/log submission."""
    logs: Optional[List[LogIngestPayload]] = None
    metrics: Optional[List[MetricIngestPayload]] = None


class StatsResponse(BaseModel):
    service_id: str
    service_name: str
    open_incidents: int
    total_incidents_7d: int
    error_rate_1h: float
    last_seen_at: Optional[datetime]
    status: str
