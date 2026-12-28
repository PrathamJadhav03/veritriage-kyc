# VeriTriage — Enterprise KYC & Fraud Investigation Workbench

**VeriTriage** is a Human-in-the-Loop AI Triage Engine for enterprise KYC identity verification and fraud investigation, built on 100% synthetic/mock data (zero real PII).

## Core Architectural Principle

> **Never trust an LLM alone for compliance decisions.**
> Deterministic compliance engines (ICAO 9303 MRZ check digits, EXIF & container forensics, document expiration, and fuzzy sanctions screening) run **first and independently** of the LLM. Critical deterministic failures unconditionally force **`ESCALATE_L2`** regardless of LLM output.

```text
Submission + Front ID (JPEG) + POA (PDF)
   │
   ├─► 1. MRZ Validator (ICAO 9303 TD3/TD1 check digits, expiry, VIZ/submission diff)
   ├─► 2. EXIF Forensics (camera Make/Model, Software editor tags, 8BIM markers, edge sharpness)
   ├─► 3. Fuzzy Sanctions Screening (RapidFuzz against mock_opensanctions.csv + DOB/country disambiguation)
   │
   ├─► 4. Advisory OCR/VLM Layer (Local-first Ollama -> OpenAI-compatible fallback)
   │
   └─► 5. Compliance Decision Router (kyc_policy_v1.md)
           ├── Critical deterministic failure ──► ESCALATE_L2 (LLM cannot downgrade)
           ├── Moderate / ambiguous flag      ──► ANALYST_REVIEW (L1 HITL queue)
           └── All deterministic + AI clear   ──► AUTO_CLEAR
```

## Quickstart (Local Development via `uv`)

```bash
# 1. Copy environment configuration
cp .env.example .env

# 2. Sync Python 3.12 environment exclusively via uv
uv sync --python 3.12

# 3. Generate deterministic 36-case synthetic dataset (zero real PII)
uv run python -m synthetic_gen.generate_dataset --count 36 --seed 42

# 4. Run linter, test suite, and strict evaluation gate
uv run ruff check .
uv run pytest -v
uv run python -m evals.run_eval --strict

# 5. Start FastAPI backend (port 8000)
uv run uvicorn backend.app.main:app --reload --port 8000

# 6. Start React + Vite operational workbench (port 5173)
cd frontend
npm install
npm run dev
```

## Docker Compose Deployment (PostgreSQL 16 + FastAPI + Nginx/React)

```bash
docker compose up --build
```

- PostgreSQL 16 auto-initializes `backend/app/db/schema.sql`.
- Backend connects to host Ollama (`http://host.docker.internal:11434` by default) with optional OpenAI-compatible fallback configured in `.env`.
- Workbench UI runs at `http://localhost:5173` and proxies `/api` and `/health` to the backend.

## Analyst Keyboard Shortcuts

| Key | Action |
| --- | --- |
| `J` / `↓` | Select next case in queue |
| `K` / `↑` | Select previous case in queue |
| `A` | Approve active case (requires `L2_SUPERVISOR` + >= 10 char note for `ESCALATE_L2`) |
| `R` | Reject active case |
| `E` | Escalate active case to L2 |
| `/` | Focus queue search input |
| `Esc` | Close drawer/modal or unfocus input |
