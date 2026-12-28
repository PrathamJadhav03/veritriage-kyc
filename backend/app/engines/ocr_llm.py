"""Advisory OCR & Vision/Text LLM client (Local-First Ollama + OpenAI-compatible fallback)."""

from __future__ import annotations

import base64
import json
import re
import time
from pathlib import Path
from typing import Any

import httpx

from backend.app.config import Settings
from backend.app.schemas.kyc import DecisionTier, OCRExtractionResult, SubmissionPayload

_SYSTEM_PROMPT = (
    "You are an enterprise KYC document inspection assistant. "
    "Examine the identity document visual inspection zone and return ONLY valid JSON with keys: "
    "extracted_surname (string|null), extracted_given_names (string|null), "
    "extracted_document_number (string|null), extracted_birth_date (YYYY-MM-DD|null), "
    "extracted_expiry_date (YYYY-MM-DD|null), visual_legibility ('clear'|'degraded'|'unreadable'), "
    "llm_recommended_tier ('AUTO_CLEAR'|'ANALYST_REVIEW'|'ESCALATE_L2'), "
    "visual_anomalies (list of strings), narrative_summary (concise 1-2 sentence string)."
)


def _normalize_compare(value: str | None) -> str:
    if not value:
        return ""
    return re.sub(r"[^A-Z0-9]+", " ", value.upper()).strip()


def _extract_json_block(text: str) -> dict[str, Any]:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end != -1 and end > start:
        cleaned = cleaned[start : end + 1]
    parsed = json.loads(cleaned)
    if not isinstance(parsed, dict):
        raise ValueError("LLM output JSON is not an object")
    return parsed


def _build_user_prompt(submission: SubmissionPayload) -> str:
    return (
        "Inspect this synthetic identity document image. Extract the visible fields from the "
        "visual inspection zone and assess visual legibility and tamper clues. "
        f"Applicant claimed reference metadata: full_name={submission.full_name}, "
        f"document_number={submission.document_number}, "
        f"birth_date={submission.birth_date.isoformat()}, "
        f"expiry_date={submission.expiry_date.isoformat()}."
    )


def _compare_ocr_fields(
    parsed: dict[str, Any], submission: SubmissionPayload
) -> list[str]:
    mismatches: list[str] = []
    checks = [
        ("surname", parsed.get("extracted_surname"), submission.surname, True),
        ("given_names", parsed.get("extracted_given_names"), submission.given_names, True),
        (
            "document_number",
            parsed.get("extracted_document_number"),
            submission.document_number,
            True,
        ),
        (
            "birth_date",
            parsed.get("extracted_birth_date"),
            submission.birth_date.isoformat(),
            False,
        ),
        (
            "expiry_date",
            parsed.get("extracted_expiry_date"),
            submission.expiry_date.isoformat(),
            False,
        ),
    ]
    for field_name, ext_val, sub_val, normalize in checks:
        if not ext_val:
            continue
        ext_str = str(ext_val)
        matched = (
            _normalize_compare(ext_str) == _normalize_compare(sub_val)
            if normalize
            else ext_str.strip() == sub_val
        )
        if not matched:
            mismatches.append(f"ocr_{field_name}: extracted={ext_str!r} vs claimed={sub_val!r}")
    return mismatches


def _parse_tier(raw: object) -> DecisionTier | None:
    if not isinstance(raw, str):
        return None
    upper = raw.strip().upper()
    try:
        return DecisionTier(upper)
    except ValueError:
        return None


