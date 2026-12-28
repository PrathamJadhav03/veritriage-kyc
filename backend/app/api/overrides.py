"""Human-in-the-loop analyst override and immutable audit log API routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from backend.app.db.repository import (
    CaseNotFoundError,
    CaseRepository,
    OverridePermissionError,
    OverrideValidationError,
)
from backend.app.deps import get_repo
from backend.app.schemas.kyc import AuditEvent, CaseDetail, OverrideRecord, OverrideRequest

router = APIRouter(tags=["overrides"])


class OverrideResponse(BaseModel):
    """Combined override receipt and updated case state."""

    override: OverrideRecord
    case: CaseDetail


@router.post("/cases/{case_id}/override", response_model=OverrideResponse)
def submit_override(
    case_id: str,
    request: OverrideRequest,
    repo: CaseRepository = Depends(get_repo),
) -> OverrideResponse:
    """Record a Human-in-the-Loop analyst decision with L2 supervisor RBAC guard."""
    try:
        override = repo.apply_override(case_id, request)
        case = repo.get_case(case_id)
    except CaseNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except OverridePermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except OverrideValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    return OverrideResponse(override=override, case=case)


@router.get("/audit", response_model=list[AuditEvent])
def list_audit_events(
    case_id: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    repo: CaseRepository = Depends(get_repo),
) -> list[AuditEvent]:
    """Return immutable chronological audit events."""
    return repo.list_audit_events(case_id=case_id, limit=limit)
