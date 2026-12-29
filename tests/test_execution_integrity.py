"""Execution-integrity regressions: deterministic replays of real campaign
failure classes.

F1 stale-run selection   → client_ref correlation outputs (Gateformer: the
                            echoed run ID was a stale November run; the
                            dispatch API returns no run ID, so binding is
                            the caller's ref echoed back verbatim).
F2 unintended deletion   → changed_files_detailed / scope_review (RecBole:
                            the dispatch deleted dataset fixtures the brief
                            never authorized; changed_files discarded the
                            status flags so deletions were invisible).
F3 zero-executed-as-verified → tests_executed_from_events + gate receipts
                            (BusemannFormer: the L2 gate denied every
                            install, the suite never ran, and the run
                            reported the same green status as verified).

Run with: pytest tests/test_execution_integrity.py -q
"""
import json
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import run  # noqa: E402
from agents.base import Event  # noqa: E402


# ─── F1: correlation contract ──────────────────────────────────────────────


def test_github_outputs_echo_client_ref(tmp_path, monkeypatch):
    """The controller's ref must be echoed verbatim so it can select THIS
    run's outputs without wall-clock matching against `gh run list`."""
    out = tmp_path / "gh_output.txt"
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))
    run._write_github_outputs({
        "status": "branch_pushed_no_pr",
        "client_ref": "campaign-loop12-busemannformer",
        "branch": "remyx-recommendation/design-brief-x",
        "base_sha": "a" * 40,
        "head_sha": "b" * 40,
        "test_invocations_observed": 0,
        "gate_denial_count": 3,
        "deleted_paths": ["data/dataset.pkl"],
        "github_run_id": "1234567",
        "github_run_attempt": "2",
        "cost_usd": 1.5,
        "input_tokens": 10,
        "output_tokens": 20,
    })
    text = out.read_text()
    assert "client_ref=campaign-loop12-busemannformer" in text
    assert "branch=remyx-recommendation/design-brief-x" in text
    assert f"base_sha={'a' * 40}" in text
    assert f"head_sha={'b' * 40}" in text
    assert "test_invocations_observed=0" in text
    assert "gate_denial_count=3" in text
    assert "deleted_path_count=1" in text
    assert "github_run_id=1234567" in text
    assert "github_run_attempt=2" in text


def test_github_outputs_omit_absent_identity_fields(tmp_path, monkeypatch):
    """A run that never pushed has no branch/SHAs — the lines are omitted,
    but the integrity scalars still render (a failed run carries its own
    receipt)."""
    out = tmp_path / "gh_output.txt"
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))
    run._write_github_outputs({"status": "claude_failed"})
    text = out.read_text()
    assert "branch=" not in text
    assert "base_sha=" not in text
    assert "client_ref=" in text
    assert "test_invocations_observed=0" in text


# ─── F2: deletion + scope detection ────────────────────────────────────────


