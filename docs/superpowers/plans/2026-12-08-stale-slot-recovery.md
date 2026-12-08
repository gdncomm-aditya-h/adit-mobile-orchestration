# Stale slot recovery implementation plan

> For agentic workers: REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

Goal: a merged ticket never leaves a dirty slot, and a blocked `acquire` is recoverable in one developer-confirmed question, with the change shipped to agent-plugins#595, the local skills and this mirror.

Architecture: all behavior changes happen in `plugins/mobileapps/ios/` of agent-plugins on the #595 branch. `ticket_slots.py` gets a read-only `state` command and `release --dirty-action`. The skills ask the developer and pass the choice to the script. The local snapshot and this repo are then refreshed from that branch.

Tech stack: Python 3 stdlib, `unittest`, git, markdown skills, the repo's SVG diagram builders.

Spec: [2026-12-08-stale-slot-recovery-design.md](../specs/2026-12-08-stale-slot-recovery-design.md)

## Global constraints

- `skills/ios-orchestration-*`, `scripts/` and `hooks/hooks.json` in this repo are never edited by hand. They change only through `tools/sync_from_pr.sh`.
- Nothing is discarded without a saved patch. Outside wrap-up, nothing is discarded or published without the developer's choice.
- `git clean` runs without `-x`, so DerivedData, `SwiftPackages` and `.jira-context` survive.
- `acquire` never discards. Exit codes stay: 3 every slot busy, 4 setup failed.
- Docs: plain sentences, no em dashes, no bold labels on list items, sentence-case headings.
- Conventional Commits in this repo. In agent-plugins use the existing prefix, for example `mobileapps-ios: ...`.
- Never use `--no-verify` and never force-push.

## Review focus

- A dirty slot on a detached HEAD: `commit` and `push` must refuse and leave the slot untouched.
- Untracked-only changes: stash and the patch must capture them.
- An unwritable patch folder or an empty patch on a dirty slot: abort and leave the slot dirty.
- Ignored paths (`DerivedData`, `.jira-context`) survive `discard`.
- A free slot (no claim file) that is dirty: `state` lists it with no ticket from the claim, and `release <letter>` works on it.

## File structure

All paths below are under `plugins/mobileapps/ios/` in agent-plugins unless they start with `~` or say this repo.

- `scripts/ticket_slots.py`: add `slot_states`, `dirty_action`, the `state` subcommand and `release --dirty-action`. Update the module docstring.
- `scripts/tests/test_slots.py`: new tests, using the existing `app_repo`, `run_slots` and `git` helpers.
- `skills/ios-orchestration-ticket-to-pr/SKILL.md`: recovery section after the acquire step.
- `skills/ios-orchestration-wrap-up/SKILL.md`: discard after the merged check, reworded rules.
- `skills/ios-orchestration-ticket-status/SKILL.md`: reworded release rule.

## Task 1: read-only `state` command

Files:
- Modify: `scripts/ticket_slots.py`
- Test: `scripts/tests/test_slots.py`

Interfaces:
- Produces: `slot_states(main: Path, pool: Path, st: Path, letters: str) -> list[dict]`. Each dict has `slot` (str), `claimed_by` (str or None, the claim key), `branch` (str or None when detached), `ticket` (str or None), `merged` (bool), `last_commit` (str, `<short sha> <subject>`), `modified` (list of paths), `untracked` (list of paths), `dirty` (bool). `.jira-context/` paths are ignored.
- Produces: CLI `ticket_slots.py [--repo R] state` prints that list as JSON and exits 0. Slots whose worktree does not exist are omitted.
- Merged rule (my call, documented in the docstring): the branch's upstream is gone (`git for-each-ref --format=%(upstream:track)` is `[gone]`), or its tip is a strict ancestor of `origin/HEAD` and differs from it. Squash merges rely on the gone upstream.
- Ticket: the claim key, else the last path segment of the branch when it matches `[A-Z]+-\d+`. Reuse `slot_health.ticket_from_branch`; if importing it would be circular, move it into `ticket_slots.py` and have `slot_health.py` import it.

