"""Latency and throughput probe for agent runs under a declared workload.

Workload: N requests, C concurrent workers, one reader identity, the fixture corpus loaded.
Reports p50, p95, p99, mean and throughput. Run the corpus seed first.

    python3 eval/latency.py --requests 200 --concurrency 8
"""

import argparse
import json
import os
import statistics
import sys
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CALLER_FOR_ROLE, TENANT, call, key_for  # noqa: E402

QUESTIONS = [
    "How is annual leave accrued?",
    "When are expense claims submitted?",
    "What is the carry-over limit for leave?",
    "What purchases need the finance business partner?",
]


def percentile(values, p):
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, round(p / 100 * len(ordered)) - 1))
    return ordered[index]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base-url", default=os.environ.get("P13_BASE_URL", "http://127.0.0.1:5213"))
    parser.add_argument("--requests", type=int, default=200)
    parser.add_argument("--concurrency", type=int, default=8)
    args = parser.parse_args()
    key = key_for("reader")

    def one(index: int) -> tuple[float, int]:
        started = time.perf_counter()
        status, _ = call(args.base_url, "POST", "/api/v1/agent/runs", key, {
            "tenant_id": TENANT, "caller_id": CALLER_FOR_ROLE["reader"], "purpose": "Latency probe workload",
            "question": QUESTIONS[index % len(QUESTIONS)], "top_k": 4, "deadline_ms": 8000,
        }, headers={"Idempotency-Key": f"latency-{uuid.uuid4().hex}"})
        return (time.perf_counter() - started) * 1000, status

    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
        samples = list(pool.map(one, range(args.requests)))
    wall = time.perf_counter() - started
    latencies = [ms for ms, _ in samples]
    statuses = {}
    for _, status in samples:
        statuses[status] = statuses.get(status, 0) + 1
    report = {
        "workload": {"requests": args.requests, "concurrency": args.concurrency, "caller": "reader", "questions": len(QUESTIONS)},
        "p50_ms": round(percentile(latencies, 50), 1),
        "p95_ms": round(percentile(latencies, 95), 1),
        "p99_ms": round(percentile(latencies, 99), 1),
        "mean_ms": round(statistics.fmean(latencies), 1),
        "throughput_rps": round(args.requests / wall, 2),
        "http_status_counts": statuses,
        "environment": "local, fixture embeddings and fixture answer model, native PostgreSQL 18 + pgvector",
    }
    print(json.dumps(report, indent=2))
    return 0 if statuses.get(201, 0) + statuses.get(200, 0) == args.requests else 1


if __name__ == "__main__":
    raise SystemExit(main())
