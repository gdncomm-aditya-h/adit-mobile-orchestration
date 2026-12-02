---
name: ios-orchestration-testforge-verify
description: Verifies a ticket's fix or feature on the running app with TestForge, with no TestForge Mac app open. Starts the TestForge server, prepares a QA copy of the ticket worktree, builds it (after one yes), replays the recorded QA cases that cover the change on the slot's simulator, and reports PASS/FAIL per case with proof paths. Needs no simulator MCP tool, so it also works in the CLI. Returns `unavailable` when TestForge is not installed or the build cannot run, so the caller falls back to the simulator tool. Use from ios-orchestration-verify-ticket section 4a, or when the user says "verify the fix", "validate my change", "run it on the simulator", or runs /ios-orchestration-testforge-verify.
argument-hint: [TICKET-KEY] [--udid <simulator-udid>]
---

# testforge-verify

Input: `$ARGUMENTS`. The ticket key defaults to the one in the current branch name (`[A-Z]+-\d+`); none found and none given: ask for it. `--udid` is the ticket slot's simulator; without it TestForge's own QA simulator is used. Run in the ticket's worktree, changes uncommitted or committed on the ticket branch. TestForge is a separate tool (`gdncomm/blibli-testforge`, installed with its `INSTALLATION.md`). Everything below goes through its CLI, which needs only Node: the Mac app is never required and never opened.

Rules: report real results only. Read-only on the app repo: never edit macros, never record, never commit. A build only after the engineer's yes (section 6). Never stop or restart a TestForge server this skill did not start. Never start, end or reopen a Test Batch that is not yours. Say "mock", never "fake". A result is exactly one of `pass`, `fail`, `unavailable: <reason>` or `no case covers <files>`; never turn `unavailable` into a pass. Progress lines go to stderr, stdout is one JSON answer: read stdout. When run in a sub-agent it cannot ask: return `BLOCKER: <question or failure>, <error line>, <recommended answer>` and stop; the caller asks and sends the answer back.

## 0. Locate TestForge
`TF` = `$TEST_FORGE_DIR`, else `~/Projects/Live/TestForge`, else `~/Projects/Tools/blibli-testforge`. No `server/scripts/test-forge.mjs` there: return `unavailable: TestForge not installed (follow INSTALLATION.md in gdncomm/blibli-testforge)` and stop. `test-forge` below means `node "$TF/server/scripts/test-forge.mjs"`. An older TestForge without the `serve` verb (the usage line lacks it): `unavailable: update TestForge (update-app.command)`.
`APP` = the app folder inside the worktree (`python3 <scripts>/repo_profile.py detect` gives `appDir`; the folder holding the `.xcworkspace`). Run every command from `APP`.

## 1. Server
`test-forge serve --project <APP>`. It starts the server (up to 90 s) or reports one is already answering. Remember `started`. Failure: `unavailable: <its error>`.
When `started` is false, a server of the engineer's is running and may point at a different app clone, so its diff is not trustworthy for this worktree: use only the plan's `Macro id` cases in section 2 and say so in the report.

## 2. Pick the cases (before any simulator work or build)
Cheap and decisive: nothing below this section runs when no case is runnable, so no build is ever asked for nothing.
- Server was started by this skill: `test-forge verify --range <first>^..<last>` (the commits of `<KEY>`: `git log --oneline --grep <KEY>`); nothing committed yet: plain `test-forge verify`. Always pass `--base <branch>` with the ticket's PR base (the base the flow chose, for example `feature/new-user-project` or a release branch); the default `develop` is wrong for any other base. Fields: `cases`, `uncoveredFiles`, `isSharedChange`.
- Always add every case id the plan's 5.3 `Macro id` column names, even when `verify` did not pick it. A `new` row is not runnable: record `needs recording: <case>`.
- More than 10 cases: return `BLOCKER: replay <n> cases? recommended: yes`.
- No runnable case (none picked and no existing `Macro id`): return `no case covers <uncoveredFiles>` plus every `needs recording` row (not a pass, not a blocker) and go straight to section 8. Do not touch the simulator, the proof folder, the Test Batch, prepare or build.

## 3. Simulator
- UDID given (slot simulator, already booted by the flow): `test-forge device` shows the current choice. A different one and a run or batch is in progress (`status` says so): `unavailable: TestForge is busy on another simulator`. Otherwise `test-forge device <udid>`; remember the previous UDID to restore it in section 8.
- No UDID: `test-forge sim`. No QA clone yet: `test-forge sim create`. Not booted: `test-forge sim boot`.
Failure of `sim`: `unavailable: <its error>`.

## 4. Proof folder and Test Batch
`test-forge proof-root`. Null: `mkdir -p ~/.claude/ios-ticket-flow/evidence/<KEY>/testforge` then `test-forge proof-root <that folder>`. Then `test-forge batch`: a batch is active (the engineer's): use it and never end it. None: `test-forge batch start "<KEY>"` and end it in section 8.

## 5. Prepare the code
`test-forge prepare --repo <worktree>`. It snapshots the worktree with its uncommitted changes as the QA copy. Keep `snapshotId`. Failure (for example a running test holds the copy): `unavailable: <its error>`.

## 6. Build, with one yes
`test-forge status`. When `needsAttention` has no build row (the QA build already matches the snapshot), skip to section 7. Otherwise a build is needed: it takes minutes, needs the packages and the network, and runs xcodebuild on the QA simulator. Ask once: return `BLOCKER: build the QA copy of <KEY> (snapshot <snapshotId>, scheme BlibliMobile-iOS-PerfTest), takes several minutes. recommended: yes`. When the answer comes back yes, run `test-forge build --confirm`. A no: `unavailable: build declined`. A failed build: return its first error line as `fail: build` (a real result, not unavailable); the fix loop of `verify-ticket` applies.
Never pass `--confirm` without that yes in this run.

## 7. Replay
One thing on the simulator at a time. `test-forge replay <id> <id>…`, then `test-forge wait`, then `test-forge result latest`. A case that fails to start is `unavailable: <reason>`, not a fail. For each failed case: `test-forge report latest`, keep the shortest decisive line and the screenshot path.

## 8. Return
Restore the previous test device (section 3). End the batch only if this skill started it (`test-forge batch end`). Leave a server this skill started running (the next ticket reuses it). Return at most 25 lines:
- verdict first: `PASS 5/5`, or `FAIL 1/5 - case 24: <reason>`, or `unavailable: <reason>`;
- one line per case: `<id> | pass/fail | <proof path>`;
- `uncoveredFiles` (changed app code no recording covers) and every `needs recording` row;
- the proof folder, so the caller copies screenshots into `~/.claude/ios-ticket-flow/evidence/<KEY>/`.
A `fail` is a real failure: the caller fixes the code and re-runs only the failed cases (sections 5 to 7 again, the build only when the code changed), within the 2-round limit of `verify-ticket`.
