# Verify gates: regression, module coverage baseline, new lint violations

Status: proposal, waiting for approval. Nothing in this plan has been implemented.

Goal: the verify step blocks a ticket when it breaks an existing test in a touched module, lowers the coverage of a touched module, or adds a SwiftLint violation.

## What exists today

All three live in `ios-orchestration-verify-ticket` (app repos).

- Unit tests run only the suites named in plan row 5.2. Nothing derives the touched modules from the diff.
- Coverage is `changed_coverage.py`: at least 90% of the lines the change added. There is no baseline and no module-level check.
- Lint runs SwiftLint on the changed Swift files with the repo config. It cannot tell a new violation from an old one in the same file.
- `run-tests` already keeps the last run per scope and shows the coverage change against it, but it keeps one run only, so it cannot serve as a baseline by itself.

## Design

Module. The first folder under the app source root, for example `Payment` or `CustomerExperience`. `run-tests -f <folder>` already takes it. Package repos keep their package scheme and report coverage as `n/a: package repo`, as today.

Regression. After the change, run the unit tests of every touched module (modules come from the diff). A test that failed before the change is `pre-existing` and listed. A test that passed before and fails now is a failure. A new failure is re-run once alone: if it passes it is recorded as `flaky`, not a failure.

Coverage. The same run gives per-module coverage. It must not be lower than the baseline for that module, with a tolerance of 0.1 percentage points for rounding. The baseline is captured once, before implementation: right after the worktree is acquired, run the tests of the modules named in the plan's files table on the unchanged code and save the result under `~/.claude/ios-ticket-flow/baselines/<KEY>.json`. A touched module with no baseline (the diff went beyond the plan) is recorded as `no baseline: <module>`. It is not a failure, but it is listed.

Lint. Lazy, so no pre-capture is needed. At verify time, lint the base-commit versions of the changed files and the working files, and report what the working files have beyond the old ones, matched by file, rule and message with counts. SwiftLint's own `--baseline` was tried and dropped: it keys on absolute paths, so a baseline from a copy of the old files never matches (found while building it, checked against SwiftLint 0.63.2). New files have no old content, so every violation in them is new.

Run scope. Module coverage depends on which suites ran, so the verify run covers the baseline's modules plus the touched ones, `run-tests` gets one `-f` per module, and a module with no test suites is dropped and noted. `compare` exits 2 when the after run does not cover the baseline's modules. A failing test the baseline never saw counts as a new failure, except when some module has no baseline: then it is listed only.

Gate. All three are hard: a failure leaves the ticket not verified, with the existing 2 fix rounds, then a written override reason from the engineer.

Public skills and best practice. Install nothing. The useful practices are already in this design: a SwiftLint baseline for new-violations-only, and changed-line coverage (exists). No public skill enforces a coverage gate. Third-party skills are read for ideas only.

## Decisions for you

1. Baseline source. Recommended: a fresh run on the clean worktree before implementation (accurate, costs one extra module test run per ticket). Alternative: the last `run-tests` history run (free, can be stale or missing).
2. Coverage tolerance. Recommended 0.1 percentage points. Set 0 for strict.
3. Module definition. Recommended: first folder under the app source root.
4. Failure policy. Recommended: hard gate for all three, as written above.

## Tasks

All scripts and skills are edited in agent-plugins (`plugins/mobileapps/ios/`, PR 595), then mirrored here with `tools/sync_from_pr.sh`.

### Task 1: module_gate.py

Files: create `scripts/module_gate.py`, `scripts/tests/test_module_gate.py`.

