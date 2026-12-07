
import pytest

from control.verifier import compare_metrics


def test_accepts_improved_performance():
    baseline = {
        "p95_ms": 800,
        "error_rate": 0.05,
        "rps": 100,
    }

    after = {
        "p95_ms": 300,
        "error_rate": 0.01,
        "rps": 95,
    }

    result = compare_metrics(baseline, after)

    assert result["accepted"] is True
    assert result["message"] == "Performance validation passed."


def test_rejects_increased_error_rate():
    baseline = {
        "p95_ms": 800,
        "error_rate": 0.01,
        "rps": 100,
    }

    after = {
        "p95_ms": 300,
        "error_rate": 0.05,
        "rps": 100,
    }

    result = compare_metrics(baseline, after)

    assert result["accepted"] is False
    assert result["checks"]["errors_not_worse"] is False


def test_rejects_throughput_regression():
    baseline = {
        "p95_ms": 800,
        "error_rate": 0.01,
        "rps": 100,
    }

    after = {
        "p95_ms": 300,
        "error_rate": 0.01,
        "rps": 80,
    }

    result = compare_metrics(baseline, after)

    assert result["accepted"] is False
    assert result["checks"]["throughput_acceptable"] is False


def test_rejects_latency_regression():
    baseline = {
        "p95_ms": 300,
        "error_rate": 0.01,
        "rps": 100,
    }

    after = {
        "p95_ms": 500,
        "error_rate": 0.01,
        "rps": 100,
    }

    result = compare_metrics(baseline, after)

    assert result["accepted"] is False
    assert result["checks"]["latency_improved"] is False


def test_rejects_invalid_error_rate():
    baseline = {
        "p95_ms": 800,
        "error_rate": 1.5,
        "rps": 100,
    }

    after = {
        "p95_ms": 300,
        "error_rate": 0.01,
        "rps": 100,
    }

    with pytest.raises(ValueError):
        compare_metrics(baseline, after)
