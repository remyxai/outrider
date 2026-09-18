"""The timeout-coupling preflight (`_check_timeout_headroom`).

GitHub does not expose a job's `timeout-minutes` to the steps inside it, so the
action cannot read it directly. When the workflow passes it via
`job-timeout-minutes` (`INPUT_JOB_TIMEOUT_MINUTES`), the action must fail fast —
before spending anything — if a single agent phase plus push overhead cannot fit
under the job wall. Otherwise the agent runs to its ceiling, GitHub cancels the
job at `timeout-minutes`, and the drafted branch is never pushed (surfacing as
`cancelled`, not a timeout). This is the footgun tracked in REMYX-325.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
import run  # noqa: E402


def test_fails_fast_when_agent_timeout_exceeds_job_wall(monkeypatch, caplog):
    # The exact numpyro run-2 case: agent-timeout=3600s (60m) == job wall 60m.
    # 3600 + 600 overhead > 3600, so one phase + push cannot fit -> exit 2.
    monkeypatch.setenv("INPUT_JOB_TIMEOUT_MINUTES", "60")
    with pytest.raises(SystemExit) as exc:
        run._check_timeout_headroom(3600)
    assert exc.value.code == 2


def test_passes_when_job_wall_has_headroom(monkeypatch):
    # numpyro run-3: agent-timeout=3600s under a 90m wall -> ok, no exit.
    monkeypatch.setenv("INPUT_JOB_TIMEOUT_MINUTES", "90")
    run._check_timeout_headroom(3600)  # must not raise


def test_advisory_only_when_job_minutes_unset(monkeypatch):
    # No job-timeout-minutes passed: no hard check, just the floor advisory.
    monkeypatch.delenv("INPUT_JOB_TIMEOUT_MINUTES", raising=False)
    run._check_timeout_headroom(1500)  # must not raise


def test_default_timeout_floor_is_reasonable(monkeypatch):
    # Default agent-timeout (1500s) fits comfortably under a 45m wall...
    monkeypatch.setenv("INPUT_JOB_TIMEOUT_MINUTES", "45")
    run._check_timeout_headroom(1500)  # must not raise
    # ...but not under a 30m one (1500 + 600 = 2100s > 1800s).
    monkeypatch.setenv("INPUT_JOB_TIMEOUT_MINUTES", "30")
    with pytest.raises(SystemExit):
        run._check_timeout_headroom(1500)


def test_non_integer_job_minutes_skips_check(monkeypatch):
    # A malformed value must not crash the run; skip the check, keep going.
    monkeypatch.setenv("INPUT_JOB_TIMEOUT_MINUTES", "not-a-number")
    run._check_timeout_headroom(3600)  # must not raise
