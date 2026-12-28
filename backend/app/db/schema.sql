-- VeriTriage PostgreSQL 16 Schema
-- Automatically loaded by postgres docker-entrypoint-initdb.d

CREATE TABLE IF NOT EXISTS cases (
    case_id TEXT PRIMARY KEY,
    full_name TEXT NOT NULL,
    document_type TEXT NOT NULL,
    issuing_country TEXT NOT NULL,
    archetype TEXT,
    decision_tier TEXT NOT NULL CHECK (decision_tier IN ('AUTO_CLEAR', 'ANALYST_REVIEW', 'ESCALATE_L2')),
    status TEXT NOT NULL CHECK (status IN ('OPEN', 'APPROVED', 'REJECTED', 'ESCALATED_L2')),
    risk_score INTEGER NOT NULL CHECK (risk_score BETWEEN 0 AND 100),
    llm_overridden_by_policy BOOLEAN NOT NULL DEFAULT FALSE,
    submission JSONB NOT NULL,
    latest_triage JSONB NOT NULL,
    front_image_path TEXT NOT NULL,
    poa_pdf_path TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS triage_runs (
    run_id UUID PRIMARY KEY,
    case_id TEXT NOT NULL REFERENCES cases(case_id) ON DELETE CASCADE,
    decision_tier TEXT NOT NULL CHECK (decision_tier IN ('AUTO_CLEAR', 'ANALYST_REVIEW', 'ESCALATE_L2')),
    risk_score INTEGER NOT NULL CHECK (risk_score BETWEEN 0 AND 100),
    llm_overridden_by_policy BOOLEAN NOT NULL DEFAULT FALSE,
    triggered_rules JSONB NOT NULL,
    triage_payload JSONB NOT NULL,
    deterministic_latency_ms DOUBLE PRECISION NOT NULL,
    total_latency_ms DOUBLE PRECISION NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS analyst_overrides (
    override_id UUID PRIMARY KEY,
    case_id TEXT NOT NULL REFERENCES cases(case_id) ON DELETE CASCADE,
    action TEXT NOT NULL CHECK (action IN ('APPROVE', 'REJECT', 'ESCALATE')),
    previous_status TEXT NOT NULL CHECK (previous_status IN ('OPEN', 'APPROVED', 'REJECTED', 'ESCALATED_L2')),
    new_status TEXT NOT NULL CHECK (new_status IN ('OPEN', 'APPROVED', 'REJECTED', 'ESCALATED_L2')),
    previous_tier TEXT NOT NULL CHECK (previous_tier IN ('AUTO_CLEAR', 'ANALYST_REVIEW', 'ESCALATE_L2')),
    analyst_id TEXT NOT NULL,
    reviewer_role TEXT NOT NULL CHECK (reviewer_role IN ('L1_ANALYST', 'L2_SUPERVISOR')),
    reason_code TEXT NOT NULL,
    notes TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS audit_events (
    event_id UUID PRIMARY KEY,
    case_id TEXT NOT NULL REFERENCES cases(case_id) ON DELETE CASCADE,
    event_type TEXT NOT NULL,
    actor TEXT NOT NULL,
    actor_role TEXT NOT NULL,
    summary TEXT NOT NULL,
    payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_cases_tier_status ON cases(decision_tier, status);
CREATE INDEX IF NOT EXISTS idx_cases_risk_desc ON cases(risk_score DESC, created_at ASC);
CREATE INDEX IF NOT EXISTS idx_triage_runs_case_created ON triage_runs(case_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_overrides_case_created ON analyst_overrides(case_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_audit_case_created ON audit_events(case_id, created_at DESC);