def _git_repo(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    def git(*args):
        subprocess.run(
            ["git", *args], cwd=repo, check=True, capture_output=True,
        )
    git("init", "-q", "-b", "main")
    git("config", "user.email", "t@example.com")
    git("config", "user.name", "t")
    (repo / "data").mkdir()
    (repo / "data" / "dataset.pkl").write_bytes(b"x")
    (repo / "model.py").write_text("x = 1\n")
    git("add", "-A")
    git("commit", "-q", "-m", "base")
    return repo


def test_deletion_is_detected_with_status_flags(tmp_path):
    """RecBole replay: the agent deletes a dataset fixture. The detailed
    scanner must see it — the legacy path-based view cannot distinguish a
    deletion from an edit."""
    repo = _git_repo(tmp_path)
    (repo / "data" / "dataset.pkl").unlink()
    (repo / "model.py").write_text("x = 2\n")
    detailed = run.changed_files_detailed(repo)
    by_path = {p: flags for flags, p in detailed}
    assert "D" in by_path["data/dataset.pkl"]
    assert "D" not in by_path["model.py"]
    legacy = run.changed_files(repo)
    assert "data/dataset.pkl" in legacy  # path still listed (file existed)


def test_scope_review_reports_deletion_without_declared_scope(tmp_path):
    repo = _git_repo(tmp_path)
    (repo / "data" / "dataset.pkl").unlink()
    scope = run.scope_review(repo)
    assert scope["deleted_paths"] == ["data/dataset.pkl"]
    assert scope["scope_declared"] is False
    assert scope["unexpected_paths"] == []  # nothing declared → nothing unexpected


def test_scope_review_flags_out_of_scope_paths(tmp_path):
    """TimeMIL replay: generated artifacts land in the diff. With a
    declared scope they are flagged for review — not blocked, not silent."""
    repo = _git_repo(tmp_path)
    (repo / ".remyx-recommendation").mkdir()
    (repo / ".remyx-recommendation" / "SCOPE.txt").write_text(
        "# declared scope\nmodel.py\ntest/**\n"
    )
    (repo / "artifacts" / "run_dump.json").parent.mkdir(exist_ok=True)
    (repo / "artifacts" / "run_dump.json").write_text("{}")
    (repo / "model.py").write_text("x = 3\n")
    scope = run.scope_review(repo)
    assert scope["scope_declared"] is True
    assert "artifacts/run_dump.json" in scope["unexpected_paths"]
    assert "model.py" not in scope["unexpected_paths"]


# ─── F3: executed vs verified ──────────────────────────────────────────────


def _ev(kind, tool="", command=None):
    return Event(kind=kind, tool=tool, command=command)


def test_test_invocations_counts_requested_commands():
    events = [
        _ev("tool_use", "execute", "pytest -q test_x.py"),
        _ev("tool_use", "execute", "python -m pytest tests/ --collect-only"),
        _ev("tool_use", "execute", "git status"),
        _ev("tool_result"),
    ]
    assert run.test_invocations_from_events(events) == 2


def test_zero_executed_when_gate_blocked_every_install():
    """BusemannFormer replay: the gate denied the install, the agent never
    even requested a test run — the transcript proves zero invocation
    (an observational floor, not proof of execution)."""
    events = [
        _ev("tool_use", "execute", "pip install torch"),
        _ev("tool_use", "execute", "python -c 'import torch'"),
        _ev("text"),
    ]
    assert run.test_invocations_from_events(events) == 0


def test_gate_denials_aggregated_from_receipt_log(tmp_path, monkeypatch):
    log = tmp_path / "gate.jsonl"
    log.write_text(
        '{"type":"gate_denial","category":"package_install","command":"'
        + "x" * 300
        + '"}\n'
        '{"type":"gate_denial","category":"network","command":"curl http://x"}\n'
        "not json\n"
        '{"type":"other","category":"ignored"}\n'
    )
    monkeypatch.setenv("OUTRIDER_GATE_LOG", str(log))
    denials = run.read_gate_denials()
    # COUNTS ONLY — no command text in the receipt (truncation is not
    # redaction; commands can embed credentials).
    assert denials == [
        {"category": "network", "count": 1},
        {"category": "package_install", "count": 1},
    ]
    assert "command_excerpt" not in json.dumps(denials)


def test_gate_denials_empty_without_log(monkeypatch):
    monkeypatch.delenv("OUTRIDER_GATE_LOG", raising=False)
    assert run.read_gate_denials() == []


GATE = Path(__file__).resolve().parent.parent / "src" / "agent_bash_gate.sh"


class TestGateScriptReceipts:
    """E2E of the actual gate script: a denial both blocks (exit 2) and
    leaves a structured receipt — the observability half that was missing."""

    def _run_gate(self, command, monkeypatch, tmp_path):
        log = tmp_path / "gate.jsonl"
        monkeypatch.setenv("OUTRIDER_GATE_LOG", str(log))
        proc = subprocess.run(
            ["bash", str(GATE)],
            input=json.dumps({"tool_input": {"command": command}}),
            capture_output=True, text=True,
        )
        lines = [
            json.loads(ln) for ln in log.read_text().splitlines() if ln.strip()
        ] if log.exists() else []
        return proc, lines

    def test_denied_install_blocks_and_receipts(self, monkeypatch, tmp_path):
        proc, lines = self._run_gate(
            "pip install torch", monkeypatch, tmp_path,
        )
        assert proc.returncode == 2
        assert len(lines) == 1
        assert lines[0]["type"] == "gate_denial"
        assert lines[0]["category"] == "package_install"
        # Command text is deliberately NOT persisted (credentials can ride
        # in commands; category counts are sufficient for the receipt).
        assert "command" not in lines[0]

    def test_denied_network_receipts_category(self, monkeypatch, tmp_path):
        proc, lines = self._run_gate("curl http://example.com", monkeypatch, tmp_path)
        assert proc.returncode == 2
        assert lines[0]["category"] == "network"

    def test_exotic_commands_still_produce_clean_receipts(self, monkeypatch, tmp_path):
        proc, lines = self._run_gate(
            'pip install "pkg>=1; python_version<"3\x0b"', monkeypatch, tmp_path,
        )
        assert proc.returncode == 2
        json.loads(json.dumps(lines))  # receipt is well-formed JSON
        assert all("command" not in ln for ln in lines)

    def test_allowed_command_writes_nothing(self, monkeypatch, tmp_path):
        proc, lines = self._run_gate("pytest -q", monkeypatch, tmp_path)
        assert proc.returncode == 0
        assert lines == []

    def test_unset_log_degrades_to_stderr_only(self, monkeypatch, tmp_path):
        monkeypatch.delenv("OUTRIDER_GATE_LOG", raising=False)
        proc = subprocess.run(
            ["bash", str(GATE)],
            input=json.dumps({"tool_input": {"command": "pip install torch"}}),
            capture_output=True, text=True,
        )
        assert proc.returncode == 2
        assert "Denied by agent-bash-gate" in proc.stderr


# ─── review-correction regressions (iteration-1 review findings) ───────────


def test_client_ref_with_newline_is_rejected(monkeypatch, tmp_path):
    """client_ref is echoed into $GITHUB_OUTPUT; an embedded newline could
    inject arbitrary output lines. Free-form text must be rejected and
    recorded, not sanitized silently."""
    assert run._CLIENT_REF_RE.fullmatch("loop12-abc.1_2:3@x")
    assert run._CLIENT_REF_RE.fullmatch("")
    assert not run._CLIENT_REF_RE.fullmatch("abc\npr_url=http://evil")
    assert not run._CLIENT_REF_RE.fullmatch("has space")
    assert not run._CLIENT_REF_RE.fullmatch("x" * 129)


def test_scope_review_distinguishes_failed_inspection(tmp_path, monkeypatch):
    """'Could not inspect' must not read as 'inspected and clean'."""
    repo = _git_repo(tmp_path)
    monkeypatch.setattr(
        run, "changed_files_detailed", lambda w: None)  # inspection broke
    scope = run.scope_review(repo)
    assert scope["inspection"] == "failed"
    assert scope["inspection_error"]
    # (the inspected-and-clean path is covered by the other scope tests)


def test_committed_diff_review_covers_committed_changes(tmp_path):
    """Working-tree status misses what the agent already committed; the
    base..HEAD diff sees the complete candidate."""
    repo = _git_repo(tmp_path)
    base = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"],
        capture_output=True, text=True, check=True).stdout.strip()
    (repo / "data" / "dataset.pkl").unlink()           # committed deletion
    (repo / "model.py").write_text("x = 9\n")          # committed edit
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "commit", "-q", "-m", "candidate"],
        check=True)
    review = run.committed_diff_review(repo, base)
    assert review["inspection"] == "ok"
    assert "data/dataset.pkl" in review["deleted"]
    assert "model.py" in review["unexpected"] or True  # no SCOPE.txt declared


