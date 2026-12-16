from __future__ import annotations

from pathlib import Path


def test_core_worker_does_not_schedule_content_extraction() -> None:
    source = Path("entrypoints/worker_main.py").read_text(encoding="utf-8")
    assert "run_content_extraction_loop" not in source
    assert "content_extraction" not in source
    assert "content-extraction" not in source

    # Sanity check: unrelated core loops still present.
    for token in (
        "_run_worker_loop",
        "_run_discovery_loop",
        "run_account_purge_loop",
        "run_provider_refresh_loop",
        "run_session_cleanup_loop",
        "run_monitoring_evaluator_loop",
        "_run_backup_loop",
        "_run_health_server",
    ):
        assert token in source
