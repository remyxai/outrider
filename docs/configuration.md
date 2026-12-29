---
type: Configuration Reference
title: Configuration reference
description: Inputs, outputs, and status codes for the Outrider action.
resource: https://github.com/remyxai/outrider/blob/main/docs/configuration.md
tags: [outrider, configuration, reference]
timestamp: 2026-06-30T03:57:23Z
---

# Configuration reference

Inputs, outputs, and status codes for the Outrider action.

## Inputs

| Input | Default | Description |
|---|---|---|
| `interest-id` | `''` | Remyx ResearchInterest UUID. Required in every mode except `brief`, which takes its spec from `lead-content` and uses the interest (when set) only for repo context |
| `github-token` | `${{ github.token }}` | Override only for cross-repo controller patterns |
| `min-confidence` | `moderate` | Tier gate: `high` / `moderate` / `low` |
| `draft-mode` | `always` | `always` / `on_test_failure` / `never` |
| `rate-limit-days` | `7` | Cadence guard. Any value > 0 enables: skip the run if any **open** Remyx PR or Issue exists on the target. Engagement (merge or close) releases the gate. Set `0` to disable. The numeric value is otherwise ignored — kept as an on/off bit for compatibility with workflow files written for the prior sliding-window semantics. |
| `guardrails-allowlist` | `''` | Extra path globs Claude Code may modify, **added on top of** the defaults (`*.py`, `.remyx-recommendation/**`, `**/*.md`). Most repos won't need this. |
| `test-integration-policy` | `strict` | `strict` (demote to Issue if new tests don't import an existing module) / `soft` (open draft PR with warning) / `off` (skip the gate). Use `soft` for layer/component repos where standalone modules are the contribution. |
| `lead-content` | `''` | Markdown the agent reads as leading context. In `recommend` mode it replaces the paper's suggested experiment in SPEC.md (LEAD Issue → PR); in `brief` mode it is the whole spec. |
| `lookback` | `week` | Candidate pool window: `today` / `week` / `month` |
| `candidate-pool` | `25` | How many candidates the selection pass picks from |
| `agent` | `''` | Which coding-agent CLI runs the implementation: `''`/`claude` (Claude Code — the default and existing behavior), `codex` (OpenAI Codex), `backboard` (Backboard R-CLI). A separate axis from `provider`, which picks the *model*. Not every agent/provider pair is valid; the action rejects an impossible one up front and names the agent that does serve your provider. See [backends.md](backends.md) for the generated pair table. |
| `provider` | `''` | Model backend for the selected agent. `''` leaves the caller's own auth untouched; a named provider (`anthropic`, `openai`, `zai`, `moonshot`, `openrouter`) makes the action resolve that vendor's credential and endpoint; `custom` uses `model-base-url` with caller-supplied auth. An impossible agent/provider pair is refused up front — pair table in [backends.md](backends.md) |
| `model` | `''` | Model id for the selected agent. Use the id your provider lists; `mode: smoke` verifies one in seconds. Empty lets the agent pick its own default |
| `model-base-url` | `''` | Endpoint override. With `provider: custom` it is the endpoint; with a named provider an explicit URL still wins over the provider's default, with a warning in the log so the override is visible. Ignored, with a warning, for a native router, whose base-URL variable addresses its control plane rather than a model |
| `agent-timeout` | *(falls back to `claude-timeout`)* | Wall-clock seconds for each agent phase. Generalized name for `claude-timeout`, which still works — pass either; this one wins if both are set. Only Claude Code has a round-limit flag, so on `codex` and `backboard` this is the **only** spend bound: keep it tight on cron-driven installs, and well under the job's own `timeout-minutes`. |
| `claude-timeout` | `1500` | Wall-clock seconds for the agent calls. Raised from `900` in v1.7.24 — GLM sessions with staged synthesis routinely reach 15–20 min. Bump for very large repos; lower to cap cost. Superseded in name by `agent-timeout`; both are supported. |
| `python-version` | `3.11` | Python version `actions/setup-python` installs on the runner; the harness, the target's dependency pre-install and `python -m pytest` all use it. Match the target's `requires-python` (e.g. `3.12` for a repo that declares `>=3.12`) or the pre-install fails on the spot and the agent cannot run the repo's tests; the run logs the mismatch. |
| `pin-arxiv` | `''` | Optional `arxiv_id`. When set, the action implements that exact paper and skips the selection pass — use it for reproducible eval re-runs. The paper need not be in the candidate pool: it is looked up in the Remyx catalog, then on arxiv.org. Empty = normal selection. |
| `mode` | `recommend` | `recommend` (classic per-run flow) / `smoke` (verify the `agent`/`provider`/`model` wiring against the vendor in seconds and exit — no clone, no PR, no work; use it after changing a secret or a model id) / `weekly-summary` (post a weekly digest — see [weekly-summary.md](weekly-summary.md)) / `brief` (draft a PR from the design brief in `lead-content`, no arXiv anchor — `remyxai outrider trigger --brief` dispatches it) / `fidelity` / `convention` / `test` / `issue-convention` (standalone chain phases, for re-running a single phase against an existing PR or Issue) |
| `publish` | `pr` | `pr` pushes the branch, opens a draft PR and runs the inline chain; `branch` pushes the branch only — no PR, no chain — and leaves the evidence in the step summary and workflow artifact for the team to review via `gh` or the GitHub UI. |
| `job-timeout-minutes` | `''` | The GitHub job's own `timeout-minutes`, passed in so the action can preflight the coupling. GitHub does not expose a job's `timeout-minutes` to the steps inside it, so set this to match. When set, the action **fails fast at startup** — before spending — if a single agent phase plus push overhead (~10 min) cannot fit under the job wall; otherwise the job is cancelled mid-run and the drafted branch is never pushed (surfacing as `cancelled`, not a timeout). Empty skips the hard check but the action still logs the recommended `timeout-minutes` floor. **Rule of thumb:** `timeout-minutes ≥ ceil(agent-timeout / 60) + 10`, with extra headroom for multi-phase `recommend` runs. |
| `client-ref` | `''` | Optional caller correlation ID, echoed verbatim to the `client_ref` output, the execution receipt and run telemetry. The dispatch API returns no run id, so a controller that polls `gh run list` can bind to a STALE run — pass a unique ref and select the run whose outputs carry it. Invalid characters (anything outside `[A-Za-z0-9._:@-]`) are rejected with a warning and the output emits `client_ref=` empty. |
| `chain` | `true` | When `true`, `recommend` mode continues into the refinement chain (fidelity audit → convention pass → test gate for PRs, or convention pass alone for Issues) within the same run. Set `false` for cost-sensitive runs. |
| `pr-number` | `''` | PR number for standalone chain phases (`fidelity` / `convention` / `test`). Empty in `recommend` mode — the inline chain reads it automatically. |
| `issue-number` | `''` | Issue number for `mode: issue-convention`. Empty in `recommend` mode — the inline chain reads it automatically. |
| `weekly-discussion-id` | `''` | Discussion number (from its URL) or GraphQL node ID. Only read in `weekly-summary` mode. |


## Outputs

| Output | When | Description |
|---|---|---|
| `status` | always | Run outcome — see status codes below |
| `pr_url` | `pr_opened*` | URL of the opened PR |
| `pr_number` | `pr_opened*` | Number of the opened PR (handed to the inline refinement chain) |
| `issue_url` | `issue_opened*` | URL of the opened Issue |
| `issue_number` | `issue_opened*` | Number of the opened Issue (handed to the inline Issue-route pass) |
| `chain_fidelity_status` / `chain_convention_status` / `chain_test_status` | chain ran (PR route) | Per-phase outcome of the inline refinement chain. Declared as action outputs, so a downstream step can gate on `steps.<id>.outputs.chain_test_status` |
| `chain_draft_dropped` | chain ran | `true` when the test gate passed and moved the draft PR to ready-for-review; `false` when it stayed a draft |
| `client_ref` | always | The caller's `client-ref` input echoed verbatim (`''` when unset or rejected). Bind your dispatch request to THIS run's outputs instead of polling `gh run list` |
| `branch` / `base_sha` / `head_sha` | a branch was pushed | Immutable candidate identity: branch name, the commit it was cut from, and the final (bot-re-authored) head |
| `test_invocations_observed` | always | Test-runner commands observed requested in the agent transcripts. 0 = nothing even requested a test run (e.g. the bash gate blocked dependency installs) — NOT a verified outcome. >0 means commands were requested, not that they executed |
| `gate_denial_count` | always | Bash-gate denials this run, as per-category counts in the step summary. Actor-session attribution — not independently attested |
| `deleted_path_count` | always | Tracked files the candidate diff DELETES (working tree + committed diff vs the pinned base) — surfaced for review, never auto-blocked |
| `github_run_id` / `github_run_attempt` | always | The actual GitHub run id and attempt that executed this dispatch, for controller-side reconciliation |
| `candidates_considered` / `selection_rejected` | recommend mode | How many candidates the selection pass weighed, and how many it rejected |
| `arxiv` | when a paper was picked | arxiv_id |
| `tier` | when a paper was picked | `high` / `moderate` / `low` / `noise` |
| `cost_usd` | always | Model spend for this run, on whichever backend ran it (vendor rate card when the model has a row, else the agent CLI's own figure) |
| `input_tokens` / `output_tokens` | always | Token usage |
| `discussion_comment_url` | `weekly_summary_posted` | URL of the posted weekly digest comment |


## Status codes

### Recommend-mode outcomes

| Status | Meaning |
|---|---|
| `pr_opened` | PR opened ready-for-review (tests passed, `draft-mode != always`) |
| `pr_opened_draft` | PR opened as draft |
| `issue_opened_preflight` | Pre-flight Claude pass routed to Issue before implementation |
| `issue_opened` | Claude elected Issue-mode (wrote `OPEN_AS_ISSUE.md` instead of code) |
| `issue_opened_no_integration` | Diff adds code that nothing invokes |
| `issue_opened_stub_density` | New module is ≥50% stubs (`pass` / `NotImplementedError` / empty bodies) |
| `issue_opened_no_test_integration` | New tests don't import from any pre-existing module |
| `issue_opened_self_review` | Self-review judged the new code an orphan, unreachable from production. Body preserves Claude's implementation diff for manual review |
| `issue_opened_substitution` | Selection identified a replacement / pipeline-simplification / extension candidate; routed to Issue because the swap needs dep changes the PR guardrails block, or there's no existing call site to anchor against |
| `issue_opened_high_risk` | Diff Risk Score gate routed to a human-review Issue instead of a PR (implementation diff preserved in the Issue body) |
| `skipped_low_confidence` | Recommendation below `min-confidence` |
| `skipped_open_artifact` | An open Remyx PR or Issue from a prior run still exists on the target — engagement (merge or close) releases the gate |
| `skipped_issues_disabled` | The target repo has its Issues tab disabled (default on forks) and the scoped App token can't re-enable it. Enable with `gh repo edit <repo> --enable-issues` and the next run proceeds |
| `skipped_pr_exists` | Every candidate already has an open PR |
| `skipped_issue_exists` | Every candidate already has a prior Issue referencing the arxiv id — Outrider-opened OR maintainer-opened, open OR closed. Step summary differentiates "Already in flight" (open) vs "Already addressed" (closed). Reopen the Issue to re-engage |
| `skipped_external_issue_exists` | Selection pass surfaced an out-of-pool candidate but it's already in the team's attention |
| `skipped_by_selection_verification` | Selection pass verified every candidate against the repo and rejected all. The `selection_reasoning` payload renders in the step summary explaining why |
| `skipped_test_failure` | Tests failed AND `draft-mode: never` |
| `claude_failed` | Claude CLI exited non-zero |
| `rejected_path_violations` | Claude touched files outside the guardrails allowlist |
| `error` | Unhandled exception |

### Chain phase statuses (in `chain.*_status` outputs)

| Phase | Status | Meaning |
|---|---|---|
| **Fidelity** (PR route) | `fidelity_audited` | Coverage matrix posted; reference-impl anchor |
|  | `fidelity_audited_needs_judgment` | Coverage matrix posted; ≥1 item flagged for human review |
|  | `fidelity_audited_paper_anchored` | Coverage matrix posted; paper-abstract anchor (no reference impl available — paper-anchored degraded mode from v1.6.16) |
|  | `fidelity_audited_paper_anchored_needs_judgment` | Paper-anchored + needs-judgment |
|  | `fidelity_skipped_no_reference` | No reference URL **and** no arxiv abstract available — chain bails |
|  | `fidelity_skipped_not_bot` | PR not authored by `remyx-ai[bot]` |
|  | `fidelity_failed_clone` | Reference clone failed |
|  | `fidelity_failed_claude` | Audit Claude call failed or returned unparseable JSON |
| **Convention** (PR route) | `convention_aligned` | Body rewritten + non-algorithmic alignment patches applied |
|  | `convention_skipped_*` / `convention_failed_*` | See action source for full list |
| **Test gate** (PR route) | `test_passed` | Lint + tests passed; draft dropped to ready-for-review |
|  | `test_failed` | Lint or tests failed; `outrider:test-failed` label applied; PR stays draft |
| **Issue convention** (Issue route, v1.6.17) | `issue_convention_aligned` | Issue body rewritten to picked ISSUE_TEMPLATE shape |
|  | `issue_convention_aligned_no_fitting_template` | Templates exist but all bug/question kinds (e.g. bug-only repo); body still folded with scaffolding collapsed |
|  | `issue_convention_skipped_no_templates` | No `.github/ISSUE_TEMPLATE/` directory; body folded with scaffolding collapsed |
|  | `issue_convention_failed_claude` / `issue_convention_failed_patch` | Claude call or body PATCH failed |

### Brief mode (`mode: brief`)

| Status | Meaning |
|---|---|
| `pr_opened_brief` | PR opened from the design brief in `lead-content` |
| `brief_declined_open_as_issue` | The agent judged the brief too broad for a PR and wrote `OPEN_AS_ISSUE.md` instead. The branch is left unpushed for manual review; no Issue is opened |
| `skipped_brief_missing_lead_content` | `mode: brief` ran with an empty `lead-content` — the brief is the spec in this mode |
| `brief_failed` | Brief mode hit an unhandled error |

### `publish: branch` and the canary check (recommend and brief modes)

| Status | Meaning |
|---|---|
| `branch_pushed_no_pr` | Branch pushed, no PR object created (`publish: branch`) |
| `branch_pushed_canary_missing` | Branch pushed, but the final commit lacked the SPEC-acknowledgment canary trailer — a prompt-injection signal, flagged for review |
| `issue_opened_canary_missing` | Canary trailer missing with `publish: pr`: no PR is opened; an Issue points a human at the branch for review before promotion |

### Smoke mode (`mode: smoke`)

| Status | Meaning |
|---|---|
| `smoke_ok` | The `agent` / `provider` / `model` wiring answered a one-line prompt |
| `smoke_failed` | The wiring could not complete a call — the log names the failing credential, endpoint, or model id |

### Weekly summary mode

| Status | Meaning |
|---|---|
| `weekly_summary_posted` | Weekly digest comment posted to the configured Discussion |
| `weekly_summary_skipped_no_discussion_id` | `mode: weekly-summary` ran without a `weekly-discussion-id` |
| `weekly_summary_failed` | Weekly mode hit an unhandled error (nothing was posted) |
