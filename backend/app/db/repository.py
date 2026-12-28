"""PostgreSQL 16 and in-memory repository layer for VeriTriage."""

from __future__ import annotations

import logging
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol
from uuid import uuid4

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from backend.app.schemas.kyc import (
    AuditEvent,
    CaseDetail,
    CaseStatus,
    CaseSummary,
    DecisionTier,
    OverrideAction,
    OverrideRecord,
    OverrideRequest,
    QueueMetrics,
    ReviewerRole,
    SubmissionPayload,
    TriageResult,
)

logger = logging.getLogger(__name__)

SCHEMA_SQL_PATH = Path(__file__).with_name("schema.sql")


class CaseNotFoundError(LookupError):
    """Raised when a requested KYC case does not exist."""


class OverridePermissionError(PermissionError):
    """Raised when an analyst role is not permitted to perform a compliance override."""


class OverrideValidationError(ValueError):
    """Raised when an override payload violates compliance policy rules."""


def initial_status_for_tier(tier: DecisionTier) -> CaseStatus:
    """Derive initial operational status from automated triage tier."""
    if tier == DecisionTier.AUTO_CLEAR:
        return CaseStatus.APPROVED
    if tier == DecisionTier.ESCALATE_L2:
        return CaseStatus.ESCALATED_L2
    return CaseStatus.OPEN


def validate_and_resolve_override(
    *,
    decision_tier: DecisionTier,
    request: OverrideRequest,
) -> CaseStatus:
    """Enforce HITL compliance policy and return resulting CaseStatus."""
    if request.action == OverrideAction.APPROVE:
        if decision_tier == DecisionTier.ESCALATE_L2:
            if request.reviewer_role != ReviewerRole.L2_SUPERVISOR:
                raise OverridePermissionError(
                    "Approving an ESCALATE_L2 case requires L2_SUPERVISOR role."
                )
            if len(request.notes.strip()) < 10:
                raise OverrideValidationError(
                    "L2 supervisor approval of an ESCALATE_L2 case requires "
                    "a structured compliance justification (>= 10 characters)."
                )
        return CaseStatus.APPROVED

    if request.action == OverrideAction.REJECT:
        if len(request.notes.strip()) < 5:
            raise OverrideValidationError(
                "Rejecting a case requires a concise audit note (>= 5 characters)."
            )
        return CaseStatus.REJECTED

    return CaseStatus.ESCALATED_L2


def _artifact_urls_for_case(case_id: str, front_path: str, poa_path: str | None) -> dict[str, str]:
    urls = {"front_image": f"/api/artifacts/{case_id}/{Path(front_path).name}"}
    if poa_path:
        urls["poa_pdf"] = f"/api/artifacts/{case_id}/{Path(poa_path).name}"
    return urls


