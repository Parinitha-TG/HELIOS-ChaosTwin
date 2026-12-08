"""FastAPI controller orchestrating Shadow Twin load testing, patching, and verification."""

from __future__ import annotations

import ast
import asyncio
from pathlib import Path
import re
import time
from typing import Any
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
import httpx
from pydantic import BaseModel, Field

from chaos.runner import run_load_test, save_report
from control.llm import propose_repair_with_gemini
from control.patcher import apply_validated_patch, generate_diff, rollback
from control.state import get_state
from control.verifier import compare_metrics, run_tests, verify_patch

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SHADOW_ROOT = PROJECT_ROOT / "shadow_twin"
DEFAULT_TARGET_FILE = DEFAULT_SHADOW_ROOT / "store_app" / "main.py"
REPORTS_DIR = PROJECT_ROOT / "reports"
DASHBOARD_DIR = PROJECT_ROOT / "dashboard"

app = FastAPI(
    title="ChaosTwin Controller API",
    description="Orchestrates Shadow Twin load tests, validated patching, verification, and rollback.",
    version="1.0.0",
)

if DASHBOARD_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=str(DASHBOARD_DIR)), name="static")


class WorkflowRequest(BaseModel):
    """Configuration for a single Shadow Twin self-healing workflow run."""

    target_url: str = Field(
        default="http://127.0.0.1:8001/products/slow/5",
        description="Shadow Twin endpoint URL to load test.",
    )
    method: str = Field(default="GET", description="HTTP method for load tests.")
    virtual_users: int = Field(default=5, ge=1)
    duration_seconds: float = Field(default=5.0, gt=0)
    payload: Any | None = Field(default=None)
    headers: dict[str, str] | None = Field(default=None)
    timeout: float = Field(default=10.0, gt=0)
    max_p95_ms: float = Field(
        default=200.0,
        gt=0,
        description="P95 latency threshold in ms above which an anomaly is flagged.",
    )
    max_error_rate: float = Field(
        default=0.05,
        ge=0.0,
        le=1.0,
        description="Error rate fraction threshold (0..1) above which an anomaly is flagged.",
    )
    shadow_root: str = Field(default=str(DEFAULT_SHADOW_ROOT))
    target_file: str = Field(default=str(DEFAULT_TARGET_FILE))
    allowed_function: str = Field(default="slow_product_lookup")
    patched_content: str | None = Field(
        default=None,
        description="Approved patched Python file content to apply if an anomaly is detected.",
    )
    pytest_timeout: int = Field(default=60, ge=1)
    save_reports: bool = Field(default=True)
    repair_mode: str = Field(
        default="runtime_fault",
        description="'gemini_first', 'runtime_fault', or 'code_patch'.",
    )


class FaultToggleRequest(BaseModel):
    """Toggle runtime fault injection on the Shadow Twin."""

    enabled: bool = Field(default=True)
    target_url: str = Field(default="http://127.0.0.1:8001/products/slow/5")


class RollbackRequest(BaseModel):
    """Optional overrides for manual rollback on Shadow Twin."""

    shadow_root: str | None = None
    file_path: str | None = None
    backup_file: str | None = None


def normalize_metrics(report: dict[str, Any]) -> dict[str, float]:
    """Normalize a chaos/runner.py report into verifier-compatible metrics."""
    latency = report.get("latency_ms") or {}
    p95_ms = float(latency.get("p95", 0.0))
    error_rate_percent = float(report.get("error_rate_percent", 0.0))
    error_rate = max(0.0, min(1.0, error_rate_percent / 100.0))
    rps = float(report.get("throughput_requests_per_second", 0.0))
    return {
        "p95_ms": p95_ms,
        "error_rate": round(error_rate, 6),
        "rps": rps,
    }


