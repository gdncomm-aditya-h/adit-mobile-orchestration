# Optional Jenkins phases in the ticket flow

Status: draft for approval. Nothing is built yet. Ticket: IOS-48040.

## Intent

The ticket flow runs every phase on the developer's laptop. IOS-48040 asks for an option to send some phases to the Jenkins AI cloud agent instead: plan draft, implementation and review. The laptop stays the default and Jenkins is opt-in per phase. Verify always runs on the laptop, because the Jenkins pod has no Xcode.

The work lives on branch `ios-orchestrations-jenkins-integration` and ships as its own PR. It is deliberately not part of agent-plugins#595.

## Diagrams

- [Plan phase, laptop or Jenkins](../../../assets/jenkins-integration-plan-phase.html)
- [How the Jenkins setup is detected](../../../assets/jenkins-integration-detection.html)
- [After Jenkins opens the PR](../../../assets/jenkins-integration-takeover.html)

The older overview is `assets/jenkins-hybrid-flow.svg`.

## Facts this design rests on

These come from the upstream README of `gdncomm/jenkins-ci-jobs-automation` and the `jenkins-ai-agent` plugin (1.7.0). None of them has been confirmed by a real run yet. The spike in phase 0 does that.

- A config folder holds a `Jenkinsfile` with `type: 'ai-agent-code'`. Jenkins turns it into a multibranch job once. Each later run is a build on that job with an `AGENT_MODE` and an `OVERRIDE_PROPERTIES` block.
- Runs are one-shot. The agent works non-interactively and takes its inputs up front. There is no chat with a running job. Any follow-up is a new run.
- `PLAN` attaches `plan.txt` to the Jira ticket and updates the description. `IMPLEMENTATION` pushes `ai/<KEY>`, opens a PR and posts a Jira comment. `CODE_REVIEW` posts inline PR comments and one summary comment.
- The pod has no Xcode. The agent never compiles or tests. For a repo without its own Jenkins build job, the run ends at PR creation.
- Credentials are per developer, stored in the developer's Jenkins profile. The plugin needs `JENKINS_CI_URL`, `JENKINS_CI_USER_ID` and `JENKINS_CI_TOKEN` in the environment.
- The config repo `blibli-ios-ai-agent-config` already exists locally and is pinned to BlibliIOSApp, base `develop`.
- `skills/ios-orchestration-*`, `scripts/` and `hooks/hooks.json` are mirrored from agent-plugins#595.

## Goals

- Jenkins is optional. A developer who never opts in sees no change.
- Each phase picks its backend, laptop or Jenkins, in one question after preflight.
- The orchestration detects whether the developer has a working Jenkins setup. It never assumes one.
- No Jenkins path or URL is hardcoded. Each developer's folder path and job URL are discovered or asked once and saved outside the repo.
- When the setup is missing, the developer gets install help from a deck shipped inside the skill.
- Whatever Jenkins produces is treated as untested code and goes through the local audit and verify before it counts.

## Non-goals and anti-goals

- No Jenkins verify. Build, tests and click tests stay on the laptop.
- No own Jenkins REST client. Runs go through the existing `jenkins-ai-agent` plugin scripts.
- No central runner route in v1. Only the config-folder route.
- Never push or merge anything Jenkins produced before local verify passes. Never let Jenkins's early PR look like a finished PR.
- Failure of verify is fixed locally, never by a Jenkins fix run. This saves time and tokens.
- Anti-goal: an integration that makes the flow slower or costlier than laptop only. That is why phase 0 measures first.

## Approaches considered

A. A new skill `ios-orchestration-jenkins` owns detect, trigger and poll. `ticket-to-pr` gets a few hook lines that call it when a phase is set to Jenkins. Chosen.

B. Put all of it inside `ticket-to-pr` and the flow config. Rejected. It spreads Jenkins logic through a mirrored file and is hard to remove later.

C. Write our own Jenkins REST client. Rejected. It duplicates the plugin and its credential handling.

A fully separate skill with no hook lines was also considered. It avoids touching mirrored files but gives no per-phase choice, which is what the ticket asks for.

