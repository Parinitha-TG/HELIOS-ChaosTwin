"""Gemini LLM integration for diagnosing load-test anomalies and proposing scoped repairs."""

from __future__ import annotations

import json
import os
import re
from typing import Any

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover - optional if python-dotenv is absent
    load_dotenv = None

try:
    from google import genai
    from google.genai import types as genai_types
except ImportError:  # pragma: no cover - handled gracefully at runtime
    genai = None
    genai_types = None

DEFAULT_GEMINI_MODEL = "gemini-2.5-flash"


def _load_env() -> None:
    """Load local .env if python-dotenv is available without overriding existing env vars."""
    if load_dotenv is not None:
        load_dotenv(override=False)


def _redact_secret(text: str, secret: str | None) -> str:
    """Ensure API keys never appear in returned errors or logs."""
    if secret and secret in text:
        return text.replace(secret, "[REDACTED]")
    return text


def _strip_json_fences(raw_text: str) -> str:
    """Remove optional markdown code fences around a JSON response."""
    cleaned = raw_text.strip()
    fence_match = re.match(
        r"^```(?:json)?\s*(.*?)\s*```$", cleaned, flags=re.DOTALL | re.IGNORECASE
    )
    if fence_match:
        return fence_match.group(1).strip()
    return cleaned


def _strip_python_fences(raw_code: str) -> str:
    """Remove optional markdown code fences around Python code."""
    cleaned = raw_code.strip()
    fence_match = re.match(
        r"^```(?:python|py)?\s*(.*?)\s*```$", cleaned, flags=re.DOTALL | re.IGNORECASE
    )
    if fence_match:
        return fence_match.group(1).strip()
    return cleaned


def get_gemini_config() -> tuple[str | None, str]:
    """Read GEMINI_API_KEY and GEMINI_MODEL from environment variables."""
    _load_env()
    api_key = os.getenv("GEMINI_API_KEY", "").strip() or None
    model = os.getenv("GEMINI_MODEL", "").strip() or DEFAULT_GEMINI_MODEL
    return api_key, model


def propose_repair_with_gemini(
    baseline_report: dict[str, Any],
    baseline_metrics: dict[str, float],
    target_function: str,
    function_source: str,
    file_path: str,
) -> dict[str, Any]:
    """
    Ask Gemini to diagnose a load-test anomaly and propose a complete replacement
    for only the approved target function.

    All LLM output is untrusted and must pass external validation gates before use.
    """
    api_key, model = get_gemini_config()

    if genai is None:
        return {
            "available": False,
            "model": model,
            "diagnosis": None,
            "proposed_function": None,
            "error": "google-genai SDK is not installed.",
        }

    if not api_key:
        return {
            "available": False,
            "model": model,
            "diagnosis": None,
            "proposed_function": None,
            "error": "GEMINI_API_KEY is not configured.",
        }

    report_summary = {
        "target_url": baseline_report.get("target_url"),
        "method": baseline_report.get("method"),
        "virtual_users": baseline_report.get("virtual_users"),
        "duration_seconds": baseline_report.get("duration_seconds"),
        "total_requests": baseline_report.get("total_requests"),
        "successful_requests": baseline_report.get("successful_requests"),
        "failed_requests": baseline_report.get("failed_requests"),
        "latency_ms": baseline_report.get("latency_ms"),
        "normalized_metrics": baseline_metrics,
    }

    prompt = (
        "You are assisting ChaosTwin with a safe, scoped performance repair on a Shadow Twin.\n"
        "Analyze the load-test report and the single approved target function below.\n\n"
        "Rules:\n"
        f"1. You may ONLY modify the body of `{target_function}` in `{file_path}`.\n"
        "2. Preserve the exact function name, async/sync kind, parameters, return annotation, and decorators (do not include decorators in proposed_function).\n"
        "3. Only make safe performance fixes (for example, removing artificial delays such as `await asyncio.sleep(...)` or redundant blocking inside the function). Do not add imports, subprocess/os/eval/exec calls, or other functions.\n"
        "4. Return strictly valid JSON with two string keys: `diagnosis` and `proposed_function`.\n\n"
        f"Load-test summary:\n{json.dumps(report_summary, indent=2)}\n\n"
        f"Current `{target_function}` source:\n```python\n{function_source}\n```\n"
    )

    try:
        client = genai.Client(api_key=api_key)
        config = (
            genai_types.GenerateContentConfig(
                response_mime_type="application/json",
                temperature=0.1,
            )
            if genai_types is not None
            else None
        )
        response = client.models.generate_content(
            model=model,
            contents=prompt,
            config=config,
        )
        raw_text = getattr(response, "text", None) or ""
        if not raw_text.strip():
            return {
                "available": True,
                "model": model,
                "diagnosis": None,
                "proposed_function": None,
                "error": "Gemini returned an empty response.",
            }

        parsed = json.loads(_strip_json_fences(raw_text))
        if not isinstance(parsed, dict):
            return {
                "available": True,
                "model": model,
                "diagnosis": None,
                "proposed_function": None,
                "error": "Gemini response was not a JSON object.",
            }

        diagnosis = str(parsed.get("diagnosis") or "").strip() or None
        proposed_raw = parsed.get("proposed_function")
        proposed_function = (
            _strip_python_fences(str(proposed_raw))
            if proposed_raw is not None and str(proposed_raw).strip()
            else None
        )

        if not proposed_function:
            return {
                "available": True,
                "model": model,
                "diagnosis": diagnosis,
                "proposed_function": None,
                "error": "Gemini response did not include a proposed_function.",
            }

        return {
            "available": True,
            "model": model,
            "diagnosis": diagnosis,
            "proposed_function": proposed_function,
            "error": None,
        }
    except Exception as exc:
        return {
            "available": False,
            "model": model,
            "diagnosis": None,
            "proposed_function": None,
            "error": _redact_secret(f"{type(exc).__name__}: {exc}", api_key),
        }
