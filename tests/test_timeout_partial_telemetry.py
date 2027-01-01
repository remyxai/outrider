"""Timeout partial-output telemetry: content-free counters, no content.

A timed-out one-shot agent call used to report nothing but the wall
clock — the usage envelope is written at the end, which a killed process
never does, so "produced nothing" and "produced a lot and was killed"
were indistinguishable in the record. The fix keeps only the SHAPE of
the partial output: character counts, and for line-delimited JSON the
event count and last event type.

Run with: pytest tests/test_timeout_partial_telemetry.py -q
"""
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
import run  # noqa: E402


def _raise_timeout(stdout: str, stderr: str = ""):
    def fake_run(cmd, **kwargs):
        raise subprocess.TimeoutExpired(
            cmd, kwargs.get("timeout", 60), output=stdout, stderr=stderr
        )
    return fake_run


def test_timeout_reports_char_counts(tmp_path, monkeypatch):
    monkeypatch.setattr(
        run.subprocess, "run", _raise_timeout("x" * 900, "y" * 40)
    )
    ok, text, events = run._run_agent(["claude"], "prompt", tmp_path, 1500)
    assert ok is False and events == []
    assert "timed out after 1500s" in text
    assert "stdout_chars=900" in text
    assert "stderr_chars=40" in text


def test_timeout_counts_stream_events_and_last_type(tmp_path, monkeypatch):
    partial = "\n".join(
        [json.dumps({"type": "system", "subtype": "init"}),
         json.dumps({"type": "assistant"}),
         '{"type": "user", "trunc'  # killed mid-line
         ]
    )
    monkeypatch.setattr(run.subprocess, "run", _raise_timeout(partial))
    _, text, _ = run._run_agent(["claude"], "prompt", tmp_path, 60)
    assert "stream_events=2" in text
    assert "last_event_type=assistant" in text
    # the truncated tail contributes no phantom event


def test_timeout_with_no_output_reports_zeroes(tmp_path, monkeypatch):
    monkeypatch.setattr(run.subprocess, "run", _raise_timeout("", ""))
    _, text, _ = run._run_agent(["claude"], "prompt", tmp_path, 60)
    assert "stdout_chars=0" in text and "stderr_chars=0" in text
    assert "stream_events" not in text  # nothing parseable, nothing claimed


def test_timeout_retains_no_content(tmp_path, monkeypatch):
    """Content-free by construction: transcript text never survives."""
    secret_text = '{"type": "assistant", "message": "the password is hunter2"}'
    monkeypatch.setattr(
        run.subprocess, "run",
        _raise_timeout(secret_text, "fatal: secrets in stderr"),
    )
    _, text, _ = run._run_agent(["claude"], "prompt", tmp_path, 60)
    assert "hunter2" not in text
    assert "fatal: secrets" not in text
    assert "secrets" not in text


def test_none_output_is_tolerated(tmp_path, monkeypatch):
    """TimeoutExpired attrs can be None on some paths; must not crash."""
    def fake_run(cmd, **kwargs):
        raise subprocess.TimeoutExpired(cmd, 60)
    monkeypatch.setattr(run.subprocess, "run", fake_run)
    _, text, _ = run._run_agent(["claude"], "prompt", tmp_path, 60)
    assert "stdout_chars=0" in text


def test_bytes_partial_output_is_decoded_not_strrepr(tmp_path, monkeypatch):
    """TimeoutExpired attrs can arrive as bytes; str() would yield a
    b'…' literal that breaks counting and JSON parsing."""
    monkeypatch.setattr(
        run.subprocess, "run",
        _raise_timeout('{"type": "assistant"}\n'.encode(), b"\xff\xfe"))
    _, text, _ = run._run_agent(["claude"], "prompt", tmp_path, 60)
    assert "stdout_chars=22" in text
    assert "stream_events=1" in text and "last_event_type=assistant" in text
    assert "b'" not in text


def test_unknown_event_type_reports_other_not_payload(tmp_path, monkeypatch):
    """The category diagnostic is allowlisted — a payload-controlled type
    string is never copied into the supposedly content-free suffix."""
    hostile = '{"type": "leaked-<script>content"}'
    monkeypatch.setattr(run.subprocess, "run", _raise_timeout(hostile))
    _, text, _ = run._run_agent(["claude"], "prompt", tmp_path, 60)
    assert "last_event_type=other" in text
    assert "leaked" not in text and "<script>" not in text


def test_non_string_event_type_does_not_raise(tmp_path, monkeypatch):
    """Malformed partial output (type as list/dict) must not break
    timeout handling — unhashable values are reported as 'other'."""
    hostile = '{"type": ["not", "hashable"]}'
    monkeypatch.setattr(run.subprocess, "run", _raise_timeout(hostile))
    _, text, _ = run._run_agent(["claude"], "prompt", tmp_path, 60)
    assert "last_event_type=other" in text
    hostile2 = '{"type": {"nested": "object"}}'
    monkeypatch.setattr(run.subprocess, "run", _raise_timeout(hostile2))
    _, text, _ = run._run_agent(["claude"], "prompt", tmp_path, 60)
    assert "last_event_type=other" in text
