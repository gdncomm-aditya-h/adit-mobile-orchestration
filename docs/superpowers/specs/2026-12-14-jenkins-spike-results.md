# Jenkins spike results (IOS-48040)

Status: in progress, paused on 2026-12-18. See `2026-12-18-jenkins-next-steps.md` for what is left. Phase 0 of `docs/superpowers/plans/2026-12-14-jenkins-integration.md`.

## Readiness

Checked on 2026-12-14. All checks were read only. No value of any credential is recorded here.

- Credentials: `JENKINS_CI_URL`, `JENKINS_CI_USER_ID`, `JENKINS_CI_TOKEN`, `JIRA_URL`, `JIRA_USER` and `JIRA_TOKEN` are all set in the developer's shell.
- Jenkins answers: an authenticated GET on the `GitHub/gdncomm/GDN` folder returns 200 and lists the team folders.
- Config folder: `blibli-ios-ai-agent-config` has a `Jenkinsfile` with `type: 'ai-agent-code'`. Its remote is `gdncomm/blibli-ios-ai-agent-config`. No `.cache/` job URL file exists, so the setup skill never saved one.
- The config job exists on Jenkins at `GitHub/gdncomm/GDN/APPS/blibli-ios-ai-agent-config`. It is a multibranch job with 42 branch jobs, one per developer branch of the config repo, for example `adit-jenkins-hopefully-this-work`. Other developers' recent runs on it ended in SUCCESS. A run is a build of a branch job, so a developer's own run lives on their own branch of the config repo.
- BlibliIOSApp has a `Jenkinsfile` of type `ios` with `ai_agent_plugins` set to `mobileapps-ios` and `mobileapps-foundation`, so the cloud agent loads the team plugins. It has no `ai_agent_jenkins_build_url`.
- No Jenkins build job named like BlibliIOSApp exists in any team folder under `GitHub/gdncomm/GDN` (scanned one level deep, names containing `blibliiosapp`, or `ios` with `blibli`). Per the upstream README, a run then ends after the PR is created, with no build. The job could still exist under a different name, which the owner should confirm.

What this means for the design:

- Detection should look for the developer's own branch job, not only the config folder and the job root.
- The Jenkins PR is expected to arrive with no build behind it, so local verify is the only build and test.

## Method

- Ticket A is IOS-45802, used for the laptop planning baseline. Ticket B is IOS-45803, used for every Jenkins run. Both are Periphery clean-up tickets with 2 findings. Do not change the status of either ticket.
- The bar to continue is a drop of at least 30% in hands-on minutes against the laptop baseline. Hands-on time means the minutes the developer spends typing, fixing setup or reading, not the wall clock of the run.
- Every Jenkins run, Jira write and Jenkins-opened PR needed a fresh yes from the owner.
- The trigger is `simulate_webhook.sh` from the `setup-jenkins-ai-agent` skill, run from the config repo with the repo-level job URL.

## Planning run (build 9)

- The PLAN run on IOS-45803 succeeded in 3 min 6 s of wall time.
- The plan splits the work into 2 PRs. PR 1 renames the unused `dismiss(_ animated:)` to a private `showExitChatConfirmation()` and updates the `#selector` and the direct call. PR 2 removes `lastOpenedDate` and its two assignments and keeps `updateLastOpenedDate()`.
- The plan was not checked against the code yet, and hands-on time was not measured. The laptop baseline on IOS-45802 was not run yet. The 30% decision is therefore still open.
- Reaching a green PLAN run took 9 builds because of setup problems, listed below. That setup is a one-time cost per developer.

## Setup lessons

- A new branch job needs one parameterless build to register its parameters.
- The trigger script needs the repo-level job URL, not the branch job URL. The branch URL makes it double the branch name and fail with "Branch job was not created".
- Jira access needs a user-scoped Jenkins credential named `JIRA_CREDENTIAL`.
- GitHub access needs a fine-grained token. The organization forbids classic tokens. Its resource owner is `gdncomm` and its repositories are `gdncomm/BlibliIOSApp` and `gdncomm/agent-plugins`, because every run clones the plugin repo.
- IMPLEMENTATION needs a user-scoped secret text credential named `JENKINS_API_TOKEN`, because the build starts per-repository child runs. Build 10 failed on this.
- IMPLEMENTATION also needs the GitHub token to have Contents, Pull requests and Issues at read and write. With only Contents and Metadata, the "Ensure PR Exists" stage ran `gh pr list` and exited 1 with no message (build 11). This cause is likely but not confirmed until a retry passes.
- Changing a fine-grained token's permissions creates an update request that an organization owner must approve. The developer cannot approve it.
- A failed `curl` can print the Jenkins user and token. Redact output, and rotate the token if it was printed.

## Implementation attempts

- Build 10 failed in about 30 s on the missing `JENKINS_API_TOKEN` credential.
- Build 11 passed Validate Parameters, Pre-flight and Clone Repository, then failed at Ensure PR Exists. Nothing was pushed, no PR was opened and nothing was written to Jira.
- The permission update for the GitHub token is submitted and waiting for an organization owner.