class CaseRepository(Protocol):
    """Abstract storage contract implemented by Postgres and in-memory stores."""

    @property
    def backend_name(self) -> str: ...

    def count_cases(self) -> int: ...

    def upsert_case(
        self,
        *,
        submission: SubmissionPayload,
        triage: TriageResult,
        front_image_path: str,
        poa_pdf_path: str | None,
        archetype: str | None = None,
        actor: str = "SYSTEM_TRIAGE",
    ) -> CaseDetail: ...

    def record_triage_run(
        self,
        *,
        case_id: str,
        triage: TriageResult,
        actor: str = "SYSTEM_TRIAGE",
    ) -> CaseDetail: ...

    def list_cases(
        self,
        *,
        decision_tier: DecisionTier | None = None,
        status: CaseStatus | None = None,
        search: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[CaseSummary]: ...

    def get_case(self, case_id: str) -> CaseDetail: ...

    def get_case_artifact_path(self, case_id: str, filename: str) -> Path: ...

    def apply_override(self, case_id: str, request: OverrideRequest) -> OverrideRecord: ...

    def list_audit_events(
        self, *, case_id: str | None = None, limit: int = 100
    ) -> list[AuditEvent]: ...

    def get_metrics(self) -> QueueMetrics: ...


class PostgresCaseRepository:
    """Production PostgreSQL 16 repository backed by psycopg."""

    def __init__(self, database_url: str, synthetic_root: Path) -> None:
        self._database_url = database_url
        self._synthetic_root = synthetic_root

    @property
    def backend_name(self) -> str:
        return "postgresql"

    def _connect(self) -> psycopg.Connection[dict[str, Any]]:
        return psycopg.connect(self._database_url, row_factory=dict_row, connect_timeout=5)

    def ensure_schema(self) -> None:
        sql = SCHEMA_SQL_PATH.read_text(encoding="utf-8")
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(sql)
            conn.commit()

    def count_cases(self) -> int:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS cnt FROM cases")
            row = cur.fetchone()
            return int(row["cnt"]) if row else 0

    def upsert_case(
        self,
        *,
        submission: SubmissionPayload,
        triage: TriageResult,
        front_image_path: str,
        poa_pdf_path: str | None,
        archetype: str | None = None,
        actor: str = "SYSTEM_TRIAGE",
    ) -> CaseDetail:
        now = datetime.now(UTC)
        status = initial_status_for_tier(triage.decision_tier)
        sub_json = submission.model_dump(mode="json")
        triage_json = triage.model_dump(mode="json")

        with self._connect() as conn, conn.transaction():
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO cases (
                        case_id, full_name, document_type, issuing_country, archetype,
                        decision_tier, status, risk_score, llm_overridden_by_policy,
                        submission, latest_triage, front_image_path, poa_pdf_path,
                        created_at, updated_at
                    )
                    VALUES (
                        %s, %s, %s, %s, %s,
                        %s, %s, %s, %s,
                        %s, %s, %s, %s,
                        %s, %s
                    )
                    ON CONFLICT (case_id) DO UPDATE SET
                        full_name = EXCLUDED.full_name,
                        document_type = EXCLUDED.document_type,
                        issuing_country = EXCLUDED.issuing_country,
                        archetype = COALESCE(EXCLUDED.archetype, cases.archetype),
                        decision_tier = EXCLUDED.decision_tier,
                        status = EXCLUDED.status,
                        risk_score = EXCLUDED.risk_score,
                        llm_overridden_by_policy = EXCLUDED.llm_overridden_by_policy,
                        submission = EXCLUDED.submission,
                        latest_triage = EXCLUDED.latest_triage,
                        front_image_path = EXCLUDED.front_image_path,
                        poa_pdf_path = EXCLUDED.poa_pdf_path,
                        updated_at = EXCLUDED.updated_at
                    """,
                    (
                        submission.case_id,
                        submission.full_name,
                        submission.document_type,
                        submission.issuing_country,
                        archetype,
                        triage.decision_tier.value,
                        status.value,
                        triage.risk_score,
                        triage.llm_overridden_by_policy,
                        Jsonb(sub_json),
                        Jsonb(triage_json),
                        front_image_path,
                        poa_pdf_path,
                        now,
                        now,
                    ),
                )
                self._insert_triage_and_audit(cur, submission.case_id, triage, actor, now)

        return self.get_case(submission.case_id)

    def record_triage_run(
        self,
        *,
        case_id: str,
        triage: TriageResult,
        actor: str = "SYSTEM_TRIAGE",
    ) -> CaseDetail:
        now = datetime.now(UTC)
        new_status = initial_status_for_tier(triage.decision_tier)
        with self._connect() as conn, conn.transaction():
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE cases
                    SET decision_tier = %s,
                        status = %s,
                        risk_score = %s,
                        llm_overridden_by_policy = %s,
                        latest_triage = %s,
                        updated_at = %s
                    WHERE case_id = %s
                    RETURNING case_id
                    """,
                    (
                        triage.decision_tier.value,
                        new_status.value,
                        triage.risk_score,
                        triage.llm_overridden_by_policy,
                        Jsonb(triage.model_dump(mode="json")),
                        now,
                        case_id,
                    ),
                )
                if cur.fetchone() is None:
                    raise CaseNotFoundError(f"Case {case_id} not found")
                self._insert_triage_and_audit(cur, case_id, triage, actor, now)

        return self.get_case(case_id)

    def _insert_triage_and_audit(
        self,
        cur: psycopg.Cursor[dict[str, Any]],
        case_id: str,
        triage: TriageResult,
        actor: str,
        now: datetime,
    ) -> None:
        cur.execute(
            """
            INSERT INTO triage_runs (
                run_id, case_id, decision_tier, risk_score, llm_overridden_by_policy,
                triggered_rules, triage_payload, deterministic_latency_ms,
                total_latency_ms, created_at
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                str(uuid4()),
                case_id,
                triage.decision_tier.value,
                triage.risk_score,
                triage.llm_overridden_by_policy,
                Jsonb(triage.triggered_rules),
                Jsonb(triage.model_dump(mode="json")),
                triage.deterministic_latency_ms,
                triage.total_latency_ms,
                now,
            ),
        )
        cur.execute(
            """
            INSERT INTO audit_events (
                event_id, case_id, event_type, actor, actor_role, summary, payload, created_at
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                str(uuid4()),
                case_id,
                "TRIAGE_COMPLETED",
                actor,
                "ENGINE",
                (
                    f"Routed to {triage.decision_tier.value} (risk {triage.risk_score}/100; "
                    f"rules: {', '.join(triage.triggered_rules) or 'NONE'})"
                ),
                Jsonb(
                    {
                        "decision_tier": triage.decision_tier.value,
                        "risk_score": triage.risk_score,
                        "triggered_rules": triage.triggered_rules,
                        "llm_overridden_by_policy": triage.llm_overridden_by_policy,
                    }
                ),
                now,
            ),
        )

    def list_cases(
        self,
        *,
        decision_tier: DecisionTier | None = None,
        status: CaseStatus | None = None,
        search: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[CaseSummary]:
        clauses: list[str] = []
        params: list[Any] = []
        if decision_tier is not None:
            clauses.append("decision_tier = %s")
            params.append(decision_tier.value)
        if status is not None:
            clauses.append("status = %s")
            params.append(status.value)
        if search and search.strip():
            pattern = f"%{search.strip()}%"
            clauses.append("(case_id ILIKE %s OR full_name ILIKE %s OR issuing_country ILIKE %s)")
            params.extend([pattern, pattern, pattern])

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"""
            SELECT case_id, full_name, document_type, issuing_country, archetype,
                   decision_tier, status, risk_score, llm_overridden_by_policy,
                   latest_triage->'triggered_rules' AS triggered_rules,
                   created_at, updated_at
            FROM cases
            {where_sql}
            ORDER BY
                CASE decision_tier
                    WHEN 'ESCALATE_L2' THEN 0
                    WHEN 'ANALYST_REVIEW' THEN 1
                    ELSE 2
                END ASC,
                risk_score DESC,
                case_id ASC
            LIMIT %s OFFSET %s
        """
        params.extend([limit, offset])

        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(sql, params)
            rows = cur.fetchall()

        return [
            CaseSummary(
                case_id=row["case_id"],
                full_name=row["full_name"],
                document_type=row["document_type"],
                issuing_country=row["issuing_country"],
                archetype=row["archetype"],
                decision_tier=DecisionTier(row["decision_tier"]),
                status=CaseStatus(row["status"]),
                risk_score=int(row["risk_score"]),
                triggered_rules=list(row["triggered_rules"] or []),
                llm_overridden_by_policy=bool(row["llm_overridden_by_policy"]),
                created_at=row["created_at"],
                updated_at=row["updated_at"],
            )
            for row in rows
        ]

    def get_case(self, case_id: str) -> CaseDetail:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute("SELECT * FROM cases WHERE case_id = %s", (case_id,))
            row = cur.fetchone()
            if row is None:
                raise CaseNotFoundError(f"Case {case_id} not found")

            cur.execute(
                """
                SELECT * FROM analyst_overrides
                WHERE case_id = %s
                ORDER BY created_at DESC
                """,
                (case_id,),
            )
            override_rows = cur.fetchall()

            cur.execute(
                """
                SELECT * FROM audit_events
                WHERE case_id = %s
                ORDER BY created_at DESC
                """,
                (case_id,),
            )
            audit_rows = cur.fetchall()

        triage = TriageResult.model_validate(row["latest_triage"])
        submission = SubmissionPayload.model_validate(row["submission"])
        summary = CaseSummary(
            case_id=row["case_id"],
            full_name=row["full_name"],
            document_type=row["document_type"],
            issuing_country=row["issuing_country"],
            archetype=row["archetype"],
            decision_tier=DecisionTier(row["decision_tier"]),
            status=CaseStatus(row["status"]),
            risk_score=int(row["risk_score"]),
            triggered_rules=triage.triggered_rules,
            llm_overridden_by_policy=bool(row["llm_overridden_by_policy"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

        overrides = [
            OverrideRecord(
                override_id=str(o["override_id"]),
                case_id=o["case_id"],
                action=OverrideAction(o["action"]),
                previous_status=CaseStatus(o["previous_status"]),
                new_status=CaseStatus(o["new_status"]),
                previous_tier=DecisionTier(o["previous_tier"]),
                analyst_id=o["analyst_id"],
                reviewer_role=ReviewerRole(o["reviewer_role"]),
                reason_code=o["reason_code"],
                notes=o["notes"],
                created_at=o["created_at"],
            )
            for o in override_rows
        ]
        audits = [
            AuditEvent(
                event_id=str(a["event_id"]),
                case_id=a["case_id"],
                event_type=a["event_type"],
                actor=a["actor"],
                actor_role=a["actor_role"],
                summary=a["summary"],
                payload=dict(a["payload"] or {}),
                created_at=a["created_at"],
            )
            for a in audit_rows
        ]
        return CaseDetail(
            summary=summary,
            submission=submission,
            latest_triage=triage,
            overrides=overrides,
            audit_events=audits,
            artifact_urls=_artifact_urls_for_case(
                row["case_id"], row["front_image_path"], row["poa_pdf_path"]
            ),
        )

    def get_case_artifact_path(self, case_id: str, filename: str) -> Path:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT front_image_path, poa_pdf_path FROM cases WHERE case_id = %s",
                (case_id,),
            )
            row = cur.fetchone()
            if row is None:
                raise CaseNotFoundError(f"Case {case_id} not found")
        return _resolve_safe_artifact(
            self._synthetic_root, row["front_image_path"], row["poa_pdf_path"], filename
        )

    def apply_override(self, case_id: str, request: OverrideRequest) -> OverrideRecord:
        now = datetime.now(UTC)
        with self._connect() as conn, conn.transaction():
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT status, decision_tier FROM cases WHERE case_id = %s FOR UPDATE",
                    (case_id,),
                )
                row = cur.fetchone()
                if row is None:
                    raise CaseNotFoundError(f"Case {case_id} not found")

                previous_status = CaseStatus(row["status"])
                previous_tier = DecisionTier(row["decision_tier"])
                new_status = validate_and_resolve_override(
                    decision_tier=previous_tier,
                    request=request,
                )

                override_id = str(uuid4())
                cur.execute(
                    """
                    UPDATE cases SET status = %s, updated_at = %s WHERE case_id = %s
                    """,
                    (new_status.value, now, case_id),
                )
                cur.execute(
                    """
                    INSERT INTO analyst_overrides (
                        override_id, case_id, action, previous_status, new_status,
                        previous_tier, analyst_id, reviewer_role, reason_code, notes, created_at
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        override_id,
                        case_id,
                        request.action.value,
                        previous_status.value,
                        new_status.value,
                        previous_tier.value,
                        request.analyst_id,
                        request.reviewer_role.value,
                        request.reason_code,
                        request.notes,
                        now,
                    ),
                )
                cur.execute(
                    """
                    INSERT INTO audit_events (
                        event_id, case_id, event_type, actor, actor_role,
                        summary, payload, created_at
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        str(uuid4()),
                        case_id,
                        "ANALYST_OVERRIDE",
                        request.analyst_id,
                        request.reviewer_role.value,
                        (
                            f"{request.action.value} -> {new_status.value} "
                            f"[{request.reason_code}]"
                        ),
                        Jsonb(
                            {
                                "override_id": override_id,
                                "action": request.action.value,
                                "previous_status": previous_status.value,
                                "new_status": new_status.value,
                                "reason_code": request.reason_code,
                                "notes": request.notes,
                            }
                        ),
                        now,
                    ),
                )

        return OverrideRecord(
            override_id=override_id,
            case_id=case_id,
            action=request.action,
            previous_status=previous_status,
            new_status=new_status,
            previous_tier=previous_tier,
            analyst_id=request.analyst_id,
            reviewer_role=request.reviewer_role,
            reason_code=request.reason_code,
            notes=request.notes,
            created_at=now,
        )

    def list_audit_events(
        self, *, case_id: str | None = None, limit: int = 100
    ) -> list[AuditEvent]:
        with self._connect() as conn, conn.cursor() as cur:
            if case_id:
                cur.execute(
                    """
                    SELECT * FROM audit_events
                    WHERE case_id = %s
                    ORDER BY created_at DESC
                    LIMIT %s
                    """,
                    (case_id, limit),
                )
            else:
                cur.execute(
                    """
                    SELECT * FROM audit_events
                    ORDER BY created_at DESC
                    LIMIT %s
                    """,
                    (limit,),
                )
            rows = cur.fetchall()

        return [
            AuditEvent(
                event_id=str(a["event_id"]),
                case_id=a["case_id"],
                event_type=a["event_type"],
                actor=a["actor"],
                actor_role=a["actor_role"],
                summary=a["summary"],
                payload=dict(a["payload"] or {}),
                created_at=a["created_at"],
            )
            for a in rows
        ]

    def get_metrics(self) -> QueueMetrics:
        with self._connect() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT COUNT(*) AS total,
                       COALESCE(AVG(risk_score), 0) AS avg_risk,
                       COUNT(*) FILTER (WHERE llm_overridden_by_policy) AS llm_overrides
                FROM cases
                """
            )
            agg = cur.fetchone() or {"total": 0, "avg_risk": 0.0, "llm_overrides": 0}

            cur.execute("SELECT decision_tier, COUNT(*) AS cnt FROM cases GROUP BY decision_tier")
            tier_rows = cur.fetchall()

            cur.execute("SELECT status, COUNT(*) AS cnt FROM cases GROUP BY status")
            status_rows = cur.fetchall()

            cur.execute("SELECT COUNT(*) AS cnt FROM analyst_overrides")
            ovr = cur.fetchone()

        by_tier = {t.value: 0 for t in DecisionTier}
        for r in tier_rows:
            by_tier[r["decision_tier"]] = int(r["cnt"])

        by_status = {s.value: 0 for s in CaseStatus}
        for r in status_rows:
            by_status[r["status"]] = int(r["cnt"])

        return QueueMetrics(
            total_cases=int(agg["total"]),
            by_tier=by_tier,
            by_status=by_status,
            override_count=int(ovr["cnt"]) if ovr else 0,
            llm_override_by_policy_count=int(agg["llm_overrides"]),
            avg_risk_score=round(float(agg["avg_risk"]), 2),
        )


class InMemoryCaseRepository:
    """Thread-safe fallback repository used when PostgreSQL is unavailable in local dev/tests."""

    def __init__(self, synthetic_root: Path) -> None:
        self._synthetic_root = synthetic_root
        self._lock = threading.RLock()
        self._cases: dict[str, dict[str, Any]] = {}
        self._overrides: dict[str, list[OverrideRecord]] = {}
        self._audits: list[AuditEvent] = []

    @property
    def backend_name(self) -> str:
        return "in_memory_fallback"

    def count_cases(self) -> int:
        with self._lock:
            return len(self._cases)

    def upsert_case(
        self,
        *,
        submission: SubmissionPayload,
        triage: TriageResult,
        front_image_path: str,
        poa_pdf_path: str | None,
        archetype: str | None = None,
        actor: str = "SYSTEM_TRIAGE",
    ) -> CaseDetail:
        now = datetime.now(UTC)
        status = initial_status_for_tier(triage.decision_tier)
        with self._lock:
            existing = self._cases.get(submission.case_id)
            created_at = existing["created_at"] if existing else now
            resolved_archetype = archetype or (existing["archetype"] if existing else None)
            self._cases[submission.case_id] = {
                "case_id": submission.case_id,
                "full_name": submission.full_name,
                "document_type": submission.document_type,
                "issuing_country": submission.issuing_country,
                "archetype": resolved_archetype,
                "decision_tier": triage.decision_tier,
                "status": status,
                "risk_score": triage.risk_score,
                "llm_overridden_by_policy": triage.llm_overridden_by_policy,
                "submission": submission,
                "latest_triage": triage,
                "front_image_path": front_image_path,
                "poa_pdf_path": poa_pdf_path,
                "created_at": created_at,
                "updated_at": now,
            }
            self._overrides.setdefault(submission.case_id, [])
            self._append_triage_audit(submission.case_id, triage, actor, now)
        return self.get_case(submission.case_id)

    def record_triage_run(
        self,
        *,
        case_id: str,
        triage: TriageResult,
        actor: str = "SYSTEM_TRIAGE",
    ) -> CaseDetail:
        now = datetime.now(UTC)
        with self._lock:
            record = self._cases.get(case_id)
            if record is None:
                raise CaseNotFoundError(f"Case {case_id} not found")
            record["decision_tier"] = triage.decision_tier
            record["status"] = initial_status_for_tier(triage.decision_tier)
            record["risk_score"] = triage.risk_score
            record["llm_overridden_by_policy"] = triage.llm_overridden_by_policy
            record["latest_triage"] = triage
            record["updated_at"] = now
            self._append_triage_audit(case_id, triage, actor, now)
        return self.get_case(case_id)

    def _append_triage_audit(
        self, case_id: str, triage: TriageResult, actor: str, now: datetime
    ) -> None:
        self._audits.append(
            AuditEvent(
                event_id=str(uuid4()),
                case_id=case_id,
                event_type="TRIAGE_COMPLETED",
                actor=actor,
                actor_role="ENGINE",
                summary=(
                    f"Routed to {triage.decision_tier.value} (risk {triage.risk_score}/100; "
                    f"rules: {', '.join(triage.triggered_rules) or 'NONE'})"
                ),
                payload={
                    "decision_tier": triage.decision_tier.value,
                    "risk_score": triage.risk_score,
                    "triggered_rules": triage.triggered_rules,
                    "llm_overridden_by_policy": triage.llm_overridden_by_policy,
                },
                created_at=now,
            )
        )

    def list_cases(
        self,
        *,
        decision_tier: DecisionTier | None = None,
        status: CaseStatus | None = None,
        search: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[CaseSummary]:
        tier_rank = {
            DecisionTier.ESCALATE_L2: 0,
            DecisionTier.ANALYST_REVIEW: 1,
            DecisionTier.AUTO_CLEAR: 2,
        }
        with self._lock:
            rows = list(self._cases.values())
        if decision_tier is not None:
            rows = [r for r in rows if r["decision_tier"] == decision_tier]
        if status is not None:
            rows = [r for r in rows if r["status"] == status]
        if search and search.strip():
            q = search.strip().lower()
            rows = [
                r
                for r in rows
                if q in r["case_id"].lower()
                or q in r["full_name"].lower()
                or q in r["issuing_country"].lower()
            ]
        rows.sort(
            key=lambda r: (
                tier_rank[r["decision_tier"]],
                -r["risk_score"],
                r["case_id"],
            )
        )
        sliced = rows[offset : offset + limit]
        return [
            CaseSummary(
                case_id=r["case_id"],
                full_name=r["full_name"],
                document_type=r["document_type"],
                issuing_country=r["issuing_country"],
                archetype=r["archetype"],
                decision_tier=r["decision_tier"],
                status=r["status"],
                risk_score=r["risk_score"],
                triggered_rules=r["latest_triage"].triggered_rules,
                llm_overridden_by_policy=r["llm_overridden_by_policy"],
                created_at=r["created_at"],
                updated_at=r["updated_at"],
            )
            for r in sliced
        ]

    def get_case(self, case_id: str) -> CaseDetail:
        with self._lock:
            r = self._cases.get(case_id)
            if r is None:
                raise CaseNotFoundError(f"Case {case_id} not found")
            overrides = list(reversed(self._overrides.get(case_id, [])))
            audits = [a for a in reversed(self._audits) if a.case_id == case_id]

        summary = CaseSummary(
            case_id=r["case_id"],
            full_name=r["full_name"],
            document_type=r["document_type"],
            issuing_country=r["issuing_country"],
            archetype=r["archetype"],
            decision_tier=r["decision_tier"],
            status=r["status"],
            risk_score=r["risk_score"],
            triggered_rules=r["latest_triage"].triggered_rules,
            llm_overridden_by_policy=r["llm_overridden_by_policy"],
            created_at=r["created_at"],
            updated_at=r["updated_at"],
        )
        return CaseDetail(
            summary=summary,
            submission=r["submission"],
            latest_triage=r["latest_triage"],
            overrides=overrides,
            audit_events=audits,
            artifact_urls=_artifact_urls_for_case(
                r["case_id"], r["front_image_path"], r["poa_pdf_path"]
            ),
        )

    def get_case_artifact_path(self, case_id: str, filename: str) -> Path:
        with self._lock:
            r = self._cases.get(case_id)
            if r is None:
                raise CaseNotFoundError(f"Case {case_id} not found")
            return _resolve_safe_artifact(
                self._synthetic_root, r["front_image_path"], r["poa_pdf_path"], filename
            )

    def apply_override(self, case_id: str, request: OverrideRequest) -> OverrideRecord:
        now = datetime.now(UTC)
        with self._lock:
            r = self._cases.get(case_id)
            if r is None:
                raise CaseNotFoundError(f"Case {case_id} not found")
            previous_status: CaseStatus = r["status"]
            previous_tier: DecisionTier = r["decision_tier"]
            new_status = validate_and_resolve_override(
                decision_tier=previous_tier,
                request=request,
            )
            r["status"] = new_status
            r["updated_at"] = now
            record = OverrideRecord(
                override_id=str(uuid4()),
                case_id=case_id,
                action=request.action,
                previous_status=previous_status,
                new_status=new_status,
                previous_tier=previous_tier,
                analyst_id=request.analyst_id,
                reviewer_role=request.reviewer_role,
                reason_code=request.reason_code,
                notes=request.notes,
                created_at=now,
            )
            self._overrides.setdefault(case_id, []).append(record)
            self._audits.append(
                AuditEvent(
                    event_id=str(uuid4()),
                    case_id=case_id,
                    event_type="ANALYST_OVERRIDE",
                    actor=request.analyst_id,
                    actor_role=request.reviewer_role.value,
                    summary=f"{request.action.value} -> {new_status.value} [{request.reason_code}]",
                    payload={
                        "override_id": record.override_id,
                        "action": request.action.value,
                        "previous_status": previous_status.value,
                        "new_status": new_status.value,
                        "reason_code": request.reason_code,
                        "notes": request.notes,
                    },
                    created_at=now,
                )
            )
            return record

    def list_audit_events(
        self, *, case_id: str | None = None, limit: int = 100
    ) -> list[AuditEvent]:
        with self._lock:
            events = list(reversed(self._audits))
        if case_id:
            events = [e for e in events if e.case_id == case_id]
        return events[:limit]

    def get_metrics(self) -> QueueMetrics:
        with self._lock:
            rows = list(self._cases.values())
            override_count = sum(len(v) for v in self._overrides.values())

        by_tier = {t.value: 0 for t in DecisionTier}
        by_status = {s.value: 0 for s in CaseStatus}
        llm_overrides = 0
        risk_sum = 0

        for r in rows:
            by_tier[r["decision_tier"].value] += 1
            by_status[r["status"].value] += 1
            if r["llm_overridden_by_policy"]:
                llm_overrides += 1
            risk_sum += r["risk_score"]

        total = len(rows)
        return QueueMetrics(
            total_cases=total,
            by_tier=by_tier,
            by_status=by_status,
            override_count=override_count,
            llm_override_by_policy_count=llm_overrides,
            avg_risk_score=round(risk_sum / total, 2) if total else 0.0,
        )


def _resolve_safe_artifact(
    synthetic_root: Path,
    front_path: str,
    poa_path: str | None,
    filename: str,
) -> Path:
    """Resolve an artifact safely, blocking any path traversal outside expected files."""
    if "/" in filename or "\\" in filename or ".." in filename:
        raise CaseNotFoundError(f"Invalid artifact filename {filename!r}")

    candidates = [front_path]
    if poa_path:
        candidates.append(poa_path)

    root_resolved = synthetic_root.resolve()
    for rel in candidates:
        p = Path(rel)
        if p.name == filename:
            resolved = p.resolve() if p.is_absolute() else (root_resolved / p).resolve()
            if not resolved.is_relative_to(root_resolved):
                raise CaseNotFoundError("Artifact path escapes storage root")
            if resolved.exists():
                return resolved
    raise CaseNotFoundError(f"Artifact {filename!r} not found")


def create_repository(database_url: str, synthetic_root: Path) -> CaseRepository:
    """Connect to PostgreSQL 16 and initialize schema; fall back cleanly if offline."""
    pg_repo = PostgresCaseRepository(database_url=database_url, synthetic_root=synthetic_root)
    try:
        pg_repo.ensure_schema()
        logger.info("Connected to PostgreSQL 16 repository")
        return pg_repo
    except psycopg.Error as exc:
        logger.warning(
            "PostgreSQL unavailable (%s); falling back to InMemoryCaseRepository", exc
        )
        return InMemoryCaseRepository(synthetic_root=synthetic_root)
