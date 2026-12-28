"""VeriTriage FastAPI application entrypoint."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.app.api import cases, overrides
from backend.app.config import Settings, get_settings
from backend.app.db.repository import CaseRepository, create_repository
from backend.app.deps import seed_synthetic_dataset
from backend.app.engines.ocr_llm import OCRLLMClient


def create_app(
    *,
    settings: Settings | None = None,
    repository: CaseRepository | None = None,
    auto_seed: bool | None = None,
) -> FastAPI:
    """Application factory enabling clean production startup and isolated testing."""
    cfg = settings or get_settings()

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        repo = repository or create_repository(cfg.database_url, cfg.synthetic_data_dir)
        application.state.settings = cfg
        application.state.repo = repo

        should_seed = cfg.auto_seed_on_startup if auto_seed is None else auto_seed
        if should_seed:
            seed_synthetic_dataset(repo, cfg)
        yield

    application = FastAPI(
        title="VeriTriage KYC & Fraud Investigation Workbench",
        version="0.1.0",
        description="Human-in-the-Loop AI Triage Engine with deterministic compliance authority.",
        lifespan=lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    application.include_router(cases.router, prefix="/api")
    application.include_router(overrides.router, prefix="/api")

    @application.get("/health")
    def health() -> dict[str, Any]:
        repo: CaseRepository = application.state.repo
        app_cfg: Settings = application.state.settings
        ollama_online, ollama_models = (False, [])
        if app_cfg.llm_provider != "disabled":
            ollama_online, ollama_models = OCRLLMClient(app_cfg).check_ollama_status()
        return {
            "status": "ok",
            "environment": app_cfg.veritriage_env,
            "database": repo.backend_name,
            "cases_loaded": repo.count_cases(),
            "llm_provider": app_cfg.llm_provider,
            "ollama_online": ollama_online,
            "ollama_models": ollama_models,
            "configured_ollama_model": app_cfg.ollama_model,
        }

    return application


app = create_app()
