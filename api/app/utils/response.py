"""
Centralised API response envelope.

Every endpoint must return through ``success()`` or ``error()`` so the
frontend always receives a predictable shape:

Success::

    {"status": "success", "status_code": 200, "message": "...", "data": {...}, "errors": null}

Error::

    {"status": "failed", "status_code": 4xx, "message": "...", "data": null, "errors": {"field": ["reason"]}}
"""
from __future__ import annotations

from typing import Any, Optional

from fastapi import HTTPException
from fastapi.responses import JSONResponse


def success(
    data: Any = None,
    message: str = "OK",
    status_code: int = 200,
) -> JSONResponse:
    """Return a standard success envelope.

    Args:
        data: The payload to embed under the ``data`` key.
        message: Human-readable description of the result.
        status_code: HTTP status code (2xx).
    """
    return JSONResponse(
        status_code=status_code,
        content={
            "status": "success",
            "status_code": status_code,
            "message": message,
            "data": data,
            "errors": None,
        },
    )


def error(
    message: str,
    status_code: int = 400,
    reason: Optional[str] = None,
    field: Optional[str] = None,
) -> JSONResponse:
    """Return a standard error envelope.

    Args:
        message: High-level description of what went wrong.
        status_code: HTTP status code (4xx / 5xx).
        reason: Optional detailed reason string.
        field: Optional field name that caused the error (for validation errors).
    """
    errors: dict = {}
    if field and reason:
        errors = {field: [reason]}
    elif reason:
        errors = {"detail": [reason]}

    return JSONResponse(
        status_code=status_code,
        content={
            "status": "failed",
            "status_code": status_code,
            "message": message,
            "data": None,
            "errors": errors or None,
        },
    )


def raise_not_found(entity: str = "Resource") -> None:
    """Raise a 404 HTTPException with a consistent message.

    Args:
        entity: Human-readable name of the missing entity (e.g. ``"Maintenance window"``).
    """
    raise HTTPException(status_code=404, detail=f"{entity} not found")


def raise_forbidden(action: str = "perform this action") -> None:
    """Raise a 403 HTTPException with a consistent message.

    Args:
        action: Description of the forbidden operation.
    """
    raise HTTPException(status_code=403, detail=f"You do not have permission to {action}")
