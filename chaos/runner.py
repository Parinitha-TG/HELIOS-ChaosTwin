"""Async load test runner for ChaosTwin."""

from __future__ import annotations

import argparse
import asyncio
from datetime import datetime
import json
from pathlib import Path
import time
from typing import Any

import httpx


def _percentile(sorted_values: list[float], pct: float) -> float:
    """Compute a percentile (0-100) using linear interpolation."""
    if not sorted_values:
        return 0.0
    if len(sorted_values) == 1:
        return sorted_values[0]

    rank = (pct / 100.0) * (len(sorted_values) - 1)
    lower_idx = int(rank)
    upper_idx = min(lower_idx + 1, len(sorted_values) - 1)
    weight = rank - lower_idx
    return sorted_values[lower_idx] + weight * (
        sorted_values[upper_idx] - sorted_values[lower_idx]
    )


def _compute_latency_stats(latencies_ms: list[float]) -> dict[str, float]:
    """Compute average, p50, p95, and p99 latencies in milliseconds."""
    if not latencies_ms:
        return {"average": 0.0, "p50": 0.0, "p95": 0.0, "p99": 0.0}

    sorted_vals = sorted(latencies_ms)
    avg = sum(sorted_vals) / len(sorted_vals)
    return {
        "average": round(avg, 2),
        "p50": round(_percentile(sorted_vals, 50), 2),
        "p95": round(_percentile(sorted_vals, 95), 2),
        "p99": round(_percentile(sorted_vals, 99), 2),
    }


async def _virtual_user(
    client: httpx.AsyncClient,
    method: str,
    url: str,
    deadline: float,
    payload: Any | None,
    headers: dict[str, str] | None,
    results: dict[str, Any],
) -> None:
    """Execute requests in a loop until the test deadline is reached."""
    while time.perf_counter() < deadline:
        req_start = time.perf_counter()
        try:
            response = await client.request(
                method=method,
                url=url,
                json=payload,
                headers=headers,
            )
            latency_ms = (time.perf_counter() - req_start) * 1000.0
            results["latencies_ms"].append(latency_ms)

            if response.status_code < 400:
                results["successful_requests"] += 1
            else:
                results["failed_requests"] += 1
                results["error_details"].append(
                    {
                        "status_code": response.status_code,
                        "error": f"HTTP {response.status_code}",
                        "latency_ms": round(latency_ms, 2),
                    }
                )
        except Exception as exc:
            latency_ms = (time.perf_counter() - req_start) * 1000.0
            results["latencies_ms"].append(latency_ms)
            results["failed_requests"] += 1
            results["error_details"].append(
                {
                    "status_code": None,
                    "error": f"{type(exc).__name__}: {exc}",
                    "latency_ms": round(latency_ms, 2),
                }
            )


async def run_load_test(
    url: str,
    method: str = "GET",
    virtual_users: int = 5,
    duration_seconds: float = 5,
    payload: Any | None = None,
    headers: dict[str, str] | None = None,
    timeout: float = 10.0,
) -> dict[str, Any]:
    """Run an async load test against the target URL and return the report dict."""
    normalized_method = method.upper()
    results: dict[str, Any] = {
        "successful_requests": 0,
        "failed_requests": 0,
        "latencies_ms": [],
        "error_details": [],
    }

    limits = httpx.Limits(
        max_connections=max(virtual_users * 2, 100),
        max_keepalive_connections=max(virtual_users, 20),
    )

    test_start = time.perf_counter()
    deadline = test_start + duration_seconds

    async with httpx.AsyncClient(timeout=timeout, limits=limits) as client:
        tasks = [
            asyncio.create_task(
                _virtual_user(
                    client=client,
                    method=normalized_method,
                    url=url,
                    deadline=deadline,
                    payload=payload,
                    headers=headers,
                    results=results,
                )
            )
            for _ in range(virtual_users)
        ]
        await asyncio.gather(*tasks)

    elapsed = max(time.perf_counter() - test_start, 1e-9)
    successful = results["successful_requests"]
    failed = results["failed_requests"]
    total = successful + failed
    error_rate = round((failed / total) * 100.0, 2) if total > 0 else 0.0
    throughput = round(total / elapsed, 2) if elapsed > 0 else 0.0
    duration_out: int | float = (
        int(duration_seconds)
        if float(duration_seconds).is_integer()
        else duration_seconds
    )

    return {
        "timestamp": datetime.now().isoformat(),
        "target_url": url,
        "method": normalized_method,
        "virtual_users": virtual_users,
        "duration_seconds": duration_out,
        "total_requests": total,
        "successful_requests": successful,
        "failed_requests": failed,
        "error_rate_percent": error_rate,
        "throughput_requests_per_second": throughput,
        "latency_ms": _compute_latency_stats(results["latencies_ms"]),
        "error_details": results["error_details"],
    }