def detect_anomaly(
    metrics: dict[str, float],
    max_p95_ms: float,
    max_error_rate: float,
) -> tuple[bool, list[str]]:
    """Detect high P95 latency or error rate against configured thresholds."""
    reasons: list[str] = []
    if metrics["p95_ms"] > max_p95_ms:
        reasons.append(
            f"P95 latency {metrics['p95_ms']} ms exceeds threshold {max_p95_ms} ms."
        )
    if metrics["error_rate"] > max_error_rate:
        reasons.append(
            f"Error rate {metrics['error_rate']} exceeds threshold {max_error_rate}."
        )
    return len(reasons) > 0, reasons


def _find_top_level_function(
    tree: ast.Module, function_name: str
) -> ast.FunctionDef | ast.AsyncFunctionDef | None:
    """Locate a top-level function node by name."""
    for node in tree.body:
        if (
            isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.name == function_name
        ):
            return node
    return None


def _build_default_slow_lookup_patch(
    original_lines: list[str],
    func_node: ast.FunctionDef | ast.AsyncFunctionDef,
) -> str:
    """Remove await asyncio.sleep(...) only inside the target function body."""
    body_start_lineno = func_node.body[0].lineno if func_node.body else func_node.lineno + 1
    start_idx = body_start_lineno - 1
    end_idx = func_node.end_lineno or func_node.lineno
    body_lines = original_lines[start_idx:end_idx]

    updated_body_lines: list[str] = []
    removed_any = False
    sleep_pattern = re.compile(r"^(\s*)await\s+asyncio\.sleep\([^)]*\)\s*(?:#.*)?$")

    for line in body_lines:
        match = sleep_pattern.match(line)
        if match:
            indent = match.group(1)
            line_ending = "\r\n" if line.endswith("\r\n") else ("\n" if line.endswith("\n") else "")
            updated_body_lines.append(f"{indent}# Repair: removed artificial delay{line_ending}")
            removed_any = True
        else:
            updated_body_lines.append(line)

    if not removed_any:
        raise ValueError(
            f"No 'await asyncio.sleep(...)' statement found inside '{func_node.name}'."
        )

    patched = "".join(
        original_lines[:start_idx] + updated_body_lines + original_lines[end_idx:]
    )
    if not patched.strip():
        raise ValueError("Generated patched content is empty.")
    return patched


