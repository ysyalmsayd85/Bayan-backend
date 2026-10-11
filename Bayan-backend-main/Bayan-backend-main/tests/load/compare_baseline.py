#!/usr/bin/env python3
"""Compare k6 load-test summaries against the recorded baseline and fail on regression.

E3 of the remediation plan: "Add a CI performance-regression gate (fail on >X%
regression vs baseline)."

Reads the per-scenario k6 ``--summary-export`` JSONs produced by
``tests/load/run_k6.sh`` and compares each scenario's latency (p95) and error
rate against ``tests/load/baseline.json``.  Exits non-zero when any scenario
regresses beyond the configured tolerance.

Usage:
    python tests/load/compare_baseline.py                 # compare + gate
    python tests/load/compare_baseline.py --record        # refresh baseline from results

Options:
    --results-dir DIR             where current summaries live (default tests/load/results)
    --baseline FILE               baseline file (default tests/load/baseline.json)
    --max-latency-regression-pct X  fail when p95 worsens by more than X% (default 20)
    --error-rate-budget X         fail when error rate worsens by more than X (absolute, default 0.05)
    --min-requests N              fail when a scenario made fewer than N requests (default 20)
    --record                      write the current results into the baseline file
    --format {table,json}         report output format
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

DEFAULT_MAX_LATENCY_REGRESSION_PCT = 20.0
DEFAULT_ERROR_RATE_BUDGET = 0.05
DEFAULT_MIN_REQUESTS = 20

_SCENARIOS = ("auth_load", "book_detail_load", "search_load", "mixed_load")


def _metric(metrics: dict[str, Any], name: str, field: str) -> Any:
    """Read a metric value across k6 summary-export format versions."""
    node = metrics.get(name)
    if node is None:
        return None
    values = node.get("values")
    if isinstance(values, dict) and field in values:
        return values[field]
    if field in node:
        return node[field]
    if name == "http_req_failed" and field == "rate" and "value" in node:
        return node["value"]
    return None


def extract_summary(path: Path) -> dict[str, Any] | None:
    """Reduce a k6 ``--summary-export`` JSON to the metrics we track.

    Returns ``None`` when the file does not parse or lacks the required metrics.
    """
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    metrics = data.get("metrics")
    if not isinstance(metrics, dict):
        return None

    p95 = _metric(metrics, "http_req_duration", "p(95)")
    avg = _metric(metrics, "http_req_duration", "avg")
    failed_rate = _metric(metrics, "http_req_failed", "rate")
    count = _metric(metrics, "http_reqs", "count")

    if p95 is None or count is None:
        return None
    return {
        "p95_ms": round(float(p95), 2),
        "avg_ms": round(float(avg), 2) if avg is not None else None,
        "http_req_failed_rate": round(float(failed_rate), 6) if failed_rate is not None else 0.0,
        "http_reqs": int(count),
    }


def load_results(results_dir: Path) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for scenario in _SCENARIOS:
        summary = results_dir / f"{scenario}.json"
        if not summary.exists():
            continue
        extracted = extract_summary(summary)
        if extracted is not None:
            out[scenario] = extracted
    return out


def make_baseline(results: dict[str, dict[str, Any]], *, notes: str | None = None) -> dict[str, Any]:
    return {
        "schema": 1,
        "recorded_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "note": notes or "Recorded baseline for the Bayan API load suite.",
        "thresholds": {
            "max_latency_regression_pct": DEFAULT_MAX_LATENCY_REGRESSION_PCT,
            "error_rate_budget": DEFAULT_ERROR_RATE_BUDGET,
            "min_requests": DEFAULT_MIN_REQUESTS,
        },
        "tests": results,
    }


def table(rows: list[tuple[str, str, str]], *, total_ok: bool) -> str:
    lines = ["| scenario | metric | verdict |", "|---|---|---|"]
    for scenario, metric, verdict in rows:
        lines.append(f"| {scenario} | {metric} | {verdict} |")
    lines.append(f"| **overall** | — | {'PASS' if total_ok else 'FAIL'} |")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results-dir", type=Path, default=Path(__file__).parent / "results")
    parser.add_argument("--baseline", type=Path, default=Path(__file__).parent / "baseline.json")
    parser.add_argument("--max-latency-regression-pct", type=float, default=DEFAULT_MAX_LATENCY_REGRESSION_PCT)
    parser.add_argument("--error-rate-budget", type=float, default=DEFAULT_ERROR_RATE_BUDGET)
    parser.add_argument("--min-requests", type=int, default=DEFAULT_MIN_REQUESTS)
    parser.add_argument("--record", action="store_true", help="refresh baseline.json from the current results")
    parser.add_argument("--format", choices=("table", "json"), default="table")
    args = parser.parse_args()

    results = load_results(args.results_dir)
    if not results:
        print(f"ERROR: no summaries found in {args.results_dir}. Run tests/load/run_k6.sh first.", file=sys.stderr)
        return 2

    if args.record:
        baseline = make_baseline(results)
        args.baseline.write_text(json.dumps(baseline, indent=2) + "\n", encoding="utf-8")
        print(f"[baseline] recorded {len(results)} scenario(s) -> {args.baseline}")
        return 0

    if not args.baseline.exists():
        print(f"ERROR: baseline file {args.baseline} not found. Record one with --record first.", file=sys.stderr)
        return 2

    baseline = json.loads(args.baseline.read_text(encoding="utf-8"))
    base_tests: dict[str, Any] = baseline.get("tests", {})

    rows: list[tuple[str, str, str]] = []
    ok = True
    for scenario in sorted(set(base_tests) | set(results)):
        baseline_metric = base_tests.get(scenario)
        current_metric = results.get(scenario)

        if baseline_metric is None:
            rows.append((scenario, "p95 / error", "FAIL — no baseline recorded"))
            ok = False
            continue
        if current_metric is None:
            rows.append((scenario, "p95 / error", "FAIL — current run missing"))
            ok = False
            continue

        if current_metric["http_reqs"] < args.min_requests:
            rows.append((scenario, f"request count ({current_metric['http_reqs']})", "FAIL — too few requests"))
            ok = False
            continue

        base_p95 = float(baseline_metric["p95_ms"])
        cur_p95 = float(current_metric["p95_ms"])
        pct = (cur_p95 - base_p95) / base_p95 * 100 if base_p95 else (0.0 if cur_p95 == 0 else float("inf"))
        latency_ok = pct <= args.max_latency_regression_pct
        rows.append(
            (
                scenario,
                f"p95 {cur_p95:.2f}ms vs {base_p95:.2f}ms ({pct:+.1f}%)",
                "PASS" if latency_ok else f"FAIL — regression > {args.max_latency_regression_pct:.0f}%",
            )
        )
        if not latency_ok:
            ok = False

        base_rate = float(baseline_metric.get("http_req_failed_rate", 0.0))
        cur_rate = float(current_metric.get("http_req_failed_rate", 0.0))
        rate_bad = cur_rate > base_rate + args.error_rate_budget
        rows.append(
            (
                scenario,
                f"error rate {cur_rate:.2%} vs {base_rate:.2%}",
                "PASS" if not rate_bad else f"FAIL — exceeded budget of +{args.error_rate_budget:.0%}",
            )
        )
        if rate_bad:
            ok = False

    if args.format == "json":
        print(json.dumps({"ok": ok, "rows": rows}, indent=2))
    else:
        print(table(rows, total_ok=ok))

    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