- [ ] Step 1: write failing tests in `test_slots.py`
  - `test_state_lists_dirty_slot`: acquire IOS-1 in an app repo, append a line to `App.xcodeproj/project.pbxproj` and create untracked `new.txt`, run `state`. Assert one entry with `slot == "a"`, `claimed_by == "IOS-1"`, `ticket == "IOS-1"`, `branch == "jane/improvement/IOS-1"`, `modified == ["App.xcodeproj/project.pbxproj"]`, `untracked == ["new.txt"]`, `dirty is True`, `merged is False`.
  - `test_state_free_dirty_slot_and_detached`: acquire, dirty the slot, delete `.slots/a.json` and `.slots/a.lock`, detach HEAD. Assert `claimed_by is None`, `branch is None`, `dirty is True`.
  - `test_state_merged_when_upstream_gone`: push the ticket branch to the origin fixture, set its upstream, delete the remote branch, `git fetch --prune`. Assert `merged is True`. A fresh branch cut from base with no commits asserts `merged is False`.
  - `test_state_ignores_jira_context`: a file under `.jira-context/` does not make the slot dirty.
- [ ] Step 2: run `python3 -m unittest scripts.tests.test_slots -k state` from `plugins/mobileapps/ios/`. Expected: FAIL (no `state` command).
- [ ] Step 3: implement `slot_states` and the `state` subcommand in `ticket_slots.py`. Build modified and untracked from `git status --porcelain` (`??` is untracked, everything else modified).
- [ ] Step 4: rerun the same command. Expected: PASS.

## Task 2: `release --dirty-action`

Files:
- Modify: `scripts/ticket_slots.py`
- Test: `scripts/tests/test_slots.py`

