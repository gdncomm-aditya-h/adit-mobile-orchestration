# Request changes and clean skill implementation plan

> For agentic workers: REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

Goal: land two improvements and the answers to every open review comment on agent-plugins#595, then mirror the result here.

Architecture: all code changes are made in the dedicated worktree of the PR branch and pushed to the PR. The skills and scripts here are a mirror, so this repo only receives them through `tools/sync_from_pr.sh`. The review change is skill text. The clean skill is a new script plus a small command in `ticket_slots.py`.

Tech stack: Python 3 with `unittest`, `gh`, markdown skills.

Spec: `docs/superpowers/specs/2026-12-14-review-request-changes-and-clean-skill-design.md`

Paths used below: `WT` is `/Users/aditya.h/Documents/work/repos/worktrees/agent-plugins/pr-reply` and `P` is `$WT/plugins/mobileapps/ios`. Do not use the main `agent-plugins` checkout, it is behind the PR head.

## Global constraints

- Never edit `skills/ios-orchestration-*`, `scripts/` or `hooks/hooks.json` in this repo. Edit them in `$P`, push, then sync.
- Docs and skill text: plain sentences, no em dashes, no bold labels on list items, sentence-case headings.
- No credentials and no personal Jira IDs in any committed file or test fixture.
- Only `critical` and `security` findings request changes. `major` and `risky` stay `COMMENT`.
- `--request-changes` is off by default and never implied. Lifting a block never depends on it, is automatic on a default run, and touches only reviews whose id is in the state file.
- Clean defaults: truncate logs above 50 MB to their last 5000 lines, delete evidence older than 14 days, skip logs modified in the last 60 minutes. Slot caches are never selected by default and only free slots qualify.
- Never force push. Never merge, never mark the PR ready. Commits end with `Co-Authored-By: Claude <noreply@anthropic.com>`.

## Review focus

- An evidence folder with a suffix, such as `IOS-1-ct`, must map to ticket `IOS-1`, so an open PR for `IOS-1` protects it.
- A failed or missing `gh` call must keep all evidence and say why.
- A log exactly at the size limit, or shorter than 5000 lines, is left untouched.
- A PR skipped by state because its head SHA and comments did not change must still get its block lifted.
- A `CHANGES_REQUESTED` review that is not in the state file, or sits on a draft PR, is never touched.

## Task 1: answer every open comment on the PR

Files: only what the reply skill changes in `$WT`.

- [ ] Step 1: confirm `git -C $WT status --porcelain` is empty and `git -C $WT rev-parse HEAD` equals the remote PR head.
- [ ] Step 2: run `/ios-orchestration-reply-pr-comments https://github.com/gdncomm/agent-plugins/pull/595`. It makes one commit and pushes it. Four threads are open now, so expect nits resolved, fixes pushed and any pushbacks left open.
- [ ] Step 3: read its report. A pushback left open stays open and is listed for the engineer. Then check CI on the new head with the ccd_pr `get_status` tool (bind the PR with `bind_pr` if it is not bound). Fix any red check before Task 2, using the same worktree.
- [ ] Step 4: verify `git -C $WT status --porcelain` is empty again.

## Task 2: clean script

Files:
- Create: `$P/scripts/clean.py`
- Create: `$P/scripts/tests/test_clean.py`