## Design

### Choosing backends

After preflight, `ticket-to-pr` asks once: plan, implementation and review, each laptop or Jenkins. The answer is saved in the flow config. The default is laptop for all three. If any phase is Jenkins, detection runs before anything else.

### Detection

Detection runs these checks in order and stops at the first failure.

1. The `JENKINS_CI_*` variables are set.
2. The config folder is known. A saved path under `~/.claude/ios-ticket-flow/` is used first. If there is none, ask the developer where it is.
3. The folder's `Jenkinsfile` has `type: 'ai-agent-code'`.
4. The job URL answers. The URL is saved after the first successful check.

A failure leads to the install help. After the help the developer can recheck or fall back to laptop. The folder path and job URL are stored per developer outside the repo, like the test account file.

### Install help

The new skill has a `references/` folder with the original pptx and a markdown copy of each slide. Agents read markdown well and pptx badly, and developers can still open the original. The deck is supplied later by the ticket owner.

### Plan phase

Both backends end with `plan.txt` on the ticket. The local flow runs plan draft and posts the plan. A Jenkins `PLAN` run writes the attachment. The local enrich step always reads `plan.txt` back from the ticket and the engineer approves. After approval the approved plan is re-attached as `plan.txt` so implementation reads the final version.

A revision is normally done locally. A Jenkins revision is a Jira comment plus a new `PLAN` run, which replaces the old attachment. The skill checks that exactly one current plan attachment remains, because an older `plan.txt` can win over a newer `plan-<repo>.txt`.

Before any Jenkins `PLAN` or `IMPLEMENTATION` run the skill calls the plugin's `check-jira-ticket-readiness`, since one-shot runs need a complete ticket.

### Implementation and takeover

On Jenkins, the skill triggers `IMPLEMENTATION`, polls the build, and reads the PR link from the Jira comment. Then it takes the PR over.

1. Make the PR a draft at once with `gh pr ready --undo`.
2. Take a worktree slot from the base branch, arm the gate and take the baseline as today.
3. Fetch `ai/<KEY>` into that worktree. The branch name is kept, not renamed.
4. Run the local audit with its fix rounds, then verify.
5. If verify fails, fix locally and rerun. No Jenkins fix run.
6. If verify passes, push local fixes (the gate allows it only now), update the PR description through `create-pr`, post the Jira evidence comment, add the validation label and start `pr-watch`.

The existing gate keeps blocking pushes until verify passes, so Jenkins code cannot reach the PR unverified by the laptop.

### Review

Review comments are handled by `reply-pr-comments` locally. A Jenkins `CODE_REVIEW` run is an optional alternative that posts inline comments on the PR. Review fixes are local.

## Delivery plan

Planning goes first. A Jenkins `PLAN` run opens no PR and changes no code, its only output is `plan.txt` on the ticket, and a human approves the plan before anything is built. That makes it the safest phase to test and the best fit for one-shot runs. Implementation comes after planning has proven itself.

Only phase 0 is planned in detail now. Phases 1 and 2 are outlines that stay conditional. Nothing in them is built before the phase before it is written up and the owner approves.

Phase 0, planning spike. The first step is read only: check that the `JENKINS_CI_*` variables are set and that the job answers. Then pick a test ticket whose description holds everything the agent needs, with no links to files it cannot read. Measure the laptop planning flow on a comparable ticket as the baseline. Run one Jenkins `PLAN` on the test ticket by hand using the plugin skills, read `plan.txt` back, and approve it locally. Then run one revision, a Jira comment plus a second `PLAN` run. The spike also answers whether a local plan can be uploaded as `plan.txt`, whether a repeated run replaces or duplicates the attachment, and whether the agent uses the revision comment. The runs write to a real ticket and start real cloud runs, so the owner names the ticket and approves each run.

Phase 1, Jenkins planning. Detection, install help and the Jenkins plan option wired into `ticket-to-pr`. Implementation and review stay local.

