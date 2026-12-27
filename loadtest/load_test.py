"""Automated load-testing harness for CloudPulse (Group D rubric requirement).

Drives two workloads simultaneously or independently:
  1. HTTP traffic ramp against the ALB/API (records RPS, p50/p95/p99 latency, errors, unique EC2 hosts!)
  2. Bulk SQS job bursts to trigger Lambda concurrent worker scaling

Usage:
  # Local test
  python loadtest/load_test.py --url http://127.0.0.1:8000 --users 25 --duration 20 --burst-jobs 40

  # Live AWS ALB test (note --insecure for self-signed ACM cert)
  python loadtest/load_test.py --url https://<alb-dns> --insecure --users 40 --duration 120 --burst-jobs 100 --stress
"""
from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import time
from collections import Counter
from pathlib import Path

import httpx


def percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    k = round((pct / 100.0) * (len(s) - 1))
    return round(s[k], 2)


async def run_phase(
    client: httpx.AsyncClient,
    url: str,
    concurrency: int,
    duration_s: int,
    endpoint: str,
    payload: dict | None = None,
) -> dict:
    latencies_ms: list[float] = []
    hosts: Counter[str] = Counter()
    errors = 0
    end_at = time.monotonic() + duration_s

    async def worker() -> None:
        nonlocal errors
        while time.monotonic() < end_at:
            t0 = time.perf_counter()
            try:
                if payload is not None:
                    resp = await client.post(f"{url}{endpoint}", json=payload)
                else:
                    resp = await client.get(f"{url}{endpoint}")
                elapsed = (time.perf_counter() - t0) * 1000.0
                if resp.status_code < 400:
                    latencies_ms.append(elapsed)
                    try:
                        host = resp.json().get("instance_host")
                        if host:
                            hosts[host] += 1
                    except (ValueError, AttributeError):
                        continue
                else:
                    errors += 1
            except httpx.HTTPError:
                errors += 1

    await asyncio.gather(*(worker() for _ in range(concurrency)))
    total_ok = len(latencies_ms)
    return {
        "concurrency": concurrency,
        "duration_s": duration_s,
        "requests_ok": total_ok,
        "errors": errors,
        "rps": round(total_ok / max(duration_s, 1), 2),
        "avg_ms": round(statistics.mean(latencies_ms), 2) if latencies_ms else 0.0,
        "p50_ms": percentile(latencies_ms, 50),
        "p95_ms": percentile(latencies_ms, 95),
        "p99_ms": percentile(latencies_ms, 99),
        "unique_hosts": dict(hosts),
    }


async def main() -> None:
    parser = argparse.ArgumentParser(description="CloudPulse Load Tester (Group D)")
    parser.add_argument("--url", required=True, help="Base URL (e.g., https://<alb-dns>)")
    parser.add_argument("--insecure", action="store_true", help="Skip TLS verify (for self-signed ALB cert)")
    parser.add_argument("--levels", default="5,15,30,50", help="Comma-separated concurrency ramp levels")
    parser.add_argument("--phase-seconds", type=int, default=15, help="Duration of each concurrency step")
    parser.add_argument("--burst-jobs", type=int, default=60, help="Number of async jobs to burst into SQS")
    parser.add_argument("--stress", action="store_true", help="Also call /api/stress to trigger EC2 CPU scale-out")
    parser.add_argument("--output", default="loadtest/results.json", help="Path to save JSON benchmark output")
    args = parser.parse_args()

    base_url = args.url.rstrip("/")
    levels = [int(x.strip()) for x in args.levels.split(",") if x.strip()]

    limits = httpx.Limits(max_connections=200, max_keepalive_connections=100)
    async with httpx.AsyncClient(verify=not args.insecure, timeout=30.0, limits=limits) as client:
        print(f"==> Running CloudPulse ramp test against {base_url} (levels={levels})")
        ramp_results = []
        for lvl in levels:
            res = await run_phase(client, base_url, lvl, args.phase_seconds, "/api/metrics")
            ramp_results.append(res)
            print(
                f"  users={lvl:3d} | rps={res['rps']:7.2f} | p50={res['p50_ms']:6.1f}ms | "
                f"p95={res['p95_ms']:6.1f}ms | errors={res['errors']} | hosts={len(res['unique_hosts'])}"
            )

        burst_summary = {}
        if args.burst_jobs > 0:
            print(f"==> Injecting bulk burst of {args.burst_jobs} async jobs...")
            t0 = time.perf_counter()
            r = await client.post(
                f"{base_url}/api/jobs/bulk",
                json={"count": args.burst_jobs, "title_prefix": "LoadTest", "work_ms": 250},
            )
            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            burst_summary = {
                "requested": args.burst_jobs,
                "status_code": r.status_code,
                "submit_time_ms": elapsed_ms,
                "response": r.json() if r.status_code < 500 else r.text,
            }
            print(f"  burst status={r.status_code} in {elapsed_ms} ms")

        stress_summary = {}
        if args.stress:
            print("==> Triggering controlled CPU stress requests to induce ASG scale-out...")
            stress_summary = await run_phase(
                client,
                base_url,
                concurrency=4,
                duration_s=20,
                endpoint="/api/stress",
                payload={"duration_seconds": 5, "intensity": 2},
            )
            print(f"  stress completed: {stress_summary}")

    report = {
        "target_url": base_url,
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "ramp_results": ramp_results,
        "burst_jobs": burst_summary,
        "cpu_stress": stress_summary,
    }
    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"✅ Saved benchmark results to {out_path}")


if __name__ == "__main__":
    asyncio.run(main())