class OCRLLMClient:
    """Client orchestrating local Ollama first with OpenAI-compatible fallback."""

    def __init__(
        self,
        settings: Settings,
        *,
        http_client: httpx.Client | None = None,
    ) -> None:
        self._settings = settings
        self._external_client = http_client

    def _get_client(self, timeout: float) -> httpx.Client:
        if self._external_client is not None:
            return self._external_client
        return httpx.Client(timeout=timeout)

    def check_ollama_status(self) -> tuple[bool, list[str]]:
        """Probe local Ollama daemon quickly to discover pulled models."""
        url = f"{self._settings.ollama_base_url.rstrip('/')}/api/tags"
        close_after = self._external_client is None
        client = self._get_client(timeout=1.5)
        try:
            resp = client.get(url)
            resp.raise_for_status()
            data = resp.json()
            models = [m.get("name", "") for m in data.get("models", []) if m.get("name")]
            return True, models
        except Exception:
            return False, []
        finally:
            if close_after:
                client.close()

    def _call_ollama(
        self, image_b64: str, submission: SubmissionPayload
    ) -> tuple[dict[str, Any], str]:
        base = self._settings.ollama_base_url.rstrip("/")
        model = self._settings.ollama_model
        if self._external_client is None:
            online, models = self.check_ollama_status()
            if not online:
                raise ConnectionError(f"Ollama unreachable at {base}")
            if models and model not in models:
                raise LookupError(
                    f"Configured Ollama vision model {model!r} is not pulled (available: {models})"
                )

        payload = {
            "model": model,
            "stream": False,
            "format": "json",
            "messages": [
                {"role": "system", "content": _SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": _build_user_prompt(submission),
                    "images": [image_b64],
                },
            ],
        }
        close_after = self._external_client is None
        client = self._get_client(timeout=self._settings.llm_timeout_seconds)
        try:
            resp = client.post(f"{base}/api/chat", json=payload)
            resp.raise_for_status()
            body = resp.json()
            content = body.get("message", {}).get("content", "")
            return _extract_json_block(content), model
        finally:
            if close_after:
                client.close()

    def _call_openai_compatible(
        self, image_b64: str, submission: SubmissionPayload
    ) -> tuple[dict[str, Any], str]:
        api_key = self._settings.llm_fallback_api_key.strip()
        if not api_key:
            raise PermissionError("LLM_FALLBACK_API_KEY not configured")
        base = self._settings.llm_fallback_base_url.rstrip("/")
        model = self._settings.llm_fallback_model
        payload = {
            "model": model,
            "temperature": 0.0,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": _SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": _build_user_prompt(submission)},
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:image/jpeg;base64,{image_b64}"},
                        },
                    ],
                },
            ],
        }
        headers = {"Authorization": f"Bearer {api_key}"}
        close_after = self._external_client is None
        client = self._get_client(timeout=self._settings.llm_timeout_seconds)
        try:
            resp = client.post(f"{base}/chat/completions", json=payload, headers=headers)
            resp.raise_for_status()
            body = resp.json()
            content = body["choices"][0]["message"]["content"]
            return _extract_json_block(content), model
        finally:
            if close_after:
                client.close()

    def analyze(
        self,
        *,
        submission: SubmissionPayload,
        image_path: Path,
        use_llm: bool = True,
    ) -> OCRExtractionResult:
        """Run advisory OCR/VLM corroboration with deterministic fail-safe error handling."""
        provider_mode = self._settings.llm_provider
        if not use_llm or provider_mode == "disabled":
            return OCRExtractionResult(
                provider="disabled" if provider_mode == "disabled" else "skipped",
                status="skipped",
                narrative_summary=(
                    "LLM visual corroboration skipped (deterministic-only mode)."
                ),
            )

        image_b64 = base64.b64encode(image_path.read_bytes()).decode("ascii")
        t0 = time.perf_counter()
        errors: list[str] = []

        attempts: list[str]
        if provider_mode == "ollama":
            attempts = ["ollama"]
        elif provider_mode == "openai_compatible":
            attempts = ["openai_compatible"]
        else:
            attempts = ["ollama", "openai_compatible"]

        for provider in attempts:
            try:
                if provider == "ollama":
                    parsed, model_name = self._call_ollama(image_b64, submission)
                else:
                    parsed, model_name = self._call_openai_compatible(image_b64, submission)
                latency_ms = round((time.perf_counter() - t0) * 1000, 2)
                legibility = str(parsed.get("visual_legibility") or "clear").lower()
                if legibility not in {"clear", "degraded", "unreadable"}:
                    legibility = "clear"
                anomalies = [str(x) for x in (parsed.get("visual_anomalies") or [])]
                return OCRExtractionResult(
                    provider=provider,
                    model=model_name,
                    status="success",
                    latency_ms=latency_ms,
                    extracted_surname=parsed.get("extracted_surname"),
                    extracted_given_names=parsed.get("extracted_given_names"),
                    extracted_document_number=parsed.get("extracted_document_number"),
                    extracted_birth_date=parsed.get("extracted_birth_date"),
                    extracted_expiry_date=parsed.get("extracted_expiry_date"),
                    visual_legibility=legibility,
                    llm_recommended_tier=_parse_tier(parsed.get("llm_recommended_tier")),
                    visual_anomalies=anomalies,
                    ocr_mismatches=_compare_ocr_fields(parsed, submission),
                    narrative_summary=str(parsed.get("narrative_summary") or "").strip(),
                )
            except Exception as exc:
                errors.append(f"{provider}: {exc}")

        latency_ms = round((time.perf_counter() - t0) * 1000, 2)
        return OCRExtractionResult(
            provider="unavailable",
            model=self._settings.ollama_model,
            status="unavailable",
            latency_ms=latency_ms,
            narrative_summary=(
                "AI visual corroboration unavailable; case routed under deterministic policy."
            ),
            raw_error="; ".join(errors),
        )
