"""Conftest for the legacy live-server smoke suites.

The five legacy smoke scripts (``test_business.py``, ``test_jobs.py``,
``test_performance.py``, ``test_resilience.py``, ``test_security.py``)
were moved from the repo root into this directory so they are wired into
the pytest tree and CI.  They target a *running* API + database stack, so
they are skipped by default and only executed when ``--run-legacy-smoke``
is passed (the dedicated CI job supplies a live server).

The scripts retain their own ``main()``/``if __name__ == "__main__"``
entry points; the ``legacy_smoke`` marker makes that intent explicit and
usable from ``pytest -m legacy_smoke --run-legacy-smoke``.
"""

from __future__ import annotations

from pathlib import Path

import pytest

_DIR = Path(__file__).resolve().parent


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--run-legacy-smoke",
        action="store_true",
        default=False,
        help="Run the legacy live-server smoke suites (requires a running API + DB).",
    )


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(
    config: pytest.Config,
    items: list[pytest.Item],
) -> None:
    """Mark legacy-smoke tests and skip them unless explicitly requested."""
    run_smoke = config.getoption("--run-legacy-smoke")
    for item in items:
        module_path = Path(str(item.path))
        if not module_path.is_relative_to(_DIR):
            continue
        item.add_marker(pytest.mark.legacy_smoke)
        if not run_smoke:
            item.add_marker(pytest.mark.skip(reason="legacy live-server smoke suite — pass --run-legacy-smoke to run."))