def save_report(report: dict[str, Any], output_path: str | Path) -> Path:
    """Write the load test report as formatted JSON, creating parent directories."""
    target = Path(output_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, indent=4) + "\n", encoding="utf-8")
    return target


def build_parser() -> argparse.ArgumentParser:
    """Build the CLI argument parser for the load test runner."""
    parser = argparse.ArgumentParser(
        description="Run an async HTTP load test and save a JSON report."
    )
    parser.add_argument(
        "-u",
        "--url",
        default="http://127.0.0.1:8000/",
        help="Target URL to test (default: http://127.0.0.1:8000/).",
    )
    parser.add_argument(
        "-m",
        "--method",
        default="GET",
        help="HTTP method to use (default: GET).",
    )
    parser.add_argument(
        "-c",
        "--users",
        "--virtual-users",
        "--vus",
        "--concurrency",
        dest="virtual_users",
        type=int,
        default=5,
        help="Number of concurrent virtual users (default: 5).",
    )
    parser.add_argument(
        "-d",
        "--duration",
        "--duration-seconds",
        dest="duration_seconds",
        type=float,
        default=5.0,
        help="Load test duration in seconds (default: 5).",
    )
    parser.add_argument(
        "-o",
        "--output",
        dest="output",
        default=None,
        help="Output path for the JSON report (e.g. reports/baseline.json).",
    )
    parser.add_argument(
        "--payload",
        "--data",
        dest="payload",
        default=None,
        help="Optional JSON request body string.",
    )
    parser.add_argument(
        "--headers",
        dest="headers",
        default=None,
        help="Optional JSON object string of HTTP headers.",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=10.0,
        help="Per-request timeout in seconds (default: 10.0).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.virtual_users < 1:
        parser.error("--users must be at least 1")
    if args.duration_seconds <= 0:
        parser.error("--duration must be greater than 0")
    if args.timeout <= 0:
        parser.error("--timeout must be greater than 0")

    payload: Any | None = None
    if args.payload is not None:
        try:
            payload = json.loads(args.payload)
        except json.JSONDecodeError as exc:
            parser.error(f"Invalid --payload JSON: {exc}")

    headers: dict[str, str] | None = None
    if args.headers is not None:
        try:
            parsed_headers = json.loads(args.headers)
        except json.JSONDecodeError as exc:
            parser.error(f"Invalid --headers JSON: {exc}")
        if not isinstance(parsed_headers, dict):
            parser.error("--headers must be a JSON object")
        headers = {str(k): str(v) for k, v in parsed_headers.items()}

    report = asyncio.run(
        run_load_test(
            url=args.url,
            method=args.method,
            virtual_users=args.virtual_users,
            duration_seconds=args.duration_seconds,
            payload=payload,
            headers=headers,
            timeout=args.timeout,
        )
    )

    if args.output:
        saved_path = save_report(report, args.output)
        print(f"Report saved to {saved_path}")
    else:
        print(json.dumps(report, indent=4))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
