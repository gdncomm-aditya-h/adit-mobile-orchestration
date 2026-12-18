# Jenkins integration: where we stopped and what is next (IOS-48040)

Written on Friday 2026-12-18. Branch: `ios-orchestrations-jenkins-integration`. Nothing here is merged and no PR is open. This work is separate from agent-plugins#595, which is not touched.

## Where we are

- Phase 0 is the planning spike. The Jenkins PLAN run on IOS-45803 worked (build 9, 3 min 6 s) and produced a plan with 2 PRs.
- The end-to-end try with every phase on Jenkins started. IMPLEMENTATION failed twice in setup (builds 10 and 11) and is waiting on a GitHub token approval.
- No code for the new `skills/jenkins-orchestration/` skill exists. Phase 1 starts only if the spike passes the 30% bar.
- Mirrored skills in `skills/ios-orchestration-*`, `scripts/` and `hooks/hooks.json` are identical to agent-plugins `ios-orchestration-improvements`. `tools/sync_from_pr.sh --check` passes.
- The helicopter diagram is `assets/orchestration-jenkins-overview.html`. It now shows that the IMPLEMENTATION spike is blocked on setup.
- The agent-plugins branch `adit/orchestrations-jenkins-integration` is pushed with no commits and no PR.
- The config repo `blibli-ios-ai-agent-config` on branch `adit-jenkins-hopefully-this-work` is unchanged.

## Blocked on

An organization owner of `gdncomm` must approve the update request for the token "Jenkins GITHUB_TOKEN Blibliios". It adds Pull requests and Issues at read and write. The request is at https://github.com/settings/personal-access-tokens/25075538 and shows as Pending.

## Monday

1. Check the token request is approved. If not, ask an organization owner.
2. Confirm the Jenkins token rotation. The old token was printed once by a failed `curl`. Check that the old token "adit 1" is revoked and that `JENKINS_CI_TOKEN` in the shell profile holds the new token. This is not confirmed yet.
3. Retry IMPLEMENTATION on IOS-45803. The owner already said yes to this run as a draft. Run `simulate_webhook.sh` from the config repo with the repo-level job URL `.../job/blibli-ios-ai-agent-config/`, branch `adit-jenkins-hopefully-this-work`, mode `IMPLEMENTATION` and the 18 override properties (base `develop`, work branch `ai/IOS-45803`, plan opus, implementation sonnet, codereview opus, `sandbox.mode=false`). Read stage errors from `wfapi/describe`.
4. When a PR appears, make it a draft with `gh pr ready --undo <PR>`, then compare its diff to PR 1 of the plan.
5. Ask the owner before running CODE_REVIEW. It may post comments on the PR and needs a fresh yes.
6. Run the local audit (`ios-orchestration-audit-changes`) and verify (`ios-orchestration-verify-ticket`) on the PR branch. If verify fails, fix locally, never with a Jenkins fix run.
7. Run the laptop planning baseline on IOS-45802 (`ios-orchestration-plan-from-ticket`, then `ios-orchestration-enrich-plan`) and record the hands-on minutes. The Periphery findings are an unused struct `ChatRoomModel` in `CustomerServiceChatFirebaseDataSource.swift:184` and the property `shouldShowRedIndicator` in `CustomerServiceChatManager.swift:76`.
8. Run the plan upload test and one revision run, then fill the results table and decide against the 30% bar. The owner has not confirmed the adapted planning bar (hands-on minutes to an approved plan drop at least 30%, approved after at most one revision run).

## After the decision

- If the spike passes, write the Phase 1 plan: detection, install help, saved config, and the new skill `skills/jenkins-orchestration/`. Phase 2 (implementation and review on Jenkins) follows with its own spike.
- If it fails, record that in the results note and stop. The diagrams stay as the design record.

## Clean up and open questions

- IOS-45803 carries three Jenkins test artifacts: comment 1345739, the `plan.txt` attachment and an appended "AI Implementation Plan" section in the description. The ticket belongs to Pawan Nayak and has not been told. Deleting them needs the owner's ok.
- Update the Confluence page https://gdncomm.atlassian.net/wiki/spaces/ASAT/pages/2531786951/ with the IMPLEMENTATION milestone and the setup lessons in the results note.
- Decide later whether to open PRs for the mirror branch and the agent-plugins branch. Nothing goes into agent-plugins#595.
- The file `docs/superpowers/plans/2026-12-18-blibli-ios-app-ticket-to-pr-rename.md` is untracked and not part of this work. It was left out of the commit.
