# Optional Jenkins phases Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Measure whether sending implementation to the Jenkins AI agent saves the developer real time (phase 0), and only then build detection, install help and the takeover flow (phase 1).

**Architecture:** Phase 0 is a manual, approval-gated experiment using the existing `jenkins-ai-agent` plugin skills and no new code. Phase 1 adds a new skill `skills/jenkins-orchestration/` with its own scripts, a small hook patch for `ticket-to-pr`, and a narrowed sync script. Phase 1 is an outline until phase 0 passes the bar.

**Tech Stack:** Python 3 (`unittest`), POSIX sh (`tools/sync_from_pr.sh`), `gh`, `curl`, the Jira REST API, the `jenkins-ai-agent` plugin 1.7.0 scripts.

**Spec:** `docs/superpowers/specs/2026-12-14-jenkins-integration-design.md`

## Global Constraints

- Branch is `ios-orchestrations-jenkins-integration`. Never push to `main` from this plan. Push only the branch, and only when the owner says so.
- Every Jenkins run, every Jira write and every PR opened by Jenkins needs the owner's explicit yes for that ticket and mode, asked right before it.
- Credentials, tokens, folder paths and job URLs are never written to the repo, to a doc, or to a Jira comment. Environment variables are reported as set or unset, never by value.
- Plugin script paths are resolved at run time under `~/.claude/plugins/cache/*/jenkins-ai-agent/*/skills/`, never hardcoded.
- Do not edit `skills/ios-orchestration-*`, `scripts/` or `hooks/hooks.json` except through the patch file described in the spec.
- Docs follow the repo style: plain sentences, no em dashes, no bold labels on list items, sentence-case headings.
- The bar for phase 1 is at least 30% less hands-on time than the laptop baseline, and a Jenkins PR that compiles or needs at most one local fix round.

## Review Focus

- A missing `JENKINS_CI_*` variable is named in the report, and no value ever appears in output or logs.
- A job URL that hangs or answers 401 or 404 is reported as "not ready" within 15 seconds, not as a crash.
- A config folder whose `Jenkinsfile` has the wrong `type` is rejected with the found type named.
- A repeated `plan.txt` upload leaves exactly one current plan attachment, or the run stops and says which duplicates exist.
- A Jenkins-opened PR is a draft before any local work starts, and never gets the validation label before verify passes.

---

## Phase 0: spike

### Task 1: Read-only readiness check

**Files:**
- Create: `docs/superpowers/specs/2026-12-14-jenkins-spike-results.md` (results note, header and "Readiness" section only for now)

**Interfaces:**
- Produces: a "Readiness" section that states, as yes or no, whether credentials are set, the config folder is valid, the job URL answers, and whether BlibliIOSApp has a Jenkins build job.

- [ ] **Step 1: Report which of `JENKINS_CI_URL`, `JENKINS_CI_USER_ID`, `JENKINS_CI_TOKEN`, `JIRA_URL`, `JIRA_USER`, `JIRA_TOKEN` are set.** Run `printenv VAR >/dev/null && echo "VAR set" || echo "VAR unset"` for each name. Expected: a set or unset line per name, no values.
- [ ] **Step 2: Check the config folder.** In `/Users/aditya.h/Documents/work/repos/blibli-ios-ai-agent-config`, confirm `Jenkinsfile` contains `type: 'ai-agent-code'` and `git remote -v` points at `gdncomm/blibli-ios-ai-agent-config`.
- [ ] **Step 3: Find the saved job URL.** Look for `.cache/blibli-ios-ai-agent-config_jenkins_url.txt` in that folder. If absent, record "no saved URL" and ask the owner for the job URL. Do not guess one.
- [ ] **Step 4: Ask the owner for a yes, then check the job answers.** `curl -s -o /dev/null -w "%{http_code}" -m 15 -u "$JENKINS_CI_USER_ID:$JENKINS_CI_TOKEN" "<job URL>api/json"`. Expected: `200`. Any other code is recorded, not retried.
- [ ] **Step 5: Check for a Jenkins build job for BlibliIOSApp.** `gh api repos/gdncomm/BlibliIOSApp/contents/Jenkinsfile -H 'Accept: application/vnd.github.raw'` and look for `ai_agent_jenkins_build_url`. Record present, absent, or no `Jenkinsfile`. Absent means the run ends at PR creation with no build.
- [ ] **Step 6: Write the "Readiness" section and commit** with message `docs: jenkins spike readiness check`.