def prepare_scoped_patch(
    original_content: str,
    allowed_function: str,
    proposed_content: str | None,
) -> str:
    """
    Prepare patched file content while preserving all AST nodes outside allowed_function.

    - If proposed_content is None or empty/whitespace, builds a targeted repair inside
      allowed_function's body.
    - If proposed_content is a single-function snippet for allowed_function, splices it
      into original_content at the function's exact location.
    - Otherwise returns proposed_content unchanged so validate_patch_scope enforces scope.
    """
    if not original_content or not original_content.strip():
        raise ValueError("Original target file is empty.")

    original_tree = ast.parse(original_content)
    target_node = _find_top_level_function(original_tree, allowed_function)
    if target_node is None or target_node.end_lineno is None:
        raise ValueError(
            f"Approved function '{allowed_function}' not found in target file."
        )

    original_lines = original_content.splitlines(keepends=True)

    if proposed_content is None or not proposed_content.strip():
        return _build_default_slow_lookup_patch(original_lines, target_node)

    try:
        proposed_tree = ast.parse(proposed_content)
    except SyntaxError:
        # Let apply_validated_patch report syntax errors through validate_syntax.
        return proposed_content

    if len(proposed_tree.body) == 1:
        only_node = proposed_tree.body[0]
        if (
            isinstance(only_node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and only_node.name == allowed_function
        ):
            if only_node.decorator_list and target_node.decorator_list:
                start_idx = target_node.decorator_list[0].lineno - 1
            else:
                start_idx = target_node.lineno - 1
            end_idx = target_node.end_lineno

            snippet = proposed_content
            if not snippet.endswith(("\n", "\r\n")) and end_idx < len(original_lines):
                snippet += "\n"
            result = "".join(
                original_lines[:start_idx] + [snippet] + original_lines[end_idx:]
            )
            if not result.strip():
                raise ValueError("Patched content cannot be empty.")
            return result

    if not proposed_content.strip():
        raise ValueError("Patched content cannot be empty.")

    return proposed_content


def _extract_function_source(original_content: str, function_name: str) -> str:
    """Extract the source lines of a top-level function from a Python file."""
    tree = ast.parse(original_content)
    node = _find_top_level_function(tree, function_name)
    if node is None or node.end_lineno is None:
        raise ValueError(
            f"Approved function '{function_name}' not found in target file."
        )
    lines = original_content.splitlines(keepends=True)
    return "".join(lines[node.lineno - 1 : node.end_lineno])


def _classify_gate_failure(error_message: str) -> dict[str, Any]:
    """Classify which validation gate rejected a proposed patch."""
    if "Syntax validation failed:" in error_message:
        return {
            "attempted": True,
            "syntax": False,
            "security": None,
            "scope": None,
            "passed": False,
            "message": error_message,
        }
    if "Security validation failed:" in error_message:
        return {
            "attempted": True,
            "syntax": True,
            "security": False,
            "scope": None,
            "passed": False,
            "message": error_message,
        }
    if "Scope validation failed:" in error_message:
        return {
            "attempted": True,
            "syntax": True,
            "security": True,
            "scope": False,
            "passed": False,
            "message": error_message,
        }
    return {
        "attempted": True,
        "syntax": None,
        "security": None,
        "scope": None,
        "passed": False,
        "message": error_message,
    }

async def _run_runtime_recovery(
    state: Any,
    req: WorkflowRequest,
    base_url: str,
    baseline_metrics: dict[str, float],
    repair_source: str,
) -> dict[str, Any]:
    """Disable injected runtime fault, verify with load test + pytest, and rollback on failure."""
    state.set_phase("disabling_fault")
    fault_response = await _set_shadow_fault(base_url, enabled=False)
    state.fault_status = (
        "enabled" if fault_response.get("fault_enabled") else "disabled"
    )
    state.repair_source = repair_source
    prefix = "Runtime fallback: " if repair_source == "runtime_fallback" else ""
    state.repair_action = (
        f"{prefix}"
        + (
            fault_response.get("message")
            or "Disabled runtime 500 ms fault via POST /demo/inject-fault."
        )
    )

    state.set_phase("verifying")
    after_report = await run_load_test(
        url=req.target_url,
        method=req.method,
        virtual_users=req.virtual_users,
        duration_seconds=req.duration_seconds,
        payload=req.payload,
        headers=req.headers,
        timeout=req.timeout,
    )
    state.post_repair_report = after_report
    if req.save_reports:
        save_report(after_report, REPORTS_DIR / "after.json")

    after_metrics = normalize_metrics(after_report)
    state.post_repair_metrics = after_metrics

    verification = await asyncio.to_thread(
        run_tests,
        str(PROJECT_ROOT),
        req.pytest_timeout,
    )
    verification["tests_success"] = verification["success"]
    verification["performance_validation"] = None
    verification["rollback_attempted"] = False
    verification["rollback_success"] = None
    verification["rollback_message"] = None

    try:
        perf_result = compare_metrics(baseline_metrics, after_metrics)
        verification["performance_validation"] = perf_result
        if not perf_result["accepted"]:
            verification["success"] = False
    except (ValueError, TypeError) as exc:
        verification["success"] = False
        verification["performance_validation"] = {
            "accepted": False,
            "message": f"Invalid performance metrics: {exc}",
        }

    if verification["success"]:
        verification["message"] = (
            "Verification passed. Tests and performance validation passed. "
            "Injected fault remains disabled on Shadow Twin."
        )
        state.verification = verification
        state.finish(phase="completed", status="succeeded")
        return state.to_dict()

    verification["rollback_attempted"] = True
    try:
        await _set_shadow_fault(base_url, enabled=True)
        state.fault_status = "enabled"
        verification["rollback_success"] = True
        verification["rollback_message"] = (
            "Re-enabled runtime fault on Shadow Twin after failed verification."
        )
        verification["message"] = (
            "Verification failed. Runtime fault was re-enabled."
        )
    except Exception as rollback_exc:
        verification["rollback_success"] = False
        verification["rollback_message"] = str(rollback_exc)
        verification["message"] = (
            "Verification failed AND runtime fault rollback failed."
        )

    state.verification = verification
    if verification.get("rollback_success"):
        state.finish(
            phase="rolled_back",
            status="rolled_back",
            error=verification.get("message"),
        )
    else:
        state.finish(
            phase="failed",
            status="failed",
            error=verification.get("message"),
        )
    return state.to_dict()


def _shadow_base_url(target_url: str) -> str:
    """Extract scheme://host:port for Shadow Twin control calls."""
    parts = urlsplit(target_url)
    if not parts.scheme or not parts.netloc:
        raise ValueError(f"Invalid Shadow Twin URL: {target_url}")
    return f"{parts.scheme}://{parts.netloc}"


async def _get_shadow_fault(base_url: str) -> dict[str, Any]:
    """Query Shadow Twin runtime fault status."""
    async with httpx.AsyncClient(timeout=5.0) as client:
        response = await client.get(f"{base_url}/demo/fault-status")
        response.raise_for_status()
        return response.json()


async def _set_shadow_fault(base_url: str, enabled: bool) -> dict[str, Any]:
    """Enable or disable the Shadow Twin runtime fault via POST /demo/inject-fault."""
    async with httpx.AsyncClient(timeout=5.0) as client:
        response = await client.post(
            f"{base_url}/demo/inject-fault",
            json={"enabled": enabled},
        )
        response.raise_for_status()
        return response.json()


async def _wait_for_shadow_health(
    base_url: str,
    timeout_seconds: float = 20.0,
    poll_interval: float = 0.5,
    settle_seconds: float = 1.5,
) -> None:
    """Poll the Shadow Twin /health endpoint until HTTP 200, then wait briefly to settle."""
    health_url = f"{base_url}/health"
    deadline = time.monotonic() + timeout_seconds

    async with httpx.AsyncClient(timeout=2.0) as client:
        while time.monotonic() < deadline:
            try:
                response = await client.get(health_url)
                if response.status_code == 200:
                    await asyncio.sleep(settle_seconds)
                    return
            except httpx.HTTPError:
                pass

            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            await asyncio.sleep(min(poll_interval, remaining))

    raise TimeoutError(
        f"Shadow Twin did not become healthy at {health_url} within {timeout_seconds:.0f}s."
    )


def _ensure_shadow_only(shadow_root: str, target_file: str) -> tuple[Path, Path]:
    """Ensure operations target the Shadow Twin directory and never the live app."""
    resolved_shadow = Path(shadow_root).resolve()
    expected_shadow = DEFAULT_SHADOW_ROOT.resolve()
    if resolved_shadow != expected_shadow:
        raise ValueError(
            f"Blocked: shadow_root must be {expected_shadow} to keep live app untouched."
        )

    resolved_target = Path(target_file).resolve()
    try:
        resolved_target.relative_to(resolved_shadow)
    except ValueError as exc:
        raise ValueError(
            "Blocked: target_file must reside inside the Shadow Twin directory."
        ) from exc

    return resolved_shadow, resolved_target


async def run_healing_workflow(req: WorkflowRequest) -> dict[str, Any]:
    """Execute baseline -> detect -> patch -> pytest + post-repair load test -> verify/rollback."""
    state = get_state()
    if state.running:
        raise HTTPException(
            status_code=409,
            detail="A controller workflow is already running.",
        )

    try:
        resolved_shadow, resolved_target = _ensure_shadow_only(
            req.shadow_root, req.target_file
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    effective_mode = (
        "code_patch"
        if (req.patched_content is not None and req.patched_content.strip())
        else req.repair_mode
    )

    state.reset_for_run(
        shadow_root=str(resolved_shadow),
        target_url=req.target_url,
        target_file=str(resolved_target),
        allowed_function=req.allowed_function,
        max_p95_ms=req.max_p95_ms,
        max_error_rate=req.max_error_rate,
        repair_mode=effective_mode,
    )

    try:
        base_url = _shadow_base_url(req.target_url)
        try:
            fault_info = await _get_shadow_fault(base_url)
            state.fault_status = (
                "enabled" if fault_info.get("fault_enabled") else "disabled"
            )
        except Exception:
            state.fault_status = "unknown"

        # 1. Baseline load test on Shadow Twin
        baseline_report = await run_load_test(
            url=req.target_url,
            method=req.method,
            virtual_users=req.virtual_users,
            duration_seconds=req.duration_seconds,
            payload=req.payload,
            headers=req.headers,
            timeout=req.timeout,
        )
        state.baseline_report = baseline_report
        if req.save_reports:
            save_report(baseline_report, REPORTS_DIR / "baseline.json")

        baseline_metrics = normalize_metrics(baseline_report)
        state.baseline_metrics = baseline_metrics

        # 2. Detect high P95 / error rate
        state.set_phase("anomaly_detection")
        anomaly_detected, reasons = detect_anomaly(
            baseline_metrics, req.max_p95_ms, req.max_error_rate
        )
        state.anomaly_detected = anomaly_detected
        state.anomaly_reasons = reasons

        if not anomaly_detected:
            state.repair_action = "No repair needed (Shadow Twin within thresholds)."
            state.finish(
                phase="healthy_no_patch_needed",
                status="no_action_needed",
            )
            return state.to_dict()

        if effective_mode == "runtime_fault":
            return await _run_runtime_recovery(
                state=state,
                req=req,
                base_url=base_url,
                baseline_metrics=baseline_metrics,
                repair_source="runtime_fault",
            )

        proposed_code = req.patched_content
        repair_source = "code_patch"

        if effective_mode == "gemini_first":
            state.set_phase("diagnosing_with_gemini")
            original_content = resolved_target.read_text(encoding="utf-8")
            func_source = _extract_function_source(
                original_content, req.allowed_function
            )
            try:
                relative_path = str(resolved_target.relative_to(PROJECT_ROOT))
            except ValueError:
                relative_path = str(resolved_target)

            llm_result = await asyncio.to_thread(
                propose_repair_with_gemini,
                baseline_report,
                baseline_metrics,
                req.allowed_function,
                func_source,
                relative_path,
            )
            state.llm_model = llm_result.get("model")
            state.llm_diagnosis = llm_result.get("diagnosis")
            state.llm_error = llm_result.get("error")
            proposed_code = llm_result.get("proposed_function")

            if not proposed_code:
                state.gate_results = {
                    "attempted": False,
                    "syntax": None,
                    "security": None,
                    "scope": None,
                    "passed": False,
                    "message": state.llm_error or "Gemini unavailable.",
                }
                return await _run_runtime_recovery(
                    state=state,
                    req=req,
                    base_url=base_url,
                    baseline_metrics=baseline_metrics,
                    repair_source="runtime_fallback",
                )

            repair_source = "gemini_llm"

        # 3b. Apply approved/proposed code patch via patcher + validation gates
        state.set_phase("validating_and_applying_patch")
        original_content = resolved_target.read_text(encoding="utf-8")
        try:
            scoped_patched_content = prepare_scoped_patch(
                original_content=original_content,
                allowed_function=req.allowed_function,
                proposed_content=proposed_code,
            )
            if not scoped_patched_content or not scoped_patched_content.strip():
                raise ValueError("Patched content cannot be empty.")

            state.patch_diff = generate_diff(original_content, scoped_patched_content)

            patch_message = apply_validated_patch(
                shadow_root=str(resolved_shadow),
                file_path=str(resolved_target),
                patched_content=scoped_patched_content,
                allowed_function=req.allowed_function,
            )
        except Exception as gate_exc:
            state.gate_results = _classify_gate_failure(str(gate_exc))
            if effective_mode == "gemini_first":
                state.llm_error = str(gate_exc)
                return await _run_runtime_recovery(
                    state=state,
                    req=req,
                    base_url=base_url,
                    baseline_metrics=baseline_metrics,
                    repair_source="runtime_fallback",
                )
            raise

        backup_path = resolved_target.with_suffix(
            resolved_target.suffix + ".backup"
        )
        state.patch_applied = True
        state.patch_message = patch_message
        state.repair_source = repair_source
        state.gate_results = {
            "attempted": True,
            "syntax": True,
            "security": True,
            "scope": True,
            "passed": True,
            "message": "Syntax, security, and scope validation passed.",
        }
        state.repair_action = (
            f"Applied Gemini-proposed patch to {req.allowed_function}()."
            if repair_source == "gemini_llm"
            else f"Applied AST-scoped code patch to {req.allowed_function}()."
        )
        state.backup_file = str(backup_path)

        # 4. Wait for Shadow Twin reload/health, then run post-repair load test + pytest + verify/rollback
        state.set_phase("waiting_for_shadow_health")
        verification = None

        try:
            await _wait_for_shadow_health(base_url)
            state.set_phase("verifying")
            after_report = await run_load_test(
                url=req.target_url,
                method=req.method,
                virtual_users=req.virtual_users,
                duration_seconds=req.duration_seconds,
                payload=req.payload,
                headers=req.headers,
                timeout=req.timeout,
            )
            state.post_repair_report = after_report

            if req.save_reports:
                save_report(after_report, REPORTS_DIR / "after.json")

            after_metrics = normalize_metrics(after_report)
            state.post_repair_metrics = after_metrics

            verification = await asyncio.to_thread(
                verify_patch,
                str(PROJECT_ROOT),
                str(resolved_shadow),
                str(resolved_target),
                str(backup_path),
                req.pytest_timeout,
                baseline_metrics,
                after_metrics,
            )
            state.verification = verification

        except Exception as verify_exc:
            # A load-test/reporting/verifier exception must not leave a
            # proposed patch active in the Shadow Twin.
            rollback_success = False
            rollback_message = None

            if verification and verification.get("rollback_attempted"):
                # verify_patch already tried to restore the backup.
                rollback_success = bool(
                    verification.get("rollback_success")
                )
                rollback_message = verification.get("rollback_message")
            else:
                try:
                    rollback_message = rollback(
                        str(resolved_shadow),
                        str(resolved_target),
                        str(backup_path),
                    )
                    rollback_success = True
                except Exception as rollback_exc:
                    rollback_message = str(rollback_exc)

            state.patch_applied = not rollback_success
            state.verification = {
                "success": False,
                "rollback_attempted": True,
                "rollback_success": rollback_success,
                "rollback_message": rollback_message,
                "message": f"Verification raised an exception: {verify_exc}",
            }

            if rollback_success:
                state.finish(
                    phase="rolled_back",
                    status="rolled_back",
                    error=str(verify_exc),
                )
            else:
                state.finish(
                    phase="failed",
                    status="failed",
                    error=(
                        f"{verify_exc}; rollback failed: {rollback_message}"
                    ),
                )

            return state.to_dict()

        if verification.get("success"):
            state.finish(phase="completed", status="succeeded")
        elif verification.get("rollback_success"):
            state.finish(
                phase="rolled_back",
                status="rolled_back",
                error=verification.get("message"),
            )
        else:
            state.finish(
                phase="failed",
                status="failed",
                error=verification.get("message"),
            )

        return state.to_dict()

    except Exception as exc:
        state.finish(phase="failed", status="failed", error=str(exc))
        return state.to_dict()


@app.get("/")
async def serve_dashboard() -> FileResponse:
    """Serve the ChaosTwin dashboard HTML."""
    index_path = DASHBOARD_DIR / "index.html"
    if not index_path.is_file():
        raise HTTPException(status_code=404, detail="Dashboard index.html not found.")
    return FileResponse(index_path)


@app.get("/health")
async def health() -> dict[str, str]:
    """Controller health check."""
    return {"status": "healthy", "service": "ChaosTwin Controller"}


@app.get("/status")
async def get_workflow_status() -> dict[str, Any]:
    """Return current controller workflow status and results for dashboard integration."""
    return get_state().to_dict()


@app.get("/results")
async def get_workflow_results() -> dict[str, Any]:
    """Return the latest controller workflow results."""
    return get_state().to_dict()


@app.post("/workflow/run")
async def trigger_workflow(request: WorkflowRequest) -> dict[str, Any]:
    """Run the full Shadow Twin baseline, patch, test, and verification workflow."""
    return await run_healing_workflow(request)


@app.get("/fault-status")
async def get_controller_fault_status(
    target_url: str = "http://127.0.0.1:8001/products/slow/5",
) -> dict[str, Any]:
    """Query the Shadow Twin runtime fault status and update controller state."""
    state = get_state()
    try:
        base_url = _shadow_base_url(target_url)
        fault_info = await _get_shadow_fault(base_url)
        state.fault_status = (
            "enabled" if fault_info.get("fault_enabled") else "disabled"
        )
        return fault_info
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Shadow Twin unreachable: {exc}") from exc


@app.post("/fault/inject")
async def proxy_fault_inject(request: FaultToggleRequest) -> dict[str, Any]:
    """Enable or disable the Shadow Twin runtime fault from the dashboard."""
    state = get_state()
    try:
        base_url = _shadow_base_url(request.target_url)
        fault_info = await _set_shadow_fault(base_url, request.enabled)
        state.fault_status = (
            "enabled" if fault_info.get("fault_enabled") else "disabled"
        )
        return {"fault": fault_info, "state": state.to_dict()}
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Shadow Twin unreachable: {exc}") from exc


@app.post("/workflow/demo")
async def trigger_demo_workflow() -> dict[str, Any]:
    """Run the controlled Shadow Twin demo workflow without requiring client-side paths."""
    demo_request = WorkflowRequest(
        target_url="http://127.0.0.1:8001/products/slow/5",
        method="GET",
        virtual_users=5,
        duration_seconds=5.0,
        max_p95_ms=200.0,
        max_error_rate=0.05,
        shadow_root=str(DEFAULT_SHADOW_ROOT),
        target_file=str(DEFAULT_TARGET_FILE),
        allowed_function="slow_product_lookup",
        patched_content=None,
        repair_mode="gemini_first",
    )
    return await run_healing_workflow(demo_request)


@app.post("/rollback")
async def trigger_rollback(request: RollbackRequest | None = None) -> dict[str, Any]:
    """Roll back a Shadow Twin code patch or re-enable the runtime fault."""
    req = request or RollbackRequest()
    state = get_state()
    shadow_root = req.shadow_root or state.shadow_root or str(DEFAULT_SHADOW_ROOT)
    file_path = req.file_path or state.target_file or str(DEFAULT_TARGET_FILE)
    backup_file = req.backup_file or state.backup_file

    if backup_file:
        try:
            _ensure_shadow_only(shadow_root, file_path)
            message = rollback(shadow_root, file_path, backup_file)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        state.set_phase("rolled_back", status="rolled_back")
        return {"success": True, "message": message, "state": state.to_dict()}

    if state.repair_mode == "runtime_fault" or state.repair_source in {
        "runtime_fault",
        "runtime_fallback",
    }:
        try:
            base_url = _shadow_base_url(
                state.target_url or "http://127.0.0.1:8001/products/slow/5"
            )
            fault_info = await _set_shadow_fault(base_url, enabled=True)
            state.fault_status = (
                "enabled" if fault_info.get("fault_enabled") else "disabled"
            )
            state.repair_action = "Rolled back by re-enabling runtime 500 ms fault."
            state.set_phase("rolled_back", status="rolled_back")
            return {
                "success": True,
                "message": "Runtime fault re-enabled on Shadow Twin.",
                "state": state.to_dict(),
            }
        except Exception as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

    raise HTTPException(
        status_code=400,
        detail="No backup_file provided or runtime fault state to roll back.",
    )
