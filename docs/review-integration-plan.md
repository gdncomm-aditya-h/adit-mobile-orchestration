# Plan: add /code-review and security-review to the ios-orchestration review pipeline (agent-plugins#595)

## Context

Coworker asked two things: is `/code-review` in the orchestration review pipeline, and can we add the `security-review` plugin so changes introduce no new flagged issues.

Findings today (all in PR #595, branch `adit/orchestration/mobile-ios-orchestration`, mirrored here):
- Review loop is only `ponytail:ponytail-audit` then `ponytail:ponytail-review` in `skills/ios-orchestration-audit-changes/SKILL.md`. Fallback is `ecc:code-reviewer` or `swift-review`.
- Nothing calls `/code-review` or `/security-review`. "Security" appears only as the words "security hole" in the must-fix tier (audit-changes:16).
- `ticket-to-pr` runs audit-changes (2 rounds) at step 5.1, then verify-ticket at 5.3. `ticket_gate.py` (PreToolUse hook) blocks commit, push and `gh pr create` until the verified marker exists and file hashes match.
- `plugins/security-review` in agent-plugins is one command, `/security-review:security-review`. It `curl`s its prompt live from `anthropics/claude-code-security-review` and adds a local evidence-calibration addendum. Model opus, effort high, read-only tools.
- `/code-review` (docs): local mode reviews a branch or range, `--max-findings`, effort low to max, findings returned as a list with file, summary, category. `ultra` is cloud and not available everywhere, so do not depend on it.

Answer to coworker: no, not yet. This plan adds both.

## Decisions

- Gate strength (user chose): hard gate on new High and Critical security findings. Lower severities and code-review findings feed the fix loop and are reported, but do not block.
- Scope of "new": review runs on the branch diff against the merge-base, so findings are about changed lines. Gate passes when zero unresolved High/Critical remain for the current diff hash.
- Use local `/code-review`, never `ultra`.

## Changes (all in agent-plugins#595 first, then mirror here)

Never edit mirrored files in this repo. Change the PR, then run `tools/sync_from_pr.sh` and `tools/sync_from_pr.sh --check` (AGENTS.md:8, CONTRIBUTING.md).

1. `skills/ios-orchestration-audit-changes/SKILL.md`
   - Add Loop 3: `/code-review <merge-base>...HEAD` at default effort with `--max-findings default`. Map findings into the existing tiers (must fix, should fix, nice to have). Keep `ponytail:ponytail-review` as loop 2; `/code-review` replaces `ecc:code-reviewer` as the fallback.
   - Add Loop 4: `/security-review:security-review` on the same diff. Always the plugin-qualified name, since a built-in `/security-review` exists. Tier: Critical and High are must fix, Medium is should fix, Low is nice to have.
   - After the last round, write the result (counts, highest severity, diff hash) through the gate script (item 2).
   - Keep the round cap (2 from ticket-to-pr, 5 standalone). If High/Critical remain at the cap, stop and report; do not loop forever.
2. `scripts/ticket_gate.py` (plus a small test in `scripts/tests/test_gate.py`)
   - New subcommand `record-review` storing `{code_review, security_high, security_crit, diff_hash}` in the existing ticket state dir.
   - `mark-verified` refuses when the record is missing, stale (hash differs from current changed files) or has High/Critical > 0. Reuse the hash logic at `ticket_gate.py:168`. Fail closed while a ticket is armed, matching :338-343.
3. `skills/ios-orchestration-ticket-to-pr/SKILL.md:62-65`
   - Step 5.1 text mentions the two new loops. Step 5.3 already checks the marker via `ticket_gate.py list`; add the review record to what it checks. Also say that a fix after verify invalidates the record (hash changes), so review reruns.
4. `skills/ios-orchestration-verify-ticket/SKILL.md:75-79`
   - Decide step reads the review record before `mark-verified`.
5. `scripts/doctor.py:62-63, 89-90` (plus `scripts/tests/test_doctor.py:181-183`)
   - Add `security-review` to the required plugin list and an "audit engine" style row. Missing plugin means audit-changes cannot satisfy the gate, so doctor must say so.
6. `skills/ios-orchestration-review-open-prs/SKILL.md:131`
   - Optional, separate follow-up: run `/security-review:security-review` on the PR diff for the batch reviewer. Out of scope for this plan unless asked.

## Mirror repo (this repo) after the PR change

- `tools/build_diagram.py:27-29, 43` and `tools/build_flow_diagram.py:117-121, 159, 248-249`: add code-review and security-review chips to the audit node and phase table.
- `README.md:32, 81` and `docs/ticket-flow.md:31, 73`: update skill table, mermaid node, sequence line and section 5 text.
- Run `python3 tools/build_diagram.py` and `python3 tools/build_flow_diagram.py` (CI fails on stale `assets/dependency-graph.svg` and `assets/ticket-to-pr-workflow.svg`).
- Doc style from AGENTS.md: plain sentences, no em dashes, no bold labels on list items, sentence-case headings.

## Risks and open items

- Live `curl` of the upstream prompt: a gate that depends on remote text can change behavior silently or fail offline. Ask the plugin owner to pin the fetch to a commit SHA, or vendor the prompt. Until then, treat a failed fetch as a failed review (gate stays closed) rather than a pass.
- Severity names from `/code-review` were not confirmed in the docs (categories like `correctness`, no fixed severity labels). The hard gate applies only to security-review severities, which the upstream prompt defines as HIGH, MEDIUM, LOW. Confirm that Critical maps to HIGH.
- Cost and time: opus at high effort per round, twice per ticket at most. Check this is acceptable.
- False positives can stall the gate. Escape hatch: the user can record a reviewed exception through the gate script with a reason; do not let the agent do it silently. Decide whether to include this.
- `docs/DESIGN.md` and `docs/troubleshooting.md` were not read; check them for step lists during implementation.
- security-review plugin is Claude Code only (no Codex command surface); fine for this flow.

## Verification

- `python3 -m unittest discover -s scripts/tests` and `python3 -m unittest discover -s tests` in this repo after sync.
- New gate tests: no record denies `mark-verified`; stale hash denies; High > 0 denies; clean record allows; error while armed denies.
- `tools/sync_from_pr.sh --check` exits 0 after sync.
- Diagram scripts rerun with no diff left over (`git status` clean for `assets/`).
- Dry run on a throwaway branch: introduce an obvious injection or hardcoded secret in a Swift/script change, confirm security-review flags it, audit-changes fixes it within the cap, and `git commit` is denied until the record is clean.
