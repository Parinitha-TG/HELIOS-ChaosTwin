
import subprocess
import sys
import math
from pathlib import Path

from control.patcher import rollback


def run_tests(project_root, timeout=60):
    """Run the project's pytest suite and return the test result."""

    project_root = Path(project_root).resolve()

    if not project_root.is_dir():
        raise ValueError("Project root directory does not exist")

    try:
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                "tests/",
                "-v",
                "--ignore=tests/test_verifier.py",
            ],
            cwd=project_root,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )

        return {
            "success": result.returncode == 0,
            "return_code": result.returncode,
            "stdout": result.stdout,
            "stderr": result.stderr,
        }

    except subprocess.TimeoutExpired:
        return {
            "success": False,
            "return_code": None,
            "stdout": "",
            "stderr": f"Tests exceeded the {timeout}-second timeout.",
        }


def verify_patch(
    project_root,
    shadow_root,
    file_path,
    backup_file,
    timeout=60,
    baseline_metrics=None,
    after_metrics=None,
):
    """Verify an applied patch using tests and optional performance metrics."""

    result = run_tests(project_root, timeout)

    result["tests_success"] = result["success"]
    result["performance_validation"] = None
    result["rollback_attempted"] = False
    result["rollback_success"] = None
    result["rollback_message"] = None

    metrics_supplied = (
        baseline_metrics is not None or after_metrics is not None
    )

    if metrics_supplied:
        if baseline_metrics is None or after_metrics is None:
            result["success"] = False
            result["performance_validation"] = {
                "accepted": False,
                "message": "Both baseline and post-repair metrics are required.",
            }
        else:
            try:
                performance_result = compare_metrics(
                    baseline_metrics,
                    after_metrics,
                )

                result["performance_validation"] = performance_result

                if not performance_result["accepted"]:
                    result["success"] = False

            except (ValueError, TypeError) as error:
                result["success"] = False
                result["performance_validation"] = {
                    "accepted": False,
                    "message": f"Invalid performance metrics: {error}",
                }

    if result["success"]:
        if metrics_supplied:
            result["message"] = (
                "Verification passed. Tests and performance validation passed. "
                "Patch is retained in the Shadow Twin."
            )
        else:
            result["message"] = (
                "Tests passed. Performance validation was not run. "
                "Patch is retained in the Shadow Twin."
            )

        return result

    result["rollback_attempted"] = True

    try:
        message = rollback(
            shadow_root,
            file_path,
            backup_file,
        )

        result["rollback_success"] = True
        result["rollback_message"] = message
        result["message"] = (
            "Verification failed. Original file was restored."
        )

    except Exception as error:
        result["rollback_success"] = False
        result["rollback_message"] = str(error)
        result["message"] = (
            "Verification failed AND rollback failed. "
            "Manual inspection is required."
        )

    return result


def compare_metrics(baseline, after, max_rps_drop=0.10):
    """Compare performance before and after a repair."""

    required_keys = {"p95_ms", "error_rate", "rps"}

    if not isinstance(baseline, dict) or not isinstance(after, dict):
        raise ValueError("Metrics must be dictionaries.")

    if not required_keys.issubset(baseline):
        raise ValueError("Baseline metrics are missing required fields.")

    if not required_keys.issubset(after):
        raise ValueError("Post-repair metrics are missing required fields.")

    if not isinstance(max_rps_drop, (int, float)):
        raise ValueError("RPS drop threshold must be numeric.")

    if not math.isfinite(max_rps_drop) or not 0 <= max_rps_drop < 1:
        raise ValueError("RPS drop threshold must be between 0 and 1.")

    try:
        baseline_values = {
            key: float(baseline[key]) for key in required_keys
        }
        after_values = {
            key: float(after[key]) for key in required_keys
        }
    except (TypeError, ValueError):
        raise ValueError("All performance metrics must be numeric.")

    for name, values in (
        ("Baseline", baseline_values),
        ("Post-repair", after_values),
    ):
        if not all(math.isfinite(value) for value in values.values()):
            raise ValueError(f"{name} metrics must be finite numbers.")

        if values["p95_ms"] <= 0 or values["rps"] < 0:
            raise ValueError(f"{name} latency and RPS values are invalid.")

        if not 0 <= values["error_rate"] <= 1:
            raise ValueError(f"{name} error rate must be between 0 and 1.")

    latency_improved = (
        after_values["p95_ms"] < baseline_values["p95_ms"]
    )

    errors_not_worse = (
        after_values["error_rate"] <= baseline_values["error_rate"]
    )

    minimum_rps = baseline_values["rps"] * (1 - max_rps_drop)

    throughput_acceptable = after_values["rps"] >= minimum_rps

    checks = {
        "latency_improved": latency_improved,
        "errors_not_worse": errors_not_worse,
        "throughput_acceptable": throughput_acceptable,
    }

    reasons = []

    if not latency_improved:
        reasons.append("P95 latency did not improve.")

    if not errors_not_worse:
        reasons.append("Error rate increased.")

    if not throughput_acceptable:
        reasons.append("RPS dropped beyond the allowed threshold.")

    accepted = all(checks.values())

    return {
        "accepted": accepted,
        "checks": checks,
        "baseline": baseline_values,
        "after": after_values,
        "reasons": reasons,
        "message": (
            "Performance validation passed."
            if accepted
            else "Performance validation failed."
        ),
    }
