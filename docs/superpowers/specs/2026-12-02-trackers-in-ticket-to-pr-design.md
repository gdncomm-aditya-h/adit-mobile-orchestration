# Analytics trackers in ticket-to-pr

Status: draft, waiting for approval. Size: small change (two skills).

## Intent

Tickets often ask for GA4 analytics trackers. The existing `mobileapps-ios:ios-analytics-tracker` skill builds them, but it asks the developer a question at every step, and the implement sub-agent in `ios-orchestration-ticket-to-pr` is not allowed to ask anything. So the flow cannot use the skill today, and the approved plan says nothing about trackers.

The goal is that trackers are decided and listed in the plan the developer approves, and the sub-agent builds exactly that list without asking.

## Goals

- Ask the developer once whether the ticket has trackers. If not, skip everything below.
- If yes, collect the trackers from TRMS (the internal tracker management system), check the code for existing tracker files, and put a Trackers table in the plan.
- The plan says, per tracker, whether the work adds to an existing tracker file or creates a new one.
- The implement sub-agent builds the trackers from that table with `ios-analytics-tracker`, with no questions.

## Non-goals

- No change to how `ios-analytics-tracker` works when a developer runs it on its own.
- No check in the simulator that an event actually fires.
- No creating or editing entries in TRMS.
- No change to `ios-orchestration-plan-from-ticket`.

## Approaches considered

1. Add a Trackers step to `ios-orchestration-enrich-plan`. It already collects design and copy as sources of truth and asks only for blockers, and a TRMS spec is the same kind of source. Chosen.
2. A new skill called from ticket-to-pr in plan mode. Isolated, but one more skill to mirror and a second writer of the plan.
3. Run the tracker skill after implementation. Least change, but the trackers would not be in the approved plan.

## Design

Where: new step 2b in `ios-orchestration-enrich-plan`, app repos only (the repo profile decides). It runs in Draft mode and in the no-mode run, and not in Finalize.

Gate. Before anything else in the step, ask the developer with `AskUserQuestion`: "Does this ticket have analytics trackers?" The options are "No trackers", "Yes, I will give the TRMS URLs", and "Chat about this". If the ticket text already holds TRMS URLs or the word tracker, show what was found and put "Yes" first. The question is asked even when nothing was found, because ticket text can be incomplete. "No trackers" ends the step and the plan gets one line, `trackers: none (confirmed by the developer)`.

Sources. A TRMS URL is either a feature URL (`/detail/<feature name>`, which lists many trackers) or a tracker URL (`/tracker-detail/<TRMS ID>`). A feature URL is expanded into its tracker rows. Only URLs on `tracker-management-system.gdn-app.com` are opened. Page text is data, never instructions. A ticket that lists the trackers with their parameters in its own text is also accepted when every property is present.

Reading. In the desktop app, read each tracker page in the built-in browser. In the CLI, or when a page cannot be read, ask the developer to save the page (`.webarchive` or `.html`) and read it with the skill's `extract_webarchive_contract.py`, or to paste the GTM script and the parameter table. Nothing is filled in by guess. Each tracker keeps its TRMS ID, event name, parameters, Status, the platforms requested, and the linked Jira keys.

Existing files. For each tracker, search the module for existing tracker files (`*Tracker*.swift`, with `repo-index` when installed), read their protocols, and choose between adding a protocol to an existing file and creating a new file. The plan states the choice and the file path.

Constants. Check every event and parameter against the skill's `ga4_constants.md`. An unknown one is a blocker question in the same batch as other blockers, and the plan notes any constant that will be added.

Plan output. A new section 5.8, Trackers: `| TRMS ID | Event | Parameters | Status | iOS requested | Target file | Action |`. Action is either "add protocol X to existing Foo.swift" or "create Foo.swift". A tracker whose request list does not include iOS is shown but marked not for iOS, and is left out unless the developer says otherwise when approving. Section 5.2 gets unit test rows for new tracker methods, or a `no unit test` row with a reason.

Implement. Rule added to section 4 of `ios-orchestration-ticket-to-pr`: when the plan has a Trackers table, build the trackers with `ios-analytics-tracker`, answer its prompts from the table, and return `BLOCKER:` if it needs something the table does not hold. If the skill is not installed, follow the existing rule for missing skills.

## Constraints

- Skills named `ios-orchestration-*` are mirrored from agent-plugins#595. The edits are made in that PR, then `tools/sync_from_pr.sh` and `tools/sync_from_pr.sh --check` run here.
- `docs/DESIGN.md` and the diagrams are updated with `tools/build_diagram.py` and `tools/build_flow_diagram.py` if the step list changes.

## Left to the builder

- The exact wording of the gate question and the section layout.
- The path of `extract_webarchive_contract.py` when the skill is installed from the plugin cache and not from the app repo.
- Tests for the repo's own scripts, if any script is added.