Phase 2, Jenkins implementation with the takeover flow, then review as an option. Started only after phase 1 shows a gain. It begins with its own spike, a single `IMPLEMENTATION` run, because the pod cannot compile.

The bar for continuing past phase 0, adapted from the owner's bar for planning (the owner confirms): the developer's hands-on minutes to an approved plan drop by at least 30% against the laptop baseline, and the plan is approved after at most one revision run. If either fails, phase 1 is not built and the write-up says why. Phase 2 keeps the owner's original bar: at least 30% less hands-on time, and a Jenkins PR that compiles or needs at most one local fix round.

## Where the code lives

`tools/sync_from_pr.sh` replaces the whole `skills/`, `scripts/` and `hooks/` folders with the 595 copy, and `--check` diffs them whole. Anything extra in those folders is deleted by the next sync. So the Jenkins work follows these rules. They are my calls, made after reading the script.

- The new skill is `skills/jenkins-orchestration/`. The name does not match `ios-orchestration-*`.
- Its helper scripts live inside the skill folder, at `skills/jenkins-orchestration/scripts/`, never in the top-level `scripts/`. Its tests live in `tests/`.
- `tools/sync_from_pr.sh` is changed to remove and compare only the `ios-orchestration-*` skill folders, so `jenkins-orchestration` survives a sync and does not count as drift.
- The hook lines in `skills/ios-orchestration-ticket-to-pr/SKILL.md` would be overwritten by a sync. They are kept as a patch file in `patches/` that the sync script applies after copying. `--check` compares after the patch. If the 595 owner later accepts the hook lines upstream, the patch is deleted.
- The per-phase backend choice and the saved folder path and job URL live in `~/.claude/ios-ticket-flow/jenkins.json`, owned by the new skill. `flowconfig.py` is mirrored, so it is not changed.
- `AGENTS.md` gets one short exception that names these files and the patch.

## Failure handling

These are defaults I picked. They go in the skill and can be changed in `jenkins.json`.

- Polling a run times out after 60 minutes.
- A failed build, a build with no PR, a Jira comment without a PR link, or a timeout is reported with the build URL. The developer chooses between running once more or falling back to laptop. Nothing retries on its own.
- A cancelled run is treated like a failed one.
- If the ticket has no Jira credentials set, the readiness check is skipped, as the plugin already does.

## Jira credentials

Attaching the approved plan as `plan.txt` is a write to Jira that the Atlassian tool here cannot do. The skill uses the same `JIRA_URL`, `JIRA_TOKEN` and `JIRA_USER` variables the plugin's readiness check already uses, through the Jira REST attachment endpoint. Phase 1 only needs this upload. Downloading a plan back from Jira is only needed for a Jenkins `PLAN` run, which is phase 2. The spike confirms the upload works.

## Constraints

- This branch deliberately diverges from 595 as described above. The sync script change, the patch file and the `AGENTS.md` exception land in the same PR as the Jenkins work.
- Credentials and the folder path are never committed.
- Docs follow the repo style: plain sentences, no em dashes, no bold labels on list items, sentence-case headings.

## Open questions

- Which ticket the spike uses.
- Whether `BlibliIOSApp` has a Jenkins build job configured. It decides whether Jenkins ever builds anything. The first step of phase 0 finds out.
- Whether `create-pr` can update the description of an existing PR. If not, a small wrapper goes inside `skills/jenkins-orchestration/`.
- Whether a repeated `PLAN` run replaces or duplicates `plan.txt` in Jira, and whether it uses the revision comment as input.
- Which label name marks a validated PR. It will be a flow config value.
- Whether the concurrency cap mentioned by the owner exists. Nothing in the upstream docs says so.

## Verification

- Phase 0 produces a short write-up of the measured numbers.
- Detection has a unit test per failing check and one for the ready path, with the Jenkins calls faked.
- The takeover has gate tests: no push before verify, draft is applied at once, a Jenkins PR never gets the validation label before verify passes.
- `python3 -m unittest discover -s scripts/tests` and `python3 -m unittest discover -s tests` pass before the PR.
- The sync check passes with the new exception in place.
