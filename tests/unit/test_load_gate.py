"""Regression-gate logic for the k6 load suite (E3).

Verifies ``tests/load/compare_baseline.py``:
* PASS when the current run matches the recorded baseline.
* FAIL on p95 regression beyond the tolerance.
* FAIL on error-rate regression beyond the budget.
* FAIL when a scenario produced too few requests (harness breakage).
* ``--record`` refreshes the baseline file.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from tests.load.compare_baseline import (
    DEFAULT_MIN_REQUESTS,
    extract_summary,
    load_results,
    make_baseline,
)

_SCENARIO = "search_load"


def _k6_summary(p95: float, avg: float, failed_rate: float, count: int) -> dict:
    return {
        "root_group": {},
        "metrics": {
            "http_req_duration": {"p(95)": p95, "avg": avg},
            "http_req_failed": {"fails": 0, "passes": count, "value": failed_rate},
            "http_reqs": {"count": count, "rate": 1.0},
        },
    }


@pytest.fixture
def gate_dir(tmp_path: Path) -> Path:
    results = tmp_path / "results"
    results.mkdir()
    baseline = {"tests": {_SCENARIO: {"p95_ms": 100.0, "http_req_failed_rate": 0.0, "http_reqs": 200}}}
    (tmp_path / "baseline.json").write_text(json.dumps(baseline), encoding="utf-8")
    return tmp_path


def _write_current(gate_dir: Path, p95: float, rate: float = 0.0, count: int = 200) -> None:
    summary = _k6_summary(p95=p95, avg=p95 / 2, failed_rate=rate, count=count)
    (gate_dir / "results" / f"{_SCENARIO}.json").write_text(json.dumps(summary), encoding="utf-8")


def _run_gate(gate_dir: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [
            sys.executable,
            str(Path(__file__).resolve().parent.parent.parent / "tests/load/compare_baseline.py"),
            "--results-dir",
            str(gate_dir / "results"),
            "--baseline",
            str(gate_dir / "baseline.json"),
        ],
        capture_output=True,
        text=True,
    )


def test_ok_when_match(gate_dir: Path) -> None:
    _write_current(gate_dir, p95=100.0)
    result = _run_gate(gate_dir)
    assert result.returncode == 0


def test_ok_within_tolerance(gate_dir: Path) -> None:
    _write_current(gate_dir, p95=115.0)
    result = _run_gate(gate_dir)
    assert result.returncode == 0


def test_fail_on_latency_regression(gate_dir: Path) -> None:
    _write_current(gate_dir, p95=125.0)
    result = _run_gate(gate_dir)
    assert result.returncode == 1
    assert "regression" in result.stdout


def test_fail_on_error_rate_budget(gate_dir: Path) -> None:
    _write_current(gate_dir, p95=100.0, rate=0.10)
    result = _run_gate(gate_dir)
    assert result.returncode == 1


def test_fail_on_too_few_requests(gate_dir: Path) -> None:
    _write_current(gate_dir, p95=100.0, count=DEFAULT_MIN_REQUESTS - 1)
    result = _run_gate(gate_dir)
    assert result.returncode == 1
    assert "too few requests" in result.stdout


def test_record_writes_valid_baseline(gate_dir: Path) -> None:
    _write_current(gate_dir, p95=99.5, count=300)
    result = subprocess.run(
        [
            sys.executable,
            str(Path(__file__).resolve().parent.parent.parent / "tests/load/compare_baseline.py"),
            "--results-dir",
            str(gate_dir / "results"),
            "--baseline",
            str(gate_dir / "baseline.json"),
            "--record",
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0
    written = json.loads((gate_dir / "baseline.json").read_text(encoding="utf-8"))
    assert written["tests"][_SCENARIO]["p95_ms"] == 99.5


def test_extract_summary_new_and_legacy_shape(tmp_path: Path) -> None:
    old = tmp_path / "old.json"
    old.write_text(
        json.dumps(
            {
                "metrics": {
                    "http_req_duration": {"values": {"p(95)": 42.0, "avg": 20.0}},
                    "http_req_failed": {"values": {"rate": 0.01}},
                    "http_reqs": {"values": {"count": 50}},
                }
            }
        ),
        encoding="utf-8",
    )
    assert extract_summary(old)["p95_ms"] == 42.0

    new = tmp_path / "new.json"
    new.write_text(json.dumps(_k6_summary(p95=7.0, avg=3.0, failed_rate=0.02, count=60)), encoding="utf-8")
    assert extract_summary(new)["p95_ms"] == 7.0
    assert extract_summary(new)["http_reqs"] == 60


def test_load_results_and_make_baseline_roundtrip(tmp_path: Path) -> None:
    results_dir = tmp_path / "results"
    results_dir.mkdir()
    (results_dir / f"{_SCENARIO}.json").write_text(
        json.dumps(_k6_summary(p95=8.0, avg=4.0, failed_rate=0.0, count=70)), encoding="utf-8"
    )
    results = load_results(results_dir)
    assert _SCENARIO in results
    baseline = make_baseline(results)
    assert baseline["tests"][_SCENARIO]["p95_ms"] == 8.0
