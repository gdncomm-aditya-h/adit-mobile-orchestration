# Click test mock guardrail design

## Intent

Today a click case that needs a state the agent cannot reach (a server error, a rare flag, a list with enough items) becomes `needs manual run` in `ios-orchestration-verify-ticket` section 4 step 4. The engineer then has to drive it by hand. The agent should instead create the state itself, by mocking or by a temporary change, and drive the case, with clear guardrails so a mock never leaks into the PR or passes as a real result.

## Goals

- Server error, flag and data population states are reachable by the agent without the engineer.
- A mocked pass is always labelled as mocked, in the result table, the Jira comment and the PR body.
- No mock or temporary change can reach a commit.

## Non-goals

- No change to the design and wording checks.
- No new mock framework. Use the network tool already in the flow and a temporary patch.
- No mocking of anything outside the click test step.

## Anti-goals

- A mocked pass that looks like a real pass.
- A mock that changes the code path the case is meant to test.
- A temporary patch left in the worktree after verify.

## Constraints

- `skills/ios-orchestration-*`, `scripts/` and `hooks/hooks.json` are mirrored from agent-plugins#595. The change is made in that PR, then synced here with `tools/sync_from_pr.sh` and checked with `tools/sync_from_pr.sh --check`. This repo is not edited directly for those paths.
- `ticket_gate.py mark-verified` hashes the changed files, so the worktree must be back to its pre-mock state first.

## Approaches considered

1. Temporary code patch only. Works for everything and needs no tooling, but all the leak risk sits on one revert check and it can change the path under test.
2. Network-level mock only. Nothing in the source changes, but it cannot flip a local flag or local state.
3. Hybrid. Network mock first for server errors and data, a temporary patch only for flags and local state. Chosen, because it keeps source patches to the cases that need them.

## Design

Mock policy by state:

- Server error: network mock.
- Data population (for example five vouchers when only one exists): network mock when the data comes from a response, else a temporary patch. Allowed only for rendering and layout cases.
- Flag or local state: temporary patch.
- `api` and `tracker` rows: never mocked. The real path is the thing under test, so the row stays real or stays `needs manual run`.

Rules:

- The agent records the mock in the plan 5.3 row (new `Mock` note: what is mocked and how) so the engineer sees it at plan approval.
- A temporary patch is made as one patch file under `~/.claude/ios-ticket-flow/mocks/<KEY>/`, applied for the case and reverted right after. Before `mark-verified`, `git diff` must match the state recorded before the first mock. A mismatch is a `BLOCKER:`.
- A mocked case is recorded as `pass (mocked: <what>)`, never plain `pass`. A fail is still a fail.
- The Jira evidence comment and the PR body list every mocked case and what was mocked.
- When the mock cannot be set up (tool missing, patch does not apply), fall back to the current `needs manual run: <reason>`.

Files that change in the agent-plugins#595 PR:

- `ios-orchestration-verify-ticket`: section 4 step 4, result table statuses, the diff check before `mark-verified`.
- `ios-orchestration-enrich-plan`: 5.3 rows get the `Mock` note and the no-mock rule for `api` and `tracker`.
- `ios-orchestration-testforge-verify`: the `needs manual run` fallback tries a mock first.
- `ios-orchestration-ticket-to-pr`: PR body and Jira comment list mocked cases.

## Left to the builder

- Which network mock tool the flow can call, and whether it can return a padded list. NetworkLens is the tool the skills mention, but its mock support is not checked here.
- Exact wording of the sections and whether the diff check belongs in `ticket_gate.py` or in the skill text.
- Tests for any script change under `scripts/tests`.
