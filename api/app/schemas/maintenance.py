"""Pydantic schemas for the maintenance-window API."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, field_validator


class MaintenanceWindowCreate(BaseModel):
    """Payload required to create a new maintenance window.

    Set ``service_id`` to ``None`` to create an org-wide window that suppresses
    alerts for every service belonging to the organisation.
    """

    name: str
    service_id: Optional[uuid.UUID] = None
    starts_at: datetime
    ends_at: datetime
    recurrence: Optional[str] = None  # "daily" | "weekly" | null for one-off

    @field_validator("ends_at")
    @classmethod
    def ends_after_starts(cls, v: datetime, info) -> datetime:
        """Ensure the window end is strictly after the window start."""
        if "starts_at" in info.data and v <= info.data["starts_at"]:
            raise ValueError("ends_at must be after starts_at")
        return v

    @field_validator("recurrence")
    @classmethod
    def valid_recurrence(cls, v: Optional[str]) -> Optional[str]:
        """Only 'daily' and 'weekly' are accepted recurrence values."""
        if v is not None and v not in ("daily", "weekly"):
            raise ValueError("recurrence must be 'daily', 'weekly', or null")
        return v


class MaintenanceWindowUpdate(BaseModel):
    """Partial-update payload for a maintenance window.

    Only supplied fields are applied; omitted fields are left unchanged.
    """

    name: Optional[str] = None
    starts_at: Optional[datetime] = None
    ends_at: Optional[datetime] = None
    recurrence: Optional[str] = None
    is_active: Optional[bool] = None


class MaintenanceWindowResponse(BaseModel):
    """Full representation of a maintenance window returned by the API."""

    id: uuid.UUID
    org_id: uuid.UUID
    service_id: Optional[uuid.UUID]
    name: str
    starts_at: datetime
    ends_at: datetime
    recurrence: Optional[str]
    is_active: bool
    created_by: Optional[uuid.UUID]
    created_at: datetime

    model_config = {"from_attributes": True}