### Task 2: Choose tickets and the measuring rules

**Files:**
- Modify: `docs/superpowers/specs/2026-12-14-jenkins-spike-results.md` (add "Method" section)

**Interfaces:**
- Consumes: the Readiness section from Task 1 (stop here if credentials or the job are not ready).
- Produces: two named tickets, A for the laptop baseline and B for Jenkins, and the table columns used in Task 6.

- [ ] **Step 1: Ask the owner to name two comparable low-risk tickets.** Same size and same module area if possible. Record both keys.
- [ ] **Step 2: Fix the table columns in the note.** Columns are: ticket, backend, wall minutes, hands-on minutes, tokens, PR compiles (yes, no, not attempted), local fix rounds. Hands-on minutes means minutes the developer actively prompts, reviews or fixes, written down by the developer. Tokens for the laptop come from the session usage. Tokens and cost for Jenkins come from the Jenkins AI Agent Job Adoption dashboard, or from build artifacts if `agent.transcript.enabled` is on.
- [ ] **Step 3: Commit** with message `docs: jenkins spike method`.

### Task 3: Laptop baseline on ticket A

**Files:**
- Modify: `docs/superpowers/specs/2026-12-14-jenkins-spike-results.md` (add the row for ticket A)

**Interfaces:**
- Consumes: ticket A and the table columns from Task 2.
- Produces: one filled table row for ticket A.

- [ ] **Step 1: The developer runs `ios-orchestration-ticket-to-pr` on ticket A as today** and records start time, hands-on minutes and the end of verify.
- [ ] **Step 2: Fill the row** from those numbers and the session token usage.
- [ ] **Step 3: Commit** with message `docs: jenkins spike baseline row`.

### Task 4: Plan upload test on ticket B

**Files:**
- Modify: `docs/superpowers/specs/2026-12-14-jenkins-spike-results.md` (add "Plan attachment" section)

**Interfaces:**
- Consumes: ticket B and `JIRA_URL`, `JIRA_USER`, `JIRA_TOKEN` from Task 1.
- Produces: an answer to "does a second `plan.txt` upload replace the first, or duplicate it".

- [ ] **Step 1: Ask the owner for a yes to write to ticket B.** Then upload a small local `plan.txt` with `curl -X POST -H "X-Atlassian-Token: no-check" -u "$JIRA_USER:$JIRA_TOKEN" -F "file=@plan.txt" "$JIRA_URL/rest/api/3/issue/<B>/attachments"`. Expected: HTTP 200 with the attachment id.
- [ ] **Step 2: Upload a second `plan.txt` with different content** and list the ticket's attachments with `getJiraIssue` fields `attachment`. Record whether there is one file or two with the same name.
- [ ] **Step 3: Record the result.** If two exist, note that the real skill must delete the old one by id first.
- [ ] **Step 4: Commit** with message `docs: jenkins spike plan attachment result`.

### Task 5: Jenkins IMPLEMENTATION run on ticket B

**Files:**
- Modify: `docs/superpowers/specs/2026-12-14-jenkins-spike-results.md` (add the row for ticket B and an "Observations" section)

**Interfaces:**
- Consumes: the approved plan attached as `plan.txt` on ticket B, the trigger script of the `jenkins-ai-agent` plugin resolved at run time, and the job URL from Task 1.
- Produces: the row for ticket B and a list of what Jenkins did differently from the docs.

