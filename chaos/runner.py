
import asyncio
import httpx
import argparse
import json
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit


# Calculate percentile latency
def percentile(values, percent):
    if not values:
        return 0

    values = sorted(values)
    index = (len(values) - 1) * percent / 100
    lower = int(index)
    upper = min(lower + 1, len(values) - 1)

    return round(
        values[lower] + (values[upper] - values[lower]) * (index - lower),
        2
    )


# Generate requests for one virtual user
async def virtual_user(client, url, method, payload, duration, results):
    end_time = time.perf_counter() + duration

    while time.perf_counter() < end_time:
        start = time.perf_counter()

        try:
            response = await client.request(
                method,
                url,
                json=payload if payload is not None else None
            )

            latency = (time.perf_counter() - start) * 1000
            results["latencies"].append(latency)

            if response.is_success:
                results["success"] += 1
            else:
                results["errors"] += 1

                if len(results["error_details"]) < 20:
                    results["error_details"].append(
                        f"HTTP {response.status_code}"
                    )

        except httpx.HTTPError as error:
            latency = (time.perf_counter() - start) * 1000
            results["latencies"].append(latency)
            results["errors"] += 1

            if len(results["error_details"]) < 20:
                results["error_details"].append(str(error))


# Run asynchronous load test
async def run_load_test(url, users, duration, method, payload):
    results = {
        "success": 0,
        "errors": 0,
        "latencies": [],
        "error_details": []
    }

    timeout = httpx.Timeout(10.0)
    start_time = time.perf_counter()

    async with httpx.AsyncClient(timeout=timeout) as client:
        tasks = [
            virtual_user(
                client, url, method, payload, duration, results
            )
            for _ in range(users)
        ]

        await asyncio.gather(*tasks)

    total_time = time.perf_counter() - start_time

    latencies = results["latencies"]
    total_requests = results["success"] + results["errors"]

    report = {
        "timestamp": datetime.now().isoformat(),
        "target_url": url,
        "method": method,
        "virtual_users": users,
        "duration_seconds": duration,
        "total_requests": total_requests,
        "successful_requests": results["success"],
        "failed_requests": results["errors"],
        "error_rate_percent": round(
            results["errors"] / total_requests * 100, 2
        ) if total_requests else 0,
        "throughput_requests_per_second": round(
            total_requests / total_time, 2
        ) if total_time else 0,
        "latency_ms": {
            "average": round(sum(latencies) / len(latencies), 2)
            if latencies else 0,
            "p50": percentile(latencies, 50),
            "p95": percentile(latencies, 95),
            "p99": percentile(latencies, 99)
        },
        "error_details": results["error_details"]
    }

    return report


# Save report as JSON
def save_report(report, output_path):
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=4))

    print(f"\nReport saved to: {path}")


# Calculate percentage improvement
def improvement(before, after):
    if before == 0:
        return 0

    return round(((before - after) / before) * 100, 2)


# Calculate percentage change where higher is better
def percentage_change(before, after):
    if before == 0:
        return 0

    return round(((after - before) / before) * 100, 2)


# Compare baseline and post-repair reports
def compare_reports(baseline_path, post_repair_path):
    with open(baseline_path, "r") as file:
        baseline = json.load(file)

    with open(post_repair_path, "r") as file:
        post_repair = json.load(file)

    # Validate that both tests used the same configuration
    config_fields = [
        "method",
        "virtual_users",
        "duration_seconds"
    ]

    for field in config_fields:
        if baseline.get(field) != post_repair.get(field):
            raise ValueError(
                f"Test configurations do not match: {field}"
            )

    # Allow different server URLs, but require the same API endpoint
    baseline_url = urlsplit(baseline["target_url"])
    post_repair_url = urlsplit(post_repair["target_url"])

    if (
        baseline_url.path != post_repair_url.path
        or baseline_url.query != post_repair_url.query
    ):
        raise ValueError(
            "Baseline and post-repair URLs must use the same "
            "endpoint path and query parameters."
        )

    before = baseline["latency_ms"]
    after = post_repair["latency_ms"]

    baseline_throughput = baseline["throughput_requests_per_second"]
    post_throughput = post_repair["throughput_requests_per_second"]

    comparison = {
        "comparison_timestamp": datetime.now().isoformat(),
        "baseline": baseline_path,
        "post_repair": post_repair_path,
        "baseline_url": baseline["target_url"],
        "post_repair_url": post_repair["target_url"],
        "test_configuration": {
            field: baseline.get(field) for field in config_fields
        },
        "p95_latency": {
            "before_ms": before["p95"],
            "after_ms": after["p95"],
            "improvement_percent": improvement(
                before["p95"], after["p95"]
            )
        },
        "average_latency": {
            "before_ms": before["average"],
            "after_ms": after["average"],
            "improvement_percent": improvement(
                before["average"], after["average"]
            )
        },
        "throughput": {
            "before_rps": baseline_throughput,
            "after_rps": post_throughput,
            "change_percent": percentage_change(
                baseline_throughput, post_throughput
            )
        },
        "error_rate": {
            "before_percent": baseline["error_rate_percent"],
            "after_percent": post_repair["error_rate_percent"]
        }
    }

    return comparison


# Main program
def main():
    parser = argparse.ArgumentParser(
        description="ChaosTwin Async Load Tester"
    )

    subparsers = parser.add_subparsers(dest="command")

    # Load test command
    test_parser = subparsers.add_parser("test")
    test_parser.add_argument("--url", required=True)
    test_parser.add_argument("--users", type=int, default=10)
    test_parser.add_argument("--duration", type=int, default=30)
    test_parser.add_argument("--method", default="GET")
    test_parser.add_argument("--payload", default=None)
    test_parser.add_argument(
        "--output",
        default="chaos/load_test_report.json"
    )

    # Comparison command
    compare_parser = subparsers.add_parser("compare")
    compare_parser.add_argument("--baseline", required=True)
    compare_parser.add_argument("--post-repair", required=True)
    compare_parser.add_argument(
        "--output",
        default="chaos/comparison_report.json"
    )

    args = parser.parse_args()

    if args.command == "test":
        if args.users < 1 or args.duration < 1:
            parser.error("Users and duration must be positive numbers.")

        method = args.method.upper()

        if method not in {"GET", "POST", "PUT", "PATCH", "DELETE"}:
            parser.error("Unsupported HTTP method.")

        try:
            payload = json.loads(args.payload) if args.payload else None
        except json.JSONDecodeError:
            parser.error("Payload must be valid JSON.")

        report = asyncio.run(
            run_load_test(
                args.url,
                args.users,
                args.duration,
                method,
                payload
            )
        )

        print(json.dumps(report, indent=4))
        save_report(report, args.output)

    elif args.command == "compare":
        try:
            comparison = compare_reports(
                args.baseline,
                args.post_repair
            )

            print(json.dumps(comparison, indent=4))
            save_report(comparison, args.output)

        except (
            FileNotFoundError,
            KeyError,
            json.JSONDecodeError,
            ValueError
        ) as error:
            parser.error(f"Could not compare reports: {error}")

    else:
        parser.print_help()


if __name__ == "__main__":
    main()