Interfaces:
- Consumes: `slot_states` from Task 1.
- Produces: `dirty_action(wt: Path, pool: Path, slot: str, key: str | None, action: str) -> str`, returning a one-line message. It raises `Fail` on any problem and leaves the slot as it was after the failure, except that a successful local commit stays when a push fails.
- Produces: `release` gains `--dirty-action {keep,stash,commit,push,discard}`, default `keep` (today's behavior: free the lock, leave a dirty slot as it is). For any other value on a dirty slot, run `dirty_action`, then `git switch --detach`, then free the lock. Clean slots ignore the flag.
- Action definitions:
  - `stash`: `git stash push -u -m "slot-<letter> <key or -> <branch or detached>"`.
  - `commit`: needs a branch, else `Fail`. `git add -A`, then `git commit -m "wip: <key> leftover from slot-<letter>"`.
  - `push`: `commit`, then `git push -u origin <branch>`. A failed push raises `Fail` with git's reason on stderr and does not detach.
  - `discard`: `git add -A`, then write `git diff --cached --binary HEAD` to `<pool>/.jira-archive/slot-<letter>-<date>.patch` (add `-<HHMMSS>` if the file exists). If the write fails or the file is empty while the status was dirty, raise `Fail` before touching anything. Then `git reset --hard` and `git clean -fd`. Print the patch path.
- `acquire` failure text (exit 4) gains one line: `run: ticket_slots.py state`.

- [ ] Step 1: write failing tests in `test_slots.py`
  - `test_release_stash_leaves_slot_clean_and_detached`: dirty slot with a tracked edit and an untracked file, `release IOS-1 --dirty-action stash`. Assert `git status --porcelain` is empty, HEAD is detached, `git stash list` has one entry containing `IOS-1`, and `git stash show --include-untracked --name-only` lists the untracked file.
  - `test_release_commit_keeps_work_on_branch`: after `--dirty-action commit` the branch has a new commit with message starting `wip: IOS-1`, the slot is detached and clean.
  - `test_release_commit_refuses_detached_head`: detach, dirty, `--dirty-action commit` exits 4 and the file is still modified.
  - `test_release_push_failure_does_not_detach`: with the origin remote made unwritable, `--dirty-action push` exits 4 and HEAD is still on the branch.
  - `test_release_discard_saves_patch_then_cleans`: edit a tracked file and add an untracked-only file. After `--dirty-action discard`, the patch exists under `.jira-archive`, `git apply --check` on a clean checkout accepts it, it contains both paths, and the slot is clean and detached.
  - `test_release_discard_keeps_ignored_paths`: create `DerivedData/keep.txt` (ignored) and `.jira-context/x.md`. After discard both still exist.
  - `test_release_discard_aborts_when_patch_unwritable`: make `.jira-archive` a file instead of a folder. Exit 4 and the dirty edit is still there.
  - `test_release_free_dirty_slot_by_letter`: delete the claim files, then `release a --dirty-action discard` works.
  - `test_release_default_keep_unchanged`: no flag on a dirty slot behaves as before (lock freed, edits untouched).
- [ ] Step 2: run `python3 -m unittest scripts.tests.test_slots -k release`. Expected: FAIL on the new tests.
- [ ] Step 3: implement `dirty_action` and the flag in `release`. Reuse `run()`, `Fail`, `holder` and `free`. The existing `.jira-context` archiving in `release` stays before the dirty handling.
- [ ] Step 4: update the module docstring: add `state` and `--dirty-action` to the usage block, and replace "Never runs git clean/reset/stash" with "Runs git stash, commit, push, reset and clean only through `release --dirty-action`, and `discard` saves a patch first."
- [ ] Step 5: run the whole file `python3 -m unittest scripts.tests.test_slots`. Expected: PASS, including the old tests.

## Task 3: skills

Files:
- Modify: `skills/ios-orchestration-ticket-to-pr/SKILL.md`, `skills/ios-orchestration-wrap-up/SKILL.md`, `skills/ios-orchestration-ticket-status/SKILL.md`

Interfaces:
- Consumes: `ticket_slots.py state` output and `release --dirty-action`.

- [ ] Step 1: ticket-to-pr, after the acquire step (the line that runs `ticket_slots.py ... acquire`): add the recovery text. On exit 4, run `state`, pick the oldest dirty slot (fewest changed files breaks a tie), and ask the engineer one question in the app's question tool. Show slot letter, branch, ticket, last commit, merged or not, and the modified and untracked files. Options: Stash, Commit, Commit and push, Clear, Other. Hide Commit and Commit and push when the slot is detached; hide Commit and push when merged. Run `release <letter> --dirty-action <stash|commit|push|discard>`, then retry `acquire` once. On Other or a refusal, stop and leave the slot alone. On exit 3, show the status table and offer `release <letter>` for the oldest slot, only after the engineer confirms. In an unattended run, never choose an action: stop with the exit code.
- [ ] Step 2: wrap-up step 3.2: run `release --dirty-action discard <KEY>` only after the merged check of step 1 passed, and say the patch path in the report. Reword the rule on line 11 and the sentence "A slot with uncommitted changes is never discarded" to: discard happens only here, after the merged check, and always saves a patch first.
- [ ] Step 3: ticket-status: reword its release rule. A dirty slot is shown with `state`, and the skill asks the engineer which action to run. It never picks an action on its own.
- [ ] Step 4: verify wording. Run `grep -rn "never discarded" skills/` from the plugin folder. Expected: no match. Run `grep -rn "dirty-action" skills/`. Expected: matches in the three files.

## Task 4: commit and push to agent-plugins#595

Files: none new. Repo: `~/Documents/work/repos/agent-plugins`, branch `adit/orchestration/mobile-ios-orchestration`.

- [ ] Step 1: confirm the checkout is on that branch with `git branch --show-current`, then `git pull --ff-only origin adit/orchestration/mobile-ios-orchestration`. If it does not fast-forward, stop and tell the engineer.
- [ ] Step 2: check agent-plugins conventions for a version or changelog entry for `plugins/mobileapps/ios` (`plugin.json`, `CHANGELOG.md`). Apply them if the repo requires it for user-visible changes.
- [ ] Step 3: run `python3 -m unittest discover -s scripts/tests` from `plugins/mobileapps/ios/`. Expected: all pass.
- [ ] Step 4: stage only the files of Tasks 1 to 3 by path, then commit with a message starting `mobileapps-ios: ` such as `mobileapps-ios: free stale slots with a saved patch and a developer-confirmed recovery`. Add the attribution line the session requires.
- [ ] Step 5: `git push origin adit/orchestration/mobile-ios-orchestration`. The gate hook may refuse a push while armed; if so, report it and stop. Never force-push. Note the SHA for later steps.

## Task 5: update the local skills

Files: `~/.claude/ios-orchestration-dev/{skills,scripts,hooks}` and `SNAPSHOT.txt`. The links in `~/.claude/skills/ios-orchestration-*` already point there.

- [ ] Step 1: copy from the pushed checkout: `rsync -a --delete --exclude __pycache__ <agent-plugins>/plugins/mobileapps/ios/scripts/ ~/.claude/ios-orchestration-dev/scripts/`, the same for `hooks/`, and for each `skills/ios-orchestration-*` folder into `~/.claude/ios-orchestration-dev/skills/`.
- [ ] Step 2: replace the first line of `SNAPSHOT.txt` with the new SHA from Task 4 and keep the rest of the file.
- [ ] Step 3: verify with `diff -r -x __pycache__ <agent-plugins>/plugins/mobileapps/ios/scripts ~/.claude/ios-orchestration-dev/scripts`. Expected: no output. Run `python3 ~/.claude/ios-orchestration-dev/scripts/ticket_slots.py --help` and confirm `state` is listed.
- [ ] Step 4: tell the engineer to restart Claude Code sessions so the skills reload.

## Task 6: mirror into this repo's main, update diagram and docs

Files, in `adit-mobile-orchestration`:
- Sync-only (never hand-edited): `scripts/`, `skills/ios-orchestration-*`, `hooks/hooks.json`.
- Modify: `README.md` (slot section and mermaid, the "never runs git clean" bullet, the release description), `docs/ticket-flow.md` (slots paragraph, release and wrap-up paragraphs, the blockers list), `docs/troubleshooting.md` (rows for exit 3 and 4), `docs/DESIGN.md` (slot lifecycle line), `tools/build_flow_diagram.py` (release and wrap-up node text), `CHANGELOG.md`, `VERSION`, `.claude-plugin/plugin.json`.
- Add: `docs/slot-cleanup-flow.html`, the two docs from the design step.

- [ ] Step 1: `git checkout main && git pull --ff-only`. Leave the existing untracked `assets/jenkins-hybrid-flow.svg` and `docs/review-integration-plan.md` alone: never `git add -A` here.
- [ ] Step 2: `SRC_DIR=~/Documents/work/repos/agent-plugins tools/sync_from_pr.sh`, then `SRC_DIR=~/Documents/work/repos/agent-plugins tools/sync_from_pr.sh --check`. Expected: `identical`.
- [ ] Step 3: update the docs listed above in plain prose. In the README mermaid, change the dirty-slot branch to: dirty slot, skip, and if every slot is blocked, ask the engineer (stash, commit, commit and push, clear, other), free the slot and retry. Add a node for wrap-up discarding after the merged check. Replace the bullet that says the helper never runs `git reset` or `git stash` with the new rule (only through `release --dirty-action`, `discard` saves a patch first, DerivedData survives). In `docs/ticket-flow.md` link `slot-cleanup-flow.html`. In `docs/troubleshooting.md` replace "Never discard changes without checking them" with the recovery steps and the patch location `<pool>/.jira-archive`.
- [ ] Step 4: update the wrap-up and release text in `tools/build_flow_diagram.py`, then run `python3 tools/build_diagram.py` and `python3 tools/build_flow_diagram.py`. Re-render the flow PNG from the SVG with the headless browser as CONTRIBUTING describes. No skill was added or removed, so the dependency rows stay.
- [ ] Step 5: add a CHANGELOG line under Unreleased, for example `Synced from agent-plugins#595: a blocked acquire asks what to do with a dirty slot, and wrap-up clears merged slots after saving a patch.` Bump `VERSION` and `.claude-plugin/plugin.json` by a patch version, as CONTRIBUTING asks for user-visible changes.
- [ ] Step 6: run `python3 -m unittest discover -s scripts/tests` and `python3 -m unittest discover -s tests`. Expected: all pass, including the em-dash check on docs.
- [ ] Step 7: stage by explicit path, commit as `feat: sync stale slot recovery from agent-plugins#595` with the attribution line, and push `main`. If main is protected and the push is rejected, create a branch and open a PR instead, then say so.

## Self-review

- Spec coverage: prevent at wrap-up is Task 2 plus Task 3 step 2. Recovery on exit 4 and 3 is Task 3 step 1. The patch-before-discard rule and abort on failure are Task 2. The reworded rules are Task 2 step 4 and Task 3. Tests match the spec's test list. Shipping to #595, the local skills and the mirror are Tasks 4 to 6.
- Naming: the design called the read-only command `slot_state --json`. This plan makes it `ticket_slots.py state`, which prints JSON, to keep one entry script. It is a plan-level call.
- Left to the implementer: exact JSON key order, the push-failure fixture, and whether `ticket_from_branch` moves.