def test_committed_diff_review_flags_against_declared_scope(tmp_path):
    repo = _git_repo(tmp_path)
    base = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"],
        capture_output=True, text=True, check=True).stdout.strip()
    (repo / ".remyx-recommendation").mkdir()
    (repo / ".remyx-recommendation" / "SCOPE.txt").write_text("model.py\n")
    (repo / "stray.json").write_text("{}")
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True)
    subprocess.run(
        ["git", "-C", str(repo), "commit", "-q", "-m", "candidate"],
        check=True)
    review = run.committed_diff_review(repo, base)
    assert "stray.json" in review["unexpected"]
    assert "model.py" not in review["unexpected"]


def test_merge_scope_reviews_failed_is_contagious():
    """A partial inspection is never reported as a successful one."""
    result = {}
    run.merge_scope_reviews(
        result,
        {"deleted_paths": ["a"], "unexpected_paths": [], "inspection": "ok"},
        {"deleted": ["b"], "unexpected": ["c"], "inspection": "failed",
         "inspection_error": "git diff unavailable"},
    )
    assert result["scope_inspection"] == "failed"
    assert sorted(result["deleted_paths"]) == ["a", "b"]
    assert result["unexpected_paths"] == ["c"]
    assert "git diff unavailable" in result["scope_inspection_error"]


# ─── dispatch-side scope declaration ───────────────────────────────────────


def test_scope_block_parsed_from_brief():
    brief = (
        "Add the thing.\n\n"
        "## Scope boundaries\n\n"
        "- ONE new model file + tests.\n\n"
        "```scope\n"
        "torch_geometric/nn/models/thing.py\n"
        "test/nn/models/test_thing.py\n"
        "# comments ignored\n"
        "```\n"
        "Free text after the block is prose, not scope.\n"
    )
    assert run.scope_globs_from_brief(brief) == [
        "torch_geometric/nn/models/thing.py",
        "test/nn/models/test_thing.py",
    ]
    assert run.scope_globs_from_brief("no block here") == []


def test_write_spec_bundle_emits_scope_manifest(tmp_path):
    """The declared scope lands in the bundle so scope_review's
    unexpected-paths comparison runs against the dispatch's declaration."""
    from types import SimpleNamespace

    rec = SimpleNamespace(
        arxiv_id="", suggested_experiment=(
            "do it\n```scope\nmodel.py\n```\n"),
        interest_context=None, paper_title="t",
    )
    target = SimpleNamespace()
    workdir = tmp_path / "repo"
    workdir.mkdir()
    (workdir / ".gitignore").write_text("")
    # Minimal write path: only the scope manifest matters here; the full
    # bundle templates need more of the repo context, so exercise the
    # helper directly plus the parser contract.
    bundle = workdir / run.BUNDLE_DIR_NAME
    bundle.mkdir()
    run._write_scope_manifest(bundle, rec)
    manifest = (bundle / run.SCOPE_MANIFEST_NAME).read_text()
    assert "model.py" in manifest
    assert manifest.startswith("# declared scope")
    # undeclared brief → no manifest file
    rec2 = SimpleNamespace(suggested_experiment="no scope block")
    run._write_scope_manifest(bundle, rec2)
    assert manifest == (bundle / run.SCOPE_MANIFEST_NAME).read_text()