Interfaces, all in `clean.py`:
- `ticket_key(folder: str) -> str | None`: leading `[A-Z]+-\d+` of an evidence folder name.
- `plan_evidence(evidence: Path, older_days: int, now: float, protected: set[str]) -> list[Path]`: ticket folders whose newest file is older than `older_days` and whose key is not protected.
- `plan_logs(evidence: Path, max_mb: int, now: float, protected: set[str], skip: set[Path]) -> list[Path]`: `*.log` above `max_mb`, not modified in the last 60 minutes, key not protected, not inside a path in `skip`.
- `truncate_log(path: Path, keep_lines: int = 5000) -> int`: keeps the last `keep_lines` lines under a first line that says how many bytes were removed, returns bytes freed, leaves a shorter or exact-size file untouched and returns 0.
- `open_pr_keys(repos: list[str]) -> set[str] | None`: keys found in the titles and head branch names of open and draft PRs, `None` if any `gh` call fails.
- `protected_keys(repos: list[str]) -> set[str]`: keys with a claimed slot, an armed gate or a worktree.
- `main(argv: list[str]) -> int`: flags `--repo`, `--apply`, `--categories logs,evidence,slots` (default `logs,evidence`), `--slots a,b`, `--older-than DAYS`, `--log-max-mb MB`. Prints one table row per category (items, size, action) and the total bytes freed. Without `--apply` it deletes nothing. Evidence runs before logs and logs inside deleted folders are not counted twice. When `open_pr_keys` returns `None`, evidence is kept and the output says why.
- Consumes: `flowconfig.home()`, `flowconfig.load()`, the repos that have a file in `<flow home>/state`, and the default repo.

- [ ] Step 1: write `test_clean.py` with these tests, using a temporary `IOS_TICKET_FLOW_HOME` as `test_slots.py` does: `test_suffix_folder_maps_to_ticket_key`, `test_open_pr_protects_evidence`, `test_failed_gh_keeps_everything` (assert nothing is deleted and the message names the failure), `test_log_at_limit_untouched`, `test_log_shorter_than_keep_lines_untouched`, `test_recent_log_skipped`, `test_dry_run_deletes_nothing`, `test_deleted_folder_not_double_counted`.
- [ ] Step 2: run `python3 -m unittest scripts.tests.test_clean` from `$P`. Expected: errors because `clean` does not exist.
- [ ] Step 3: implement `clean.py` to the interfaces above. Stub `gh` in tests by making `open_pr_keys` take an injectable runner, a plain function argument defaulting to `subprocess.run`.
- [ ] Step 4: run the same command. Expected: all pass.
- [ ] Step 5: run `python3 scripts/clean.py` against the real flow home without `--apply` and read the table. Expected: the large build logs and old evidence appear, nothing is deleted.

## Task 3: clean-cache command

Files:
- Modify: `$P/scripts/ticket_slots.py` (subparser in `main`, new `clean_cache`)
- Test: `$P/scripts/tests/test_slots.py`

Interfaces:
- Produces: `ticket_slots.clean_cache(args) -> None`, run as `ticket_slots.py [--repo owner/repo] clean-cache <slot-letter>`. It removes the slot's `DerivedData` and `SwiftPackages` directories and prints freed bytes. It raises `Fail` (exit 4) when the slot is claimed, locked, has an armed gate or has a dirty git state, naming the reason, and for a package repo.

- [ ] Step 1: add tests `test_clean_cache_refuses_claimed_slot`, `test_clean_cache_refuses_dirty_slot`, `test_clean_cache_refuses_armed_gate`, `test_clean_cache_removes_only_caches` (the worktree and branch survive). Build the fixtures the way the existing slot tests do.
- [ ] Step 2: run `python3 -m unittest scripts.tests.test_slots -k clean_cache`. Expected: fail, unknown command.
- [ ] Step 3: implement `clean_cache` using the existing claim and git-state helpers (`info`, `changes`) and the gate check `ticket_gate.py` already exposes. Add the gate helper only if none exists. In `clean.py`, the `slots` category calls this command for each chosen slot.
- [ ] Step 4: run the slot tests. Expected: all pass.

## Task 4: clean skill, wrap-up nudge and docs

Files:
- Create: `$P/skills/ios-orchestration-clean/SKILL.md`
- Modify: `$P/skills/ios-orchestration-wrap-up/SKILL.md` (step 3.3)
- Modify: `$P/README.md` (skills table, next to `ios-orchestration-ticket-status`)
- Modify: `$P/skills/ios-orchestration-ticket-status/SKILL.md` (one line pointing to the clean skill)

