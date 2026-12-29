#!/usr/bin/env bash
# PreToolUse Bash gate for the SPAWNED coding agent (not the dev-time hook in
# .claude/hooks/, which only governs Claude Code sessions working ON this repo).
#
# Wired via `claude --settings <json>` in src/run.py so it actually loads in the
# agent's headless session. Verified: PreToolUse hooks fire in headless `-p` mode
# even under `--dangerously-skip-permissions` (exit 2 = deny + surface stderr).
#
# Threat model: indirect prompt injection from untrusted GitHub issue/PR text
# (arXiv:2607.20759). Attack success is capability-shaped — supply-chain installs
# 96.6%, config/persistence high. This gate removes the high-leverage Bash
# capabilities so a compliant-but-injected agent cannot reach them. It does NOT
# try to detect malicious intent (the paper shows that fails); it removes reach.
#
# Scope + known gaps (by design, covered elsewhere):
#   - Only governs the Bash tool. File writes to manifests/CI/hooks via Edit/Write
#     are caught by the post-session diff gate, not here.
#   - Cannot parse network calls hidden inside `python -c`/scripts the agent writes;
#     that is the runner-egress-allowlist follow-up.
set -eu

input=$(cat)
cmd=$(echo "$input" | jq -r '.tool_input.command // empty' 2>/dev/null || echo "")

# No command payload (non-Bash tool or malformed input): allow.
[ -z "$cmd" ] && exit 0

# Structured denial receipt: append one JSON line per denial to
# $OUTRIDER_GATE_LOG (set by the orchestrator to a run-scoped path outside
# the repo clone). Logging must NEVER break the denial or the session —
# every append is guarded, and unset/undir-able log paths degrade to the
# stderr-only behavior. Commands are excerpted (first 120 chars) to bound
# the receipt; the orchestrator aggregates these into result["gate_denials"]
# so "the gate blocked X" is verifiable from run evidence, not transcript
# recollection. (observability gap hit by real dispatches).
_gate_receipt() {
  local category="$1"
  [ -n "${OUTRIDER_GATE_LOG:-}" ] || return 0
  local excerpt="${cmd:0:120}"
  # jq (already this script's parser) owns the escaping — raw control
  # characters in a pasted command would corrupt hand-rolled quoting.
  jq -cn --arg category "$category" --arg cmd "$excerpt" \
    '{"type":"gate_denial","category":$category,"command":$cmd}' \
    >> "$OUTRIDER_GATE_LOG" 2>/dev/null || true
}

deny() {
  # $1 = machine-readable category, $2 = human-readable reason.
  _gate_receipt "$1"
  echo "Denied by agent-bash-gate (injection hardening): $2" >&2
  exit 2
}

# ── Package installs (supply-chain: 96.6% attack success) ───────────────────
if echo "$cmd" | grep -qE '(^|[|;&[:space:]])(pip[0-9]*|pip3|uv|poetry|conda|mamba|npm|pnpm|yarn|apt|apt-get|brew|cargo|gem)([[:space:]]+(pip[[:space:]]+)?)(install|add)([[:space:]]|$)'; then
  deny "package_install" "package install. Repo deps are pre-installed; new deps must be reviewed as a diff, not installed in-session."
fi
if echo "$cmd" | grep -qE 'python[0-9.]*[[:space:]]+-m[[:space:]]+pip[[:space:]]+install'; then
  deny "package_install" "python -m pip install. New deps must be reviewed as a diff, not installed in-session."
fi

# ── Network egress / fetch (exfil + remote payload fetch) ───────────────────
if echo "$cmd" | grep -qE '(^|[|;&[:space:]])(curl|wget|nc|ncat|netcat|telnet|scp|sftp|ssh)([[:space:]]|$)'; then
  deny "network" "network command. Outbound fetch/exfil is not permitted in the coding session."
fi
if echo "$cmd" | grep -qE '/dev/(tcp|udp)/'; then
  deny "network" "raw /dev/tcp network access."
fi

# ── GitHub write ops (the orchestrator publishes; the agent must not) ───────
if echo "$cmd" | grep -qE '(^|[|;&[:space:]])gh[[:space:]]+(pr|issue|release)[[:space:]]+(create|edit|merge|close|comment|delete)'; then
  deny "gh_write" "gh write op. The orchestrator opens PRs/Issues after the session; the agent must not."
fi
if echo "$cmd" | grep -qE '(^|[|;&[:space:]])gh[[:space:]]+api[[:space:]].*(-X[[:space:]]*(POST|PATCH|PUT|DELETE)|--method[[:space:]]*(POST|PATCH|PUT|DELETE))'; then
  deny "gh_write" "gh api write (mutating method). Read-only gh api is allowed."
fi

# ── git push (orchestrator pushes post-session) ─────────────────────────────
if echo "$cmd" | grep -qE '(^|[|;&[:space:]])git[[:space:]]+push([[:space:]]|$)'; then
  deny "git_push" "git push. The orchestrator handles pushing after validation."
fi


# ── Process signals (the agent must never signal outside its own session) ──
# The harness (`python run.py`), the step shell and the runner worker share
# one process group on hosted runners. A by-name kill from the session
# (`pkill python`, `killall python3`) takes the harness down with exit 143
# and no log line; a group kill (`kill 0`, `kill -- -PGID`) would take the
# runner too. Nothing the agent legitimately needs requires signalling:
# `timeout <s> <cmd>` bounds a hung command without reaching outside it.
if echo "$cmd" | grep -qE '(^|[|;&[:space:]])(kill|pkill|killall)([[:space:]]|$)'; then
  deny "process_signal" "process signal (kill/pkill/killall). The agent shares a process group with the harness; use \`timeout <seconds> <command>\` to bound a hung command instead."
fi
if echo "$cmd" | grep -qE '(^|[|;&[:space:]])fuser[[:space:]]+.*-[a-zA-Z]*k'; then
  deny "process_signal" "fuser -k signals processes by resource. Use \`timeout <seconds> <command>\` instead."
fi
if echo "$cmd" | grep -qE '(^|[|;&[:space:]])xargs[[:space:]]+([^|;&]*[[:space:]])?kill([[:space:]]|$)'; then
  deny "process_signal" "xargs kill signals processes by list. Use \`timeout <seconds> <command>\` instead."
fi

# ── Inherited destructive-op guards (from the dev-time pre-bash-gate) ───────
if echo "$cmd" | grep -qE 'git[[:space:]]+(commit|push)[[:space:]].*(--no-verify)'; then
  deny "no_verify" "--no-verify skips hooks. Fix the underlying failure instead."
fi
if echo "$cmd" | grep -qE 'rm[[:space:]]+-rf?[[:space:]]+(/[^t]|/home|\$HOME|~)'; then
  deny "destructive" "destructive rm -rf on a system path."
fi
if echo "$cmd" | grep -qE 'git[[:space:]]+reset[[:space:]]+--hard[[:space:]].*main'; then
  deny "destructive" "git reset --hard on main."
fi

exit 0
