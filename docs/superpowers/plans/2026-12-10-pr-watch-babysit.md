# pr-watch babysit implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let `ios-orchestration-pr-watch` babysit several of the user's PRs with a chosen time cap, and notice top-level comments, "changes requested" reviews and approval.

**Architecture:** One `pr_watch.sh` process per PR, still one event then exit. The script gains `--since`, `--from`, a wider `comments` event and an `approved` event. The skill owns intake, the start question, the deadline and re-arming with the remaining time and a fresh `--since`.

**Tech Stack:** Bash with `gh` and `jq`, Markdown skill, `python3 -m unittest`, `tools/sync_from_pr.sh`.

**Spec:** `docs/superpowers/specs/2026-12-10-pr-watch-babysit-design.md`

## Global Constraints

- Edit only in the agent-plugins checkout `/Users/aditya.h/Documents/work/repos/agent-plugins`, branch `adit/orchestration/mobile-ios-orchestration` (agent-plugins#595), under `plugins/mobileapps/ios/`. Never edit `skills/ios-orchestration-*`, `scripts/` or `hooks/hooks.json` in this repo by hand.
- Plain sentences in docs and skill text. No em dashes, no bold labels on list items, sentence-case headings.
- Event order in the script stays: merged, closed, dirty, ci_fail, comments, approved, ready, timeout.
- Default baseline for `--since` is the script start time. Default `--from` is `draft`. "Until merged" is 604800 seconds (7 days). Defaults for the start question are draft and 8 hours (28800 seconds).
- The script stays read-only. Never merge, never mark ready, never force push.
- Only PRs authored by the current `gh` user are watched.
- Commit and push only when the user asks. The commit steps mark where to ask.
- No `ci_fail` change, no Jenkins handling, no cron, no `Monitor`.

## Review Focus

- A top-level comment written by the current user must not fire (script test, Task 1).
- A PR already approved at start must not fire `approved`, so a re-arm stays quiet (script test, Task 2).
- A draft PR under `--from ready` must stay silent except for `merged` and `closed` (script test, Task 3).
- Remaining time of 0 or less at re-arm: stop and say the cap is reached, never pass a non-positive `--timeout` (manual check, Task 4).
- A list URL that resolves to no PR of the current user: stop with a one-line message and start nothing (manual check, Task 4).
- `--key` given with more than one PR: refuse in one line (manual check, Task 4).

---

### Task 1: Top-level comments and changes requested

**Files:**
- Modify: `plugins/mobileapps/ios/scripts/pr_watch.sh`
- Test: `plugins/mobileapps/ios/scripts/tests/test_pr_watch.py`

**Interfaces:**
- Produces: option `--since <ISO-8601 UTC time>` (default: start time, validated as `^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:]{8}Z$`, bad value prints the `error` event). Event `comments` with a detail naming the kind: `N unresolved review thread(s)`, `N new PR comment(s)`, `changes requested by <login>`, joined by `; ` when several apply. Task 2 and Task 3 build on this script.

- [ ] Extend the test helper `view()` with `comments=()`, `reviews=()` and `decision=""` defaults that add `comments`, `reviews` and `reviewDecision` to the fake `gh pr view` JSON. A comment is `{"author": {"login": ..}, "createdAt": ..}`, a review is `{"author": {"login": ..}, "state": ..., "submittedAt": ..}`.
- [ ] Add tests, all run with `--since 2026-01-01T00:00:00Z`: `test_new_pr_comment_by_other_fires` (comment at 2026-06-01 by `reviewer` gives `comments`), `test_old_pr_comment_ignored` (comment at 2025-06-01 gives `timeout`), `test_own_pr_comment_ignored` (author `me` gives `timeout`), `test_changes_requested_fires` (review state `CHANGES_REQUESTED` at 2026-06-01 by `reviewer` gives `comments`), `test_bad_since_is_error` (`--since yesterday` gives `error`, exit 1). Extend `run_watch` to accept extra args before the fixed `--interval`/`--timeout`.
- [ ] Run `python3 -m unittest scripts.tests.test_pr_watch` from `plugins/mobileapps/ios` (or `python3 -m unittest discover -s scripts/tests -k pr_watch`). Expected: the five new tests FAIL, existing tests pass.
- [ ] Add `comments,reviews,reviewDecision` to the `--json` list of `gh pr view`. Parse `--since`. Compare ISO strings in `jq` with `> $since` against `createdAt` and `submittedAt`, excluding the current user (`$ME`). Combine the thread count and the new kinds into one `comments` emit.
- [ ] Re-run the tests. Expected: all pass.
- [ ] Commit (ask the user first): `feat: pr-watch notices top-level comments and changes requested`.

### Task 2: Approved event

**Files:**
- Modify: `plugins/mobileapps/ios/scripts/pr_watch.sh`
- Test: `plugins/mobileapps/ios/scripts/tests/test_pr_watch.py`

**Interfaces:**
- Consumes: `view(decision=...)` from Task 1.
- Produces: event `approved` with detail `approved by review`. Fires when `reviewDecision` is `APPROVED` and the first poll of this run did not see `APPROVED`. Checked after `comments`, before `ready`.

- [ ] Add tests: `test_approved_after_start_fires` (first poll `""`, then `APPROVED`: write the first view, start the watch with `--interval 1 --timeout 5` in the background, rewrite `view.json` to approved, expect `approved`), `test_already_approved_does_not_fire` (`decision="APPROVED"` from the start gives `timeout`). Use `subprocess.Popen` for the first, the rest of the harness unchanged.
- [ ] Run the two tests. Expected: FAIL.
- [ ] Record `initial_decision` on the first successful poll next to `was_draft`, add `reviewDecision` handling, emit `approved` per the Interfaces rule.
- [ ] Run the full `test_pr_watch` module. Expected: all pass.
- [ ] Commit (ask the user first): `feat: pr-watch reports approval`.

### Task 3: Watch from draft or ready

**Files:**
- Modify: `plugins/mobileapps/ios/scripts/pr_watch.sh`
- Test: `plugins/mobileapps/ios/scripts/tests/test_pr_watch.py`

**Interfaces:**
- Produces: option `--from draft|ready` (default `draft`, any other value prints the `error` event). With `ready`, while the PR is a draft only `merged`, `closed` and `timeout` can fire. When it leaves draft, `ready` fires (existing transition rule), then normal events follow.

- [ ] Add tests: `test_from_ready_silent_on_draft` (draft PR with a changes-requested review and a conflict, `--from ready`, gives `timeout`), `test_from_draft_fires_on_draft` (same view, default, gives `dirty`), `test_from_ready_merged_still_fires` (draft, `state="MERGED"`, gives `merged`), `test_bad_from_is_error`.
- [ ] Run them. Expected: FAIL.
- [ ] Parse `--from`. When it is `ready` and `draft` is `true`, skip the dirty, ci_fail, comments and approved checks for that poll (keep the merged and closed checks above them and the timeout check below).
- [ ] Run the full module. Expected: all pass.
- [ ] Commit (ask the user first): `feat: pr-watch can wait for ready`.

### Task 4: Skill intake, questions and re-arm

**Files:**
- Modify: `plugins/mobileapps/ios/skills/ios-orchestration-pr-watch/SKILL.md` (frontmatter `description` and `argument-hint`, section 1, section 2 table)

**Interfaces:**
- Consumes: the script options and events from Tasks 1 to 3.
- Produces: the skill contract used by `ios-orchestration-ticket-to-pr`: `ios-orchestration-pr-watch <PR URL> --key <KEY>` still starts with no question and uses the defaults.

- [ ] Update `argument-hint` to `<PR number | PR URL | PR list URL>... [--repo owner/repo] [--key IOS-123]` and the description to mention several PRs, a chosen time cap and approval.
- [ ] Rewrite section 1.2 (intake): accept several numbers or URLs, or one list URL. For a list URL read only its `q` value and run `gh pr list --repo <repo> --search "<q>" --json number,url,author`; say that other URL parts were ignored. Keep only PRs whose `author.login` equals `gh api user -q .login` and name the skipped ones. Zero PRs left: stop in one line. `--key` with more than one PR: refuse in one line. The ticket key of each PR comes from its branch name.
- [ ] Add the start question, standalone only, in one message: the PR list to confirm when it came from a list URL, draft or ready (`--from`), and how long (2 hours = 7200, 8 hours = 28800, until merged = 604800). When started with a single PR and `--key` (from ticket-to-pr), ask nothing and use draft and 28800.
- [ ] Rewrite section 1.3: record `DEADLINE=$(( $(date +%s) + CAP ))` once. Start one `pr_watch.sh` per PR with `run_in_background: true`, passing `--from`, `--timeout <CAP>` and `--since <start time in UTC>`. Print one line of stop conditions, for example "watching 3 PRs for 2h, stops on merge, close or time". Keep "do not start a second copy for the same PR".
- [ ] Update section 2: every re-arm passes `--timeout $(( DEADLINE - now ))` and `--since` set to the UTC time the event line was received. If the remaining time is 0 or less, report that the cap is reached and stop. Add the row `approved`: report in one line, keep watching. Add to the `comments` row: for a `changes requested` or `PR comment` detail, `ios-orchestration-reply-pr-comments` does not read top-level comments or review summaries, so report the text to the engineer and ask what to do, then watch again. Say that events from different PRs are handled one at a time.
- [ ] Verify by reading: the skill text contains no em dash, no bold list labels, and the three Review Focus manual checks (non-positive remaining time, list URL with no own PRs, `--key` with several PRs) each have a sentence that handles them. Run `grep -nP '\xe2\x80\x94' plugins/mobileapps/ios/skills/ios-orchestration-pr-watch/SKILL.md`. Expected: no output.
- [ ] Commit (ask the user first): `feat: pr-watch babysits several PRs with a time cap`.

### Task 5: Mirror, docs, version

**Files:**
- Modify: `skills/ios-orchestration-pr-watch/SKILL.md`, `scripts/pr_watch.sh`, `scripts/tests/test_pr_watch.py` (by sync only), `README.md` and `docs/` where they list `pr-watch` events, `VERSION`, `.claude-plugin/plugin.json`, `CHANGELOG.md`

- [ ] In this repo run `SRC_DIR=/Users/aditya.h/Documents/work/repos/agent-plugins tools/sync_from_pr.sh`, then `SRC_DIR=/Users/aditya.h/Documents/work/repos/agent-plugins tools/sync_from_pr.sh --check`. Expected: `identical`.
- [ ] Run `grep -rn "pr-watch\|pr_watch" README.md docs` and update the events or behavior text where it is now wrong (new events `approved`, several PRs, time cap). Check `skills/ios-orchestration-ticket-to-pr/SKILL.md` line 77 mentions of wake events: if it needs `approved`, make that edit in agent-plugins first, then sync again.
- [ ] Bump `VERSION` and `.claude-plugin/plugin.json`, add one `CHANGELOG.md` line.
- [ ] Run `python3 -m unittest discover -s scripts/tests` and `python3 -m unittest discover -s tests`. Expected: all pass.
- [ ] Run the skill once on a real own PR with `--from draft` and a short cap (2 hours), and confirm the start line, one event and the stop at merge or time. Report what was not exercised.
- [ ] Commit (ask the user first): `feat: sync pr-watch babysit from agent-plugins#595`.
