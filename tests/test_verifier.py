
from pathlib import Path
import control.verifier as verifier
import pytest

from control.verifier import run_tests


def test_run_tests_passes():
    project_root = Path(__file__).resolve().parents[1]

    result = run_tests(project_root)

    assert result["success"] is True
    assert result["return_code"] == 0


def test_run_tests_rejects_invalid_directory():
    with pytest.raises(ValueError):
        run_tests("this_directory_does_not_exist")

def test_verify_patch_keeps_patch_when_tests_pass(monkeypatch):
    monkeypatch.setattr(
        verifier,
        "run_tests",
        lambda project_root, timeout: {
            "success": True,
            "return_code": 0,
            "stdout": "All tests passed",
            "stderr": "",
        },
    )

    def unexpected_rollback(*args):
        raise AssertionError("Rollback should not happen")

    monkeypatch.setattr(verifier, "rollback", unexpected_rollback)

    result = verifier.verify_patch(
        "project",
        "shadow",
        "shadow/store_app/main.py",
        "shadow/store_app/main.py.backup",
    )

    assert result["success"] is True
    assert result["rollback_attempted"] is False


def test_verify_patch_rolls_back_when_tests_fail(monkeypatch):
    rollback_called = []

    monkeypatch.setattr(
        verifier,
        "run_tests",
        lambda project_root, timeout: {
            "success": False,
            "return_code": 1,
            "stdout": "Test failed",
            "stderr": "",
        },
    )

    def fake_rollback(shadow_root, file_path, backup_file):
        rollback_called.append(file_path)
        return "Rollback completed successfully."

    monkeypatch.setattr(verifier, "rollback", fake_rollback)

    result = verifier.verify_patch(
        "project",
        "shadow",
        "shadow/store_app/main.py",
        "shadow/store_app/main.py.backup",
    )

    assert result["success"] is False
    assert result["rollback_attempted"] is True
    assert result["rollback_success"] is True
    assert len(rollback_called) == 1


def test_verify_patch_reports_rollback_failure(monkeypatch):
    monkeypatch.setattr(
        verifier,
        "run_tests",
        lambda project_root, timeout: {
            "success": False,
            "return_code": 1,
            "stdout": "Test failed",
            "stderr": "",
        },
    )

    def failed_rollback(*args):
        raise OSError("Backup file unavailable")

    monkeypatch.setattr(verifier, "rollback", failed_rollback)

    result = verifier.verify_patch(
        "project",
        "shadow",
        "shadow/store_app/main.py",
        "shadow/store_app/main.py.backup",
    )

    assert result["success"] is False
    assert result["rollback_attempted"] is True
    assert result["rollback_success"] is False
    assert "manual inspection" in result["message"].lower()

def test_verify_patch_keeps_patch_when_performance_passes(monkeypatch):
    monkeypatch.setattr(
        verifier,
        "run_tests",
        lambda project_root, timeout: {
            "success": True,
            "return_code": 0,
            "stdout": "All tests passed",
            "stderr": "",
        },
    )

    def unexpected_rollback(*args):
        raise AssertionError("Rollback should not happen")

    monkeypatch.setattr(verifier, "rollback", unexpected_rollback)

    baseline = {
        "p95_ms": 500,
        "error_rate": 0.05,
        "rps": 100,
    }

    after = {
        "p95_ms": 300,
        "error_rate": 0.02,
        "rps": 98,
    }

    result = verifier.verify_patch(
        "project",
        "shadow",
        "shadow/store_app/main.py",
        "shadow/store_app/main.py.backup",
        baseline_metrics=baseline,
        after_metrics=after,
    )

    assert result["success"] is True
    assert result["performance_validation"]["accepted"] is True
    assert result["rollback_attempted"] is False


def test_verify_patch_rolls_back_when_performance_fails(monkeypatch):
    rollback_called = []

    monkeypatch.setattr(
        verifier,
        "run_tests",
        lambda project_root, timeout: {
            "success": True,
            "return_code": 0,
            "stdout": "All tests passed",
            "stderr": "",
        },
    )

    def fake_rollback(shadow_root, file_path, backup_file):
        rollback_called.append(file_path)
        return "Rollback completed successfully."

    monkeypatch.setattr(verifier, "rollback", fake_rollback)

    baseline = {
        "p95_ms": 500,
        "error_rate": 0.05,
        "rps": 100,
    }

    after = {
        "p95_ms": 600,
        "error_rate": 0.05,
        "rps": 100,
    }

    result = verifier.verify_patch(
        "project",
        "shadow",
        "shadow/store_app/main.py",
        "shadow/store_app/main.py.backup",
        baseline_metrics=baseline,
        after_metrics=after,
    )

    assert result["success"] is False
    assert result["performance_validation"]["accepted"] is False
    assert result["rollback_attempted"] is True
    assert result["rollback_success"] is True
    assert len(rollback_called) == 1


def test_verify_patch_rejects_incomplete_metrics(monkeypatch):
    rollback_called = []

    monkeypatch.setattr(
        verifier,
        "run_tests",
        lambda project_root, timeout: {
            "success": True,
            "return_code": 0,
            "stdout": "All tests passed",
            "stderr": "",
        },
    )

    def fake_rollback(shadow_root, file_path, backup_file):
        rollback_called.append(file_path)
        return "Rollback completed successfully."

    monkeypatch.setattr(verifier, "rollback", fake_rollback)

    result = verifier.verify_patch(
        "project",
        "shadow",
        "shadow/store_app/main.py",
        "shadow/store_app/main.py.backup",
        baseline_metrics={
            "p95_ms": 500,
            "error_rate": 0.05,
            "rps": 100,
        },
    )

    assert result["success"] is False
    assert result["performance_validation"]["accepted"] is False
    assert result["rollback_attempted"] is True
    assert result["rollback_success"] is True
    assert len(rollback_called) == 1