- [ ] Step 1: write the skill with the front matter `name: ios-orchestration-clean` and a description that ends with `/ios-orchestration-clean`. The body: run the preflight like the sibling skills, run `clean.py` without `--apply`, show the table, ask with `AskUserQuestion` which categories to apply (logs and evidence preselected, slots not), name each free slot with its size and the rebuild warning, then run `clean.py --apply` with the chosen categories and slots and report the bytes freed. Never delete by hand.
- [ ] Step 2: in wrap-up step 3.3, after "Leave `evidence/<KEY>/` where it is", add one sentence: when `evidence/` is above 5 GB, print a line pointing to `/ios-orchestration-clean`. It deletes nothing.
- [ ] Step 3: add the README row and the ticket-status pointer.
- [ ] Step 4: run `python3 -m unittest discover -s scripts/tests` from `$P`. Expected: pass.

## Task 5: request changes in the review skill

Files:
- Modify: `$P/skills/ios-orchestration-review-open-prs/SKILL.md`
- Test: `$P/scripts/tests/test_skill_text.py` (new)

Edits, all in the skill text:
- Usage and `argument-hint`: add `[--request-changes]` and its help line next to `--approve`.
- Rules, the line starting `Only blocking findings present`: replace `Never REQUEST_CHANGES` with the spec rule, and add the one-line body `Blocking findings are inline.` as the single exception to the empty-body and no-overview rules.
- Step 3b (resolve sweep): add the lift check from the spec, including the three bullets on severity source, state-recorded review ids and drafts. Lifting is automatic, with `APPROVE` when `--approve` and the Approval rules allow it, else the dismissals call `gh api -X PUT repos/$REPO/pulls/N/reviews/<id>/dismissals -f message='Blocking findings fixed.'`. A refused dismissal goes under "Needs your call".
- Modes: an active recorded block counts as work due, like a due approval, so a state-skipped PR still gets its lift.
- State schema: add `result: changes-requested` and `block: <review id>`.
- Step 4.6 event rule: `REQUEST_CHANGES` when the flag is set and a New, Same, Partial or stored `critical` or `security` finding exists.
- Table 1 statuses: `changes requested` and `block lifted`.

- [ ] Step 1: write `test_skill_text.py` with `test_flag_documented` (the skill contains `--request-changes`), `test_never_request_changes_rule_removed` (it no longer contains `Never \`REQUEST_CHANGES\``), and `test_dismissal_and_state_fields_present` (it contains `dismissals`, `changes-requested` and `block lifted`).
- [ ] Step 2: run `python3 -m unittest scripts.tests.test_skill_text`. Expected: fail.
- [ ] Step 3: make the edits above.
- [ ] Step 4: run the full script test suite. Expected: pass.
- [ ] Step 5: rehearse with `--dry-run` on a real open PR: confirm the plan prints a `REQUEST_CHANGES` event only with the flag and only for `critical` or `security`, and prints a lift for a PR that has a recorded block. If no test PR is available, say so in the report.

## Task 6: commit, push and check the PR

- [ ] Step 1: in `$WT`, `git add` the files from Tasks 2 to 5 and commit with the message `feat: request changes on blocking reviews and add ios-orchestration-clean`, ending with the Co-Authored-By line. This is a second commit after the reply skill's commit, because the reply skill makes its own single commit and never force pushes.
- [ ] Step 2: `git push`. Expected: accepted, no force.
- [ ] Step 3: read CI with the ccd_pr `get_status` tool and fix red checks in the same worktree with a follow-up commit. Check that the PR has no new unresolved threads.

## Task 7: mirror into this repo

Files: `skills/`, `scripts/`, `tools/build_diagram.py` in `/Users/aditya.h/Documents/work/repos/adit-mobile-orchestration`.

- [ ] Step 1: run `SRC_DIR=$WT tools/sync_from_pr.sh`, then `tools/sync_from_pr.sh --check` with the same `SRC_DIR`. Expected: no difference.
- [ ] Step 2: add `ios-orchestration-clean` to `tools/build_diagram.py`, then run `python3 tools/build_diagram.py` and `python3 tools/build_flow_diagram.py`.
- [ ] Step 3: run `python3 -m unittest discover -s scripts/tests` and `python3 -m unittest discover -s tests`. Expected: pass.
- [ ] Step 4: leave the mirror changes uncommitted and report them. The branch has unrelated untracked files, so the engineer decides the commit.
