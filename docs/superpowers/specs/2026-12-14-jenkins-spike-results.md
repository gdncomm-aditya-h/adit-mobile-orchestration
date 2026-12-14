# Jenkins spike results (IOS-48040)

Status: in progress. Phase 0 of `docs/superpowers/plans/2026-12-14-jenkins-integration.md`.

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