- [ ] **Step 1: Run the plugin's `check-jira-ticket-readiness` on ticket B** and record the score.
- [ ] **Step 2: Ask the owner for a yes naming ticket B and mode `IMPLEMENTATION`.** Then trigger the run through the plugin's `setup-jenkins-ai-agent` flow against the config folder. Record the build URL and the start time.
- [ ] **Step 3: Poll until the build ends.** Record the end time and the result. If it fails, times out or opens no PR, record that as the outcome and skip to Step 7.
- [ ] **Step 4: Read the PR link from the Jira comment.** Make the PR a draft at once with `gh pr ready --undo <PR>`.
- [ ] **Step 5: Fetch `ai/<B>` into a worktree slot** with the existing slot script, then run `ios-orchestration-audit-changes` and `ios-orchestration-verify-ticket` on it. Record whether it compiled and the number of local fix rounds.
- [ ] **Step 6: Record the developer's hands-on minutes** for the whole of ticket B and the Jenkins tokens and cost.
- [ ] **Step 7: Close the test PR** (`gh pr close <PR>`) unless the owner wants it kept, then commit the note with message `docs: jenkins spike implementation run`.

### Task 6: Results and decision

**Files:**
- Modify: `docs/superpowers/specs/2026-12-14-jenkins-spike-results.md` (add "Decision" section)

**Interfaces:**
- Consumes: both table rows and the observations.
- Produces: a pass or fail against the bar, in one sentence each for hands-on time and compile or fix rounds.

- [ ] **Step 1: Compute the hands-on drop** as `(A - B) / A` from the two rows and state it as a percentage.
- [ ] **Step 2: State pass or fail** for the 30% drop and for "compiles or at most one fix round". Phase 1 starts only if both pass.
- [ ] **Step 3: List what differed from the design doc** (plan replace or duplicate, PR draft behavior, build job presence) and propose edits to the design doc.
- [ ] **Step 4: Commit** with message `docs: jenkins spike results`. Stop here and show the owner the results.

---

## Phase 1: narrow v1 (outline, conditional)

Starts only after Task 6 passes the bar and the owner agrees. It is rewritten as its own detailed plan at that point, using the spike's corrections. The tasks it will contain:

- Task 7, narrowed sync. `tools/sync_from_pr.sh` removes and compares only `skills/ios-orchestration-*`, `scripts/` and `hooks/`, applies `patches/ticket-to-pr-jenkins.patch` after copying, and `--check` compares after the patch. Test: a new `tests/test_sync_script.py` builds a fake source and target and asserts that `skills/jenkins-orchestration/` survives a sync and does not count as drift.
- Task 8, detection. `skills/jenkins-orchestration/scripts/detect.py` with `detect(env: Mapping[str, str], config_path: Path | None, http_get: Callable[[str], int]) -> DetectResult`, where `DetectResult` has `ready: bool` and `failed_check: str | None`. Tests cover each failing check and the ready path with `http_get` faked, plus the secret-never-printed case from Review Focus.
- Task 9, saved config. `jenkins.json` under `~/.claude/ios-ticket-flow/` holding per-phase backend, folder path, job URL and poll timeout. Test: a round trip and a missing-file default of laptop for every phase.
- Task 10, plan attachment. A helper that uploads `plan.txt` and, if the spike found duplicates, deletes the old attachment by id first. Test with a faked Jira client.
- Task 11, takeover. The skill steps for polling, `gh pr ready --undo`, slot fetch of `ai/<KEY>`, local audit and verify, and the label only after verify. Test: gate tests that no push happens before verify and no label before verify passes.
- Task 12, hook patch, install help and docs. The `ticket-to-pr` hook lines as a patch, the `references/` deck folder, the `AGENTS.md` exception, and the README and `docs/ticket-flow.md` updates.

Phase 2 (plan and review as Jenkins options) is not planned until phase 1 has shipped and shown a gain.
