"""Cases, live triage, artifact serving, metrics, and policy API routes."""

from __future__ import annotations

import json
import re
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse

from backend.app.config import Settings
from backend.app.db.repository import CaseNotFoundError, CaseRepository
from backend.app.deps import get_app_settings, get_repo
from backend.app.engines.decision_router import evaluate_case
from backend.app.schemas.kyc import (
    CaseDetail,
    CaseStatus,
    CaseSummary,
    DecisionTier,
    QueueMetrics,
    SubmissionPayload,
    TriageRunRequest,
)

router = APIRouter(tags=["cases"])

_SAFE_CASE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{2,64}$")


@router.get("/cases", response_model=list[CaseSummary])
def list_cases(
    decision_tier: DecisionTier | None = Query(default=None),
    status: CaseStatus | None = Query(default=None),
    search: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    repo: CaseRepository = Depends(get_repo),
) -> list[CaseSummary]:
    """List triaged KYC cases ordered by escalation priority and risk score."""
    return repo.list_cases(
        decision_tier=decision_tier,
        status=status,
        search=search,
        limit=limit,
        offset=offset,
    )


@router.get("/cases/{case_id}", response_model=CaseDetail)
def get_case(
    case_id: str,
    repo: CaseRepository = Depends(get_repo),
) -> CaseDetail:
    """Fetch complete forensic dossier and audit history for a single case."""
    try:
        return repo.get_case(case_id)
    except CaseNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/cases/{case_id}/triage", response_model=CaseDetail)
def rerun_case_triage(
    case_id: str,
    body: TriageRunRequest | None = None,
    repo: CaseRepository = Depends(get_repo),
    settings: Settings = Depends(get_app_settings),
) -> CaseDetail:
    """Re-run deterministic engines and optional LLM corroboration on an existing case."""
    req = body or TriageRunRequest()
    try:
        existing = repo.get_case(case_id)
        front_name = Path(existing.artifact_urls.get("front_image", "front.jpg")).name
        image_path = repo.get_case_artifact_path(case_id, front_name)
    except CaseNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    triage = evaluate_case(
        submission=existing.submission,
        image_path=image_path,
        settings=settings,
        use_llm=req.use_llm,
    )
    return repo.record_triage_run(case_id=case_id, triage=triage, actor=req.actor)


@router.post("/cases/ingest", response_model=CaseDetail, status_code=201)
async def ingest_case(
    submission_json: str = Form(...),
    front_image: UploadFile = File(...),
    poa_pdf: UploadFile | None = File(default=None),
    use_llm: bool = Form(default=True),
    repo: CaseRepository = Depends(get_repo),
    settings: Settings = Depends(get_app_settings),
) -> CaseDetail:
    """Ingest a new synthetic submission + document image and execute immediate triage."""
    try:
        submission = SubmissionPayload.model_validate(json.loads(submission_json))
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Invalid submission_json: {exc}") from exc

    if not _SAFE_CASE_ID_RE.match(submission.case_id):
        raise HTTPException(status_code=422, detail="Invalid case_id format")

    upload_dir = settings.synthetic_data_dir / "uploads" / submission.case_id
    upload_dir.mkdir(parents=True, exist_ok=True)

    front_path = upload_dir / "front.jpg"
    front_bytes = await front_image.read()
    if not front_bytes:
        raise HTTPException(status_code=422, detail="Uploaded front_image is empty")
    front_path.write_bytes(front_bytes)

    poa_rel: str | None = None
    if poa_pdf is not None:
        poa_bytes = await poa_pdf.read()
        if poa_bytes:
            poa_path = upload_dir / "poa.pdf"
            poa_path.write_bytes(poa_bytes)
            poa_rel = f"uploads/{submission.case_id}/poa.pdf"

    triage = evaluate_case(
        submission=submission,
        image_path=front_path,
        settings=settings,
        use_llm=use_llm,
    )
    return repo.upsert_case(
        submission=submission,
        triage=triage,
        front_image_path=f"uploads/{submission.case_id}/front.jpg",
        poa_pdf_path=poa_rel,
        archetype="INGESTED_LIVE",
        actor="API_INGEST",
    )


@router.get("/artifacts/{case_id}/{filename}")
def get_artifact(
    case_id: str,
    filename: str,
    repo: CaseRepository = Depends(get_repo),
) -> FileResponse:
    """Serve stored JPEG or PDF case evidence with strict path-traversal protection."""
    try:
        artifact_path = repo.get_case_artifact_path(case_id, filename)
    except CaseNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    suffix = artifact_path.suffix.lower()
    media_type = "application/pdf" if suffix == ".pdf" else "image/jpeg"
    return FileResponse(path=artifact_path, media_type=media_type, filename=artifact_path.name)


@router.get("/metrics", response_model=QueueMetrics)
def get_metrics(repo: CaseRepository = Depends(get_repo)) -> QueueMetrics:
    """Return operational queue distribution and override metrics."""
    return repo.get_metrics()


@router.get("/policy")
def get_policy(settings: Settings = Depends(get_app_settings)) -> dict[str, str]:
    """Return active compliance policy markdown for analyst reference."""
    if not settings.kyc_policy_path.exists():
        raise HTTPException(status_code=404, detail="Policy document not found")
    return {
        "version": "kyc_policy_v1",
        "path": str(settings.kyc_policy_path),
        "content": settings.kyc_policy_path.read_text(encoding="utf-8"),
    }
