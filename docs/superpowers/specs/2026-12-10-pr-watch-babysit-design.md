# Extend pr-watch to babysit several PRs

Status: draft for approval. Nothing is built yet.

## Intent

An engineer often has more than one PR open and waiting. Today `ios-orchestration-pr-watch` watches exactly one PR, never asks how long to watch, and only notices unresolved review threads. The engineer wants one call that babysits several PRs, stops by itself, and reacts to the signals that matter on a repo with no CI.

We extend `pr-watch` instead of adding a new skill. The name `ios-orchestration-pr-babysit` is not created.

## Facts this design rests on

- `scripts/pr_watch.sh` polls with `gh` every 60 seconds at no model cost, prints one JSON event, and exits. The skill handles the event and starts the script again.
- Five recent open PRs in gdncomm/BlibliIOSApp have 0 checks, so there is no CI signal to watch. `ci_fail` stays in the script for other repos.
- GitHub cannot push to a laptop session, so every trigger is polling underneath.
- `ios-orchestration-ticket-to-pr` starts `pr-watch` after the draft PR and promises it adds no question.
- `skills/ios-orchestration-*` and `scripts/` are mirrored from agent-plugins#595. The change is made there, then synced here.

## Goals

- Accept several PR numbers or URLs, or a PR list URL, in one call.
- Ask the engineer once, at the start, how long to watch.
- Stop on its own: merged, closed, or the chosen time is up. Say the stop conditions in one line at start.
- Notice top-level PR comments and "changes requested" reviews, not only unresolved review threads.
- Report when a PR becomes approved, and keep watching until it merges.
- Ask whether to watch from draft or from ready.

## Non-goals and anti-goals

- No new skill, no cron, no `Monitor`, no change to the one-event-then-exit model.
- No CI work. The `ci_fail` path is left as it is.
- No Jenkins handling. It is unrelated to babysit.
- No durable watching after the session ends. This is documented, not solved.
- Never touch a PR the current user did not author. Replying to a colleague's review comments would be wrong.
- Never merge, never mark ready, never force push. These existing rules stay.

## Approaches considered

A. Skill-only fan-out. The skill owns intake and questions and starts one `pr_watch.sh` per PR. The script gains the missing events and two flags. Chosen.

B. One watcher process for all PRs, streaming events through `Monitor`. Rejected: `Monitor` expires after at most 30 minutes and has to be re-armed, which fights a 2 hour or longer cap, and it rewrites a script that works.

C. One watcher for all PRs that exits on the first event from any PR. Rejected: every re-arm resets all baselines, so it needs a state file for little gain.

The cost of A is N background processes and about 2N `gh` calls a minute. That is fine for a handful of PRs.

## Design

### Script changes in pr_watch.sh

- `--since <ISO time>`: baseline for top-level comments and reviews. Default is the time the script starts. Our call: older top-level comments are ignored on the first start, because they have no resolved state to tell handled from unhandled. Unresolved review threads are still counted regardless of time.
- `comments` event also fires for a top-level PR comment or a review with state `CHANGES_REQUESTED`, written by someone other than the current user after the baseline. The detail names which kind.
- `approved` event: fires when `reviewDecision` becomes `APPROVED` after the script started. If the PR is already approved at start, it does not fire. This is what stops a re-arm from firing again at once.
- `--from draft|ready`, default `draft`. With `draft`, behavior is as today: events fire while the PR is a draft and `ready` is reported when it leaves draft. With `ready`, a draft PR produces only `merged` and `closed` until it leaves draft, then `ready` is reported and normal events follow. This reading of "draft or ready" is our call and needs the approver's yes.
- Check order stays: merged, closed, dirty, ci_fail, comments, approved, ready, timeout.

### Skill changes in ios-orchestration-pr-watch

- Input: one or more PR numbers or URLs, or one list URL, plus `--repo` and `--key`. A list URL is resolved only through its `q=` value with `gh pr list --search`. Anything else in the URL is ignored and said so.
- Keep only PRs whose author is the current `gh` user. Name the skipped ones.
- Standalone start asks once, in one message: the resolved PR list to confirm when it came from a list URL, draft or ready, and how long to watch (2 hours, 8 hours, or until merged). Defaults are draft and 8 hours.
- `until merged` means 7 days. Our call: a hard ceiling is safer than an endless loop, and the session rarely lives longer.
- When `ios-orchestration-ticket-to-pr` starts it (a single PR with `--key`), ask nothing and use the defaults. That keeps its promise of no added question.
- The ticket key per PR comes from its branch name. `--key` is accepted only with a single PR.
- Record the deadline at start. Every re-arm passes the remaining seconds as `--timeout` and the time of the handled event as `--since`, so the chosen cap holds across re-arms. Today each re-arm restarts the full timeout.
- Add `approved` to the event table: report it in one line, keep watching.
- Print the stop conditions in one line at start, for example "watching 3 PRs for 2h, stops on merge, close or time".
- Events from different PRs are handled one at a time, in the order they wake the session.

### Tests

Extend `scripts/tests/test_pr_watch.py`. The fake `gh` view needs `comments`, `reviews`, `reviewDecision` and the baseline. Cases: a newer top-level comment by someone else fires; an older one and the user's own do not; `CHANGES_REQUESTED` fires; `approved` fires on a transition and not when already approved; `--from ready` stays silent on a draft until it leaves draft. The skill text has no unit test: run it once on a real PR before the mirror PR merges.

### Mirror and docs

Change agent-plugins#595, run `tools/sync_from_pr.sh` and `--check`. No skill is added, so the diagrams stay. Update the README table and `docs/` if they describe `pr-watch` events, bump `VERSION` and `.claude-plugin/plugin.json`, and add a `CHANGELOG.md` line.

## Left to the builder

- Check whether `ios-orchestration-reply-pr-comments` can answer top-level comments and review summaries. If it cannot, the `comments` event still fires and the skill reports it to the engineer instead of routing it.
- Exact wording of the start question and the stop-conditions line.
- Whether `ticket-to-pr` line 77 needs the word `approved` added.
