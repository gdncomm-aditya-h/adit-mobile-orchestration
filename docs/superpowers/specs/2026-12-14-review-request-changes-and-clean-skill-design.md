# Request changes on blocking reviews and a disk clean skill

Status: approved in conversation, 2026-12-14. Not implemented.

Three improvements were discussed for agent-plugins#595. Two become changes and one is a recorded decision to leave things as they are.

## Problem

1. `ios-orchestration-review-open-prs` never blocks a merge. Rule line 85 says blocking findings post as `COMMENT` and never as `REQUEST_CHANGES`. A real critical or security finding can be merged over by anyone, and the review state gives no signal.
2. Sessions that run the flow have most of their context in messages. This is expected: a skill's full text enters messages when it is invoked, and so does every tool result. `review-open-prs/SKILL.md` is about 40 KB and the 17 skills together are about 159 KB.
3. The flow writes a lot of data to disk and never prunes it. On one engineer's machine `~/.claude/ios-ticket-flow/evidence` held 11 GB across 16 tickets. Three build logs were 6.8 GB of that. Four tickets older than 14 days held about 9.5 GB. Per-slot DerivedData and package clones add more on machines that run app slots. Nothing in the flow offers a safe way to reclaim it.

## Goals

- A blocking review can stop a merge on the worst findings, and it never leaves a block that nobody can lift.
- An engineer can see what the flow occupies on disk and reclaim it in one command, with a dry run first and a confirmation before any deletion.
- Reclaiming space never touches work in progress.

## Non-goals

- No change to context size or skill structure (see Decision on context).
- `risky` and `major` findings never request changes.
- No automatic or scheduled deletion. A person starts every clean.
- No cleaning of RAM, simulators or processes. The request was disk only.
- No deletion of `.jira-archive` patches. They are the recovery copy that `discard` saves.
- No change to how slots are claimed, sized or named.

## Anti-goals

- A false positive that blocks a teammate's PR under the engineer's name with no way back.
- A stuck `CHANGES_REQUESTED` review after the author fixed the code.
- Losing evidence of an open PR, or a slot's uncommitted work, to a clean.

## Constraints

- `skills/ios-orchestration-*`, `scripts/` and `hooks/hooks.json` are mirrored from agent-plugins#595. Both changes are made in that PR and brought here with `tools/sync_from_pr.sh`, then checked with `tools/sync_from_pr.sh --check`.
- Adding a skill means updating `tools/build_diagram.py` and running `python3 tools/build_diagram.py` and `python3 tools/build_flow_diagram.py`.
- `python3 -m unittest discover -s scripts/tests` and `python3 -m unittest discover -s tests` must pass.
- Scripts cannot prompt. Questions to the engineer live in the skill.
- No credentials and no personal Jira IDs in the repo.
- Docs are plain sentences, with no em dashes, no bold labels on list items and sentence-case headings.
- The review skill runs under the engineer's own `gh` login, so any review it posts is the engineer's review.

## Approaches considered

For request changes:

1. Always request changes on blocking findings. Simple, but a wrong finding blocks a merge under the engineer's name, and the skill has no record yet of how accurate its findings are.
2. An opt-in `--request-changes` flag, limited to the worst severities, with a built-in way to lift the block. Chosen.
3. Keep `COMMENT` only. Safe, but gives no merge signal at all.

For context size:

1. Split the large skills into a short core plus on-demand `references/` files.
2. Trim tool output with `--jq` and diff caps.
3. Compress skill prose with `caveman-compress`.
4. Apply ultracave to every skill.
5. Change nothing. Chosen. The cost is tokens only, devs cannot see it, and options 1 to 3 each risk changing behavior. Option 4 shortens only the model's own chat text, which is the smallest part.

For the clean skill:

1. A new skill `ios-orchestration-clean` backed by a new `clean.py`. Chosen.
2. A clean mode inside `ios-orchestration-ticket-status`. Rejected: that skill is deliberately read-only.
3. Automatic pruning at `release` and in wrap-up. Rejected: it deletes without being asked, and the existing skills forbid that.

## Design

### Request changes in review-open-prs

New flag `--request-changes`, off by default and never implied, the same way `--approve` is. A run without the flag never requests changes, so a scheduled or headless run does so only if whoever set it up passed the flag.

When the flag is given, the review event for a PR is `REQUEST_CHANGES` if the PR has at least one `critical` or `security` finding at the analysed head SHA, new or already posted. A finding counts when it is New, Same or Partial after dedup, or still stored as blocking in a follow-up. The PR must be open, not a draft and not authored by the engineer. `major` and `risky` findings stay inline comments in a `COMMENT` review as today. Rule line 85 and the usage text are reworded to say this, and `Never REQUEST_CHANGES` is replaced by the rule above.

GitHub requires a body for `REQUEST_CHANGES`. The rule that keeps the review body empty and the rule against overview comments get one exception: a fixed one-line body, `Blocking findings are inline.`.

Lifting the block never depends on the flag. On every run, for every open PR where the engineer's latest review is `CHANGES_REQUESTED`, the skill checks whether any critical or security finding or open own blocking thread remains. This check runs in the resolve sweep (step 3b) so it also covers PRs skipped by state, label or limit, and the mode selection treats an active block as work due, the same way it treats a due approval. When nothing blocking remains:

- With `--approve` and the Approval rules satisfied, post `APPROVE`, which supersedes the block.
- Otherwise dismiss the review with `gh api -X PUT repos/$REPO/pulls/N/reviews/<id>/dismissals -f message='Blocking findings fixed.'`.
- If the dismissal is refused (permissions), list the PR under "Needs your call" with the review link.

Rules for the lift check, settled as the designer's calls:

- Severity comes from the stored findings, which already hold `sev` per finding, and from the `**<severity>**:` prefix of the body on open own threads. Only `critical` and `security` keep a block alive. A thread with a `major` or `risky` prefix never does.
- Only a review whose id is recorded in the state file is ever dismissed or superseded. A review the engineer wrote by hand, or one posted by another login, is never touched.
- Lifting is automatic on a default run, with no confirmation. This was decided with the engineer: leaving a fixed PR blocked until someone answers costs more than a wrong early lift, and the skill touches only reviews it recorded itself.
- A block on a PR that is now a draft or no longer open is left as it is. The resolve sweep already skips those PRs.

Table 1 gets the status `changes requested` for a PR where a block was posted or is still active, and `block lifted` when one was dismissed or superseded. Table 2 is unchanged. The state file records `result: changes-requested` and the review id so a later run can find the block without a lookup.

### Decision on context

No change. The review found that the context share is expected. Revisit when sessions hit context limits mid-run, and start with `review-open-prs`, the largest skill.

### Clean skill

New skill `ios-orchestration-clean` with a new script `scripts/clean.py`, plus one new `ticket_slots.py` command.

`clean.py` has a dry run by default and `--apply` to delete. It reports one row per category with the item count, the size and the action. Categories:

1. Oversize build logs in `~/.claude/ios-ticket-flow/evidence`. Any `*.log` above 50 MB is truncated to its last 5000 lines in place. This is selected by default.
2. Old evidence. A ticket folder in `evidence` whose newest file is older than 14 days is deleted, unless the ticket has an open PR. Open PRs are found with `gh pr list --search "<KEY> in:title" --state open` for the repo in the flow config. When `gh` is unavailable or fails, the folder is kept and the report says why. This is selected by default.
3. Slot caches. DerivedData and package clones of free slots, cleared through `ticket_slots.py clean-cache <slot>`. This is never selected by default.

Rules for the evidence categories, settled as the designer's calls:

- An evidence folder does not record its repo. The open PR check queries every repo that has a state file in `<flow home>/state` plus the default repo, and matches the key in the PR title or the head branch name. Draft PRs count as open. If any query fails, every folder is kept.
- Evidence is also kept when the ticket has a claimed slot, an armed gate or a worktree. A merged or closed PR does not protect evidence.
- Category 2 runs before category 1, and logs inside folders that category 2 deletes are not counted twice in the bytes freed.
- Category 1 skips any log modified in the last 60 minutes and any log of a ticket with a claimed slot, so a running build is never cut.

Flags `--older-than DAYS` and `--log-max-mb MB` change the two defaults for one run. There is no config entry for them.

Safety rules, all enforced in the script and not only in the skill text:

- A slot is free only when it has no claim, no lock, no armed gate and a clean git state, using the same classification as `slot_health.py`.
- `clean-cache` lives in `ticket_slots.py`, which already owns claim logic and the rule that ignored paths are the only thing it removes. It deletes only DerivedData and package directories, never the worktree, branches or stashes. It refuses a slot that is not free and exits non-zero with the reason.
- Package repos have no slots, so only categories 1 and 2 apply.
- The script prints the total bytes freed.

The skill runs the dry run, shows the table, and asks the engineer with `AskUserQuestion` which categories to apply. Categories 1 and 2 start selected and category 3 does not. For category 3 it names each free slot with its size and warns that the next build in that slot is a full build, and the engineer picks slots one by one. Then it runs `clean.py --apply` with the chosen categories and slots.

`ios-orchestration-wrap-up` prints one line pointing to `/ios-orchestration-clean` when `evidence` is above 5 GB. It deletes nothing.

## Left to the builder

- Whether `slot_health.py` needs a small refactor to expose its free-slot classification and the DerivedData and package paths for import. A refactor of that mirrored file is allowed inside the PR.
- Where `ios-orchestration-clean` must be registered beyond `tools/build_diagram.py`, such as the plugin manifest, the skill lists in setup and flow-doctor, and the README tables.
- The exact `gh` call and fallback for the open PR check.
- Whether `clean.py` shares helpers with `slot_health.py` or imports from it.
- How truncation marks the cut in the log, for example a first line saying how many bytes were removed.
- Test layout for `clean.py` and for the new `ticket_slots.py` command.
- README, CHANGELOG and plugin version updates in agent-plugins#595.

## Verification

- Unit tests for `clean.py` categories against a temporary flow home, including: a ticket with an open PR is kept, a failed `gh` call keeps everything, a log at exactly the limit is untouched.
- A unit test that `clean-cache` refuses a claimed slot, a dirty slot and a slot with an armed gate.
- A review-open-prs dry run against a test repo covering: block posted, block lifted by approval, block lifted by dismissal, dismissal refused, and a PR skipped by state that still gets its block lifted.
- The existing test suites pass after sync.
