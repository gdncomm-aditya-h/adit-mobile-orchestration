# Stale slot recovery design

Status: approved in conversation, 2026-12-08. Not implemented.

## Problem

A worktree slot that still holds uncommitted changes is never reused. `ticket_slots.py release` only detaches a slot when `git status` is clean, and `acquire` refuses any dirty slot that is not already on the new ticket's branch (`check_clean`). A dirty slot is skipped, so the pool shrinks silently. When every slot is dirty, `acquire` exits with code 4 and the developer cannot continue until they clean a worktree by hand. A slot whose session crashed stays locked until someone runs `release`, and when every slot is locked `acquire` exits with code 3.

A coworker found the first case: leftovers from an earlier implementation keep the implementation agent from picking that slot.

## Goals

- A merged ticket never leaves a dirty slot behind.
- When `acquire` is blocked, the developer can unblock it in one question, without knowing git worktree internals.
- No work is lost without the developer choosing to lose it.
- The warm DerivedData and Swift packages of a slot survive cleanup.

## Non-goals

- No automatic discard inside `acquire`.
- No automatic release of a locked slot. A live session in another terminal may own it.
- No change to how slots are claimed, sized or named.
- No cleanup of package repos, which have no pool.

## Constraints

- `skills/ios-orchestration-*`, `scripts/` and `hooks/hooks.json` are mirrored from agent-plugins#595. The change is made in that PR and brought here with `tools/sync_from_pr.sh`, then checked with `tools/sync_from_pr.sh --check`.
- Scripts cannot prompt. The question to the developer belongs in the skill.
- The change reverses two existing rules: "never discard uncommitted changes" in the wrap-up skill and "never runs git clean/reset/stash" in the `ticket_slots.py` docstring. Both must be reworded, and the new rule is that nothing is discarded without a saved patch and, outside wrap-up, the developer's choice.
- Ignored and excluded paths (DerivedData, SwiftPackages, `.jira-context`) are never cleaned, so `git clean` runs without `-x`.

## Approaches considered

1. Discard in `release` always. Simplest, but a manual release of unfinished work loses it silently.
2. Discard only when wrap-up asks, through `release --discard`. The destructive step sits behind the merged check that wrap-up already does. It does nothing for crashes or abandoned tickets, so it needs a recovery path.
3. Discard in `acquire` when a dirty slot is claimed. It heals every stale slot, but destroys work at the next ticket, long after anyone could notice.

Chosen: approach 2 plus a developer-confirmed recovery when `acquire` is blocked, with the choice of outcome (stash, commit, push, clear, other) instead of a single discard. A flow diagram is in [slot-cleanup-flow.html](../../slot-cleanup-flow.html).

## Design

Three layers.

### 1. Prevent at wrap-up

After the PR is confirmed merged, wrap-up runs `release --dirty-action discard <KEY>`. Because the work is merged, the slot is reset without asking.

### 2. Recover when `acquire` is blocked

On exit code 4 (every free slot dirty), the `ios-orchestration-ticket-to-pr` skill asks the developer once, about one suggested slot (the oldest, or the one with the fewest changes). It does not ask per slot.

The skill first calls a new read-only command, `slot_state --json`, which reports for each slot: letter, branch (or detached), ticket key, last commit, whether the branch is merged, and the changed files split into modified and untracked. The ticket key comes from the slot's claim file, or from the branch name through `ticket_from_branch`.

The developer picks one outcome for the slot:

- Stash: `git stash push -u -m "slot-<letter> <KEY> <branch>"`. The stash list is shared by all worktrees of the repo, so the message must name the slot and ticket.
- Commit: a WIP commit on the slot's branch, not pushed. Unavailable on a detached HEAD.
- Commit and push: publishes the work, so it is only offered as an explicit choice. Hidden when the branch is already merged or the slot is detached. The review and verify gates may refuse the push; if so the script reports it and leaves the slot as it was.
- Clear: save a patch, then reset and clean.
- Other: the developer says what to do, or aborts and the slot is left untouched.

The skill passes the choice to `release --dirty-action stash|commit|push|discard|keep`. After any action that leaves the slot clean, the script runs `git switch --detach`, and the slot is free. If the developer declines, the flow stops. An unattended run never discards and stops with the exit code.

### 3. Recover locked slots

On exit code 3 (every slot locked), the skill shows the status table with ages and offers `release <letter>` for the oldest slot. It frees the slot only after the developer confirms.

### Saving a patch before discard

`discard` always writes a patch first:

1. Run `git add -A`, then `git diff --cached --binary HEAD` into `<pool>/.jira-archive/slot-<letter>-<date>.patch`. This captures edits, deletions and untracked files.
2. If the status was dirty but the patch cannot be written or is empty, abort without discarding.
3. Run `git reset --hard`, `git clean -fd` and `git switch --detach`.
4. Print the patch path and the branch. The developer can recover with `git apply <patch>`.

## Open points for the implementer

These are small calls left to the builder.

- Whether `git add -A` behaves well with the package folders in a real slot. Check against a real slot.
- The exact shape of the `slot_state --json` output. Keep it flat and stable, because the skill reads it.
- Whether `release --dirty-action` accepts one value or also a default through `flowconfig.py`. Start with the flag only.

## Tests

Tests go next to the existing slot tests in `scripts/tests/test_slots.py`, using `gitfixture.py`:

- A dirty slot released with each `--dirty-action` ends clean and detached, and stash, commit and patch outputs exist where expected.
- A discard with an unwritable patch folder leaves the slot dirty and exits non-zero.
- Ignored paths survive a discard.
- `slot_state --json` reports branch, ticket, merged state and file lists for a dirty, a detached and a merged-branch slot.
- `acquire` still skips a dirty slot and never discards on its own.