Interfaces:
- `modules_from_paths(paths: list[str], source_root: str) -> list[str]`: first folder under `source_root`, sorted, unique, skipping test folders, `Pods/` and `SwiftPackages/`.
- `snapshot(xcresult: str, repo: str, source_root: str, modules: list[str]) -> dict`: `{"modules": {name: {"covered": int, "executable": int}}, "tests": {"passed": [str], "failed": [str]}}`. Coverage comes from `xccov view --archive` per file, aggregated by module, with the same file filter `changed_coverage.py` already loads.
- `compare(before: dict, after: dict, tolerance: float = 0.1) -> dict`: `{"newFailures": [str], "preExisting": [str], "drops": [{"module", "before", "after"}], "noBaseline": [str]}`.
- CLI: `modules --base <ref>`, `snapshot --xcresult <p> --modules A,B --out <file>`, `compare --before <file> --after <file>`. Exit 0 pass, 1 gate fails, 2 error, like `changed_coverage.py`.

Steps:
- [ ] Tests first, with fixtures built at test time: paths to modules, a drop of 0.2 fails and a drop of 0.05 passes, a test failing before and after is `preExisting`, a module missing from `before` is `noBaseline`. Run `python3 -m unittest scripts/tests/test_module_gate.py`, expect failures.
- [ ] Implement until they pass. The `xcresulttool` JSON shape is checked against a real bundle from `build/test-coverage/result.xcresult` first, and any difference is noted in the file's docstring.
- [ ] Run the full `python3 -m unittest discover -s scripts/tests`.

### Task 2: lint_new.py

Files: create `scripts/lint_new.py`, `scripts/tests/test_lint_new.py`.

Interface: `new_violations(repo: str, base: str, swiftlint: str, config: str, files: list[str] | None = None) -> list[dict]` with `file`, `rule`, `reason`. CLI exit 0 none, 1 some, 2 error.

Steps:
- [ ] Tests first, using `scripts/tests/gitfixture.py` and a stub `swiftlint` shell script: an old violation in a changed file is ignored, a new one is reported, every violation in a new file is reported, a missing config exits 2.
- [x] Implemented as a reporter diff (see Design, Lint), and checked once against the real SwiftLint 0.63.2 with `SWIFTLINT_BIN`.
- [ ] Run the full script tests.

### Task 3: skill changes

Files: `skills/ios-orchestration-ticket-to-pr/SKILL.md` (section 3, new step after `mark-active`), `skills/ios-orchestration-verify-ticket/SKILL.md` (section 2.1 lint, section 3 new items for regression and module coverage, section 6 table rows `regression` and `module coverage`).

- [ ] ticket-to-pr: after `mark-active` and before implement, app repos run the tests of the plan's modules with `run-tests -f`, then `module_gate.py snapshot` into the baselines folder. A failed baseline run is `no baseline: <reason>`, never a blocker.
- [ ] verify-ticket: lint uses `lint_new.py`. After the unit run, `module_gate.py modules --base`, run those modules, `snapshot`, `compare` against the saved baseline, apply the flaky re-run, and fail on `newFailures` or `drops`. The result table gets the two new rows.
- [ ] Verify by reading the two skills for the three outcomes (pass, fail, no baseline) and by `grep` for the script names.

### Task 4: mirror, docs, check

- [ ] `tools/sync_from_pr.sh`, then `--check`.
- [ ] Update the README rows, `docs/ticket-flow.md` (verify section and the "recorded but not blocking" list), and run `tools/build_diagram.py` and `tools/build_flow_diagram.py`.
- [ ] Run both unit test suites.
- [ ] Dry run: in a BlibliIOSApp slot, make a change that lowers a module's coverage and one that adds a lint violation, and confirm verify fails on each. Undo them.

### Task 5: practices note

- [x] Add a short section to `docs/ticket-flow.md` saying which practices were adopted (the new-violations-only idea of a SwiftLint baseline, changed-line and module coverage) and that no public skill was installed, with the reason.

## Risks

- The baseline run adds one module test run before implementation. On a large module that can take several minutes.
- Flaky tests: handled by one re-run, and a flaky pass is listed, not hidden.
- `xcresulttool` output changes between Xcode versions, so Task 1 starts by checking it against a real bundle.
- A module with no unit tests has no baseline signal. It is recorded as `no baseline` and does not block.
