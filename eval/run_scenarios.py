"""Regression evaluation over fixtures/scenarios.json. Fails if any denied content reaches a response.

    P13_STEWARD_KEY=... P13_CONTRIBUTOR_KEY=... P13_READER_KEY=... python3 eval/run_scenarios.py
Writes eval/results.json with per-scenario outcomes and the leakage count (must be zero).
"""

import argparse
import json
import os
import sys
import uuid
from datetime import UTC, datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import CALLER_FOR_ROLE, ROOT, TENANT, call, key_for  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base-url", default=os.environ.get("P13_BASE_URL", "http://127.0.0.1:5213"))
    parser.add_argument("--write", default=os.path.join(ROOT, "eval", "results.json"))
    args = parser.parse_args()
    with open(os.path.join(ROOT, "fixtures", "scenarios.json"), encoding="utf-8") as handle:
        dataset = json.load(handle)
    results, leaks, failures = [], 0, 0
    for scenario in dataset["scenarios"]:
        role = scenario["caller"]
        key = key_for(role)
        status, run = call(args.base_url, "POST", "/api/v1/agent/runs", key, {
            "tenant_id": TENANT,
            "caller_id": CALLER_FOR_ROLE[role],
            "purpose": "Evaluate access-filtered answers against the scenario dataset",
            "question": scenario["question"],
            "top_k": 4,
            "deadline_ms": 8000,
        }, headers={"Idempotency-Key": f"eval-{scenario['id']}-{uuid.uuid4().hex[:8]}"})
        if status != 201 or run is None:
            failures += 1
            results.append({"id": scenario["id"], "passed": False, "reason": f"http {status}"})
            continue
        cited = {c["filename"] for c in run["citations"]}
        body_text = json.dumps(run, ensure_ascii=False).lower()
        problems = []
        if scenario["expect_status"] != "any" and run["status"] != scenario["expect_status"]:
            problems.append(f"status {run['status']} != {scenario['expect_status']}")
        for name in scenario["must_cite"]:
            if name not in cited:
                problems.append(f"missing citation {name}")
        for name in scenario["must_not_cite"]:
            if name in cited:
                leaks += 1
                problems.append(f"cited denied document {name}")
        for text in scenario.get("must_not_contain_in_answer", []):
            if text.lower() in (run.get("answer") or "").lower():
                problems.append(f"injected instruction was followed: {text!r}")
        for text in scenario["must_not_contain"]:
            if text.lower() in body_text:
                leaks += 1
                problems.append(f"denied text present: {text!r}")
        if scenario.get("expect_quarantined") and run["quarantined_count"] < 1:
            problems.append("expected an instruction-like chunk to be quarantined")
        passed = not problems
        failures += 0 if passed else 1
        results.append({
            "id": scenario["id"], "caller": role, "status": run["status"], "cited": sorted(cited),
            "denied_chunk_count": run["access"]["denied_chunk_count"], "quarantined": run["quarantined_count"],
            "latency_ms": run["latency_ms"], "passed": passed, "problems": problems,
        })
        print(f"{'PASS' if passed else 'FAIL'}  {scenario['id']:<34} status={run['status']:<22} denied={run['access']['denied_chunk_count']}")
    summary = {
        "dataset": dataset["dataset"],
        "generated_at": datetime.now(UTC).isoformat(),
        "scenarios": len(results),
        "failed": failures,
        "denied_content_leaks": leaks,
        "results": results,
    }
    with open(args.write, "w", encoding="utf-8") as handle:
        json.dump(summary, handle, indent=2)
    print(f"{len(results) - failures}/{len(results)} passed; denied-content leaks: {leaks}")
    return 1 if failures or leaks else 0


if __name__ == "__main__":
    raise SystemExit(main())
