# Click test mock guardrail implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let the agent mock unreachable click-test states (server error, flag, data population) with guardrails, instead of recording `needs manual run`.

**Architecture:** Skill text changes only. verify-ticket owns the mock policy and the revert check. enrich-plan declares mocks per row. testforge-verify and ticket-to-pr point at the policy and report mocked cases. No script change: `ticket_gate.py mark-verified` already refuses when the changed files differ from the audited ones, which backstops a leaked patch.

**Tech Stack:** Markdown skills, `git`, `python3 -m unittest`, `tools/sync_from_pr.sh`.

**Spec:** `docs/superpowers/specs/2026-12-10-click-test-mock-guardrail-design.md`

## Global Constraints

- Edit only in the agent-plugins checkout, branch `adit/orchestration/mobile-ios-orchestration` (agent-plugins#595), under `plugins/mobileapps/ios/skills/`. Never edit `skills/ios-orchestration-*` in this repo.
- Plain sentences. No em dashes, no bold labels on list items, sentence-case headings.
- A mocked pass is written exactly `pass (mocked: <what>)`. Never plain `pass`.
- `api` and `tracker` rows are never mocked.
- Patch files live in `~/.claude/ios-ticket-flow/mocks/<KEY>/`.
- When a mock cannot be set up, fall back to `needs manual run: <reason>`.

## Review Focus

- A mock patch fails to apply: case becomes `needs manual run`, worktree untouched.
- The agent crashes between apply and revert: the next verify run must detect a dirty worktree against the recorded pre-mock state and stop with `BLOCKER:`.
- A mocked case fails: the fail stands, the revert still runs.
- An untracked file created by a mock: revert check must cover `git status --porcelain`, not only `git diff`.
- A row mocked for data population that is really an `api` or `tracker` row: must be refused.

---

### Task 1: Mock policy in verify-ticket

**Files:**
- Modify: `plugins/mobileapps/ios/skills/ios-orchestration-verify-ticket/SKILL.md` (section 4 step 4, new "Mocks" subsection after "Login", section 6)

**Interfaces:**
- Produces: the status string `pass (mocked: <what>)`, the pre-mock record file `~/.claude/ios-ticket-flow/mocks/<KEY>/pre.txt`, and the rule names used by Tasks 2 to 4: "mock policy" and "revert check".

- [ ] **Step 1: Replace section 4 step 4** with: a state that cannot be reached is mocked per "Mocks" below. Only when the mock cannot be set up is it `needs manual run: <reason>`.
- [ ] **Step 2: Add a "Mocks" subsection** covering:
  - Policy by state: server error uses the network mock (NetworkLens). Data population uses the network mock when the data comes from a response, else a temporary patch, and only for rendering and layout cases. Flag and local state use a temporary patch. `api` and `tracker` rows are refused: real path or `needs manual run`.
  - Before the first mock, write `git diff | shasum` and `git status --porcelain` to `pre.txt`. Save each temporary patch as `<case-id>.patch` in the same folder, apply with `git apply`, rebuild, drive the case, reverse with `git apply -R`.
  - Revert check: after each case, and before `mark-verified`, the recorded diff hash and `git status --porcelain` must match `pre.txt`. A mismatch is `BLOCKER:` with the differing paths. A leftover `pre.txt` at the start of a run means a prior crash: run the same check first.
  - Record the result as `pass (mocked: <what>)`. A fail stays `fail`.
- [ ] **Step 3: In section 6**, add `pass (mocked)` to the status list and say it counts as verified but is copied to the caller as a separate list.
- [ ] **Step 4: Verify.** Run `grep -c "pass (mocked" plugins/mobileapps/ios/skills/ios-orchestration-verify-ticket/SKILL.md`. Expected: 3 or more.
- [ ] **Step 5: Commit** in agent-plugins: `feat: click test mock guardrail in verify-ticket`.

### Task 2: Mock note in enrich-plan rows

**Files:**
- Modify: `plugins/mobileapps/ios/skills/ios-orchestration-enrich-plan/SKILL.md` (5.3 row format, line 54; testcases file step, line 66)

**Interfaces:**
- Consumes: the "mock policy" from Task 1.

- [ ] **Step 1: Add a `Mock` column** to the 5.3 table: `-` for none, else `net: <what>` or `patch: <what>`. State that `api` and `tracker` rows always have `-` and that precondition gaps (for example only one voucher exists) go here, not into `needs manual run`.
- [ ] **Step 2: Say the reviewer pass (step on line 62)** also checks that no `api` or `tracker` row has a mock.
- [ ] **Step 3: Verify.** `grep -n "Mock" plugins/mobileapps/ios/skills/ios-orchestration-enrich-plan/SKILL.md` shows the column and the reviewer question.
- [ ] **Step 4: Commit:** `feat: mock note in click test plan rows`.

### Task 3: testforge-verify fallback

**Files:**
- Modify: `plugins/mobileapps/ios/skills/ios-orchestration-testforge-verify/SKILL.md` (line 57 and the result lines near 68)

**Interfaces:**
- Consumes: "mock policy" from Task 1.

- [ ] **Step 1: Change line 57**: a case that cannot be reached is returned as `unavailable: <reason>` with the state it needs, so verify-ticket can mock it. TestForge itself does not mock.
- [ ] **Step 2: Verify.** `grep -n "mock" plugins/mobileapps/ios/skills/ios-orchestration-testforge-verify/SKILL.md` shows the new sentence.
- [ ] **Step 3: Commit:** `feat: testforge-verify hands unreachable states to mock policy`.

### Task 4: Report mocked cases in ticket-to-pr

**Files:**
- Modify: `plugins/mobileapps/ios/skills/ios-orchestration-ticket-to-pr/SKILL.md` (line 16, PR body at line 74, Jira comment at line 75, blockers at line 94)

**Interfaces:**
- Consumes: the `pass (mocked: <what>)` list returned by verify-ticket.

- [ ] **Step 1: Line 16**: in `cli` mode mocks need the simulator, so the cases stay `needs manual run`.
- [ ] **Step 2: Lines 74 and 75**: the PR body and the Jira evidence comment each get a "Mocked click tests" list, one line per case, omitted when none.
- [ ] **Step 3: Line 94**: a revert check mismatch from verify-ticket is a blocker.
- [ ] **Step 4: Verify.** `grep -n "Mocked click tests" plugins/mobileapps/ios/skills/ios-orchestration-ticket-to-pr/SKILL.md` returns 2 lines.
- [ ] **Step 5: Commit:** `feat: list mocked click tests in PR and Jira comment`.

### Task 5: Sync into this repo and check

**Files:**
- Modify (by sync): `skills/ios-orchestration-verify-ticket/SKILL.md`, `skills/ios-orchestration-enrich-plan/SKILL.md`, `skills/ios-orchestration-testforge-verify/SKILL.md`, `skills/ios-orchestration-ticket-to-pr/SKILL.md`
- Modify: `tools/build_diagram.py` only if a skill was added, renamed or removed (none expected)

- [ ] **Step 1: Sync.** `SRC_DIR=<agent-plugins checkout> tools/sync_from_pr.sh`, then `tools/sync_from_pr.sh --check`. Expected: exit 0.
- [ ] **Step 2: Run tests.** `python3 -m unittest discover -s scripts/tests` and `python3 -m unittest discover -s tests`. Expected: pass.
- [ ] **Step 3: Dry run on a real ticket** in app mode with one case that needs a server error and one that needs a flag. Expected: both end `pass (mocked: ...)`, `git status --porcelain` is clean of mock changes, `mark-verified` succeeds, and the PR body lists both. Also check one `api` row asked to mock is refused.
- [ ] **Step 4: Commit** the sync in this repo: `feat: sync click test mock guardrail from agent-plugins#595`.

## Self-review notes

- Spec coverage: policy by state (Task 1), plan visibility (Task 2), TestForge fallback (Task 3), PR and Jira reporting (Task 4), sync (Task 5). The spec's "diff check location" open point is settled as skill text, because `mark-verified` already blocks a leaked patch.
- Open: whether NetworkLens can return an error response or a padded list is still unchecked. Task 1 step 2 must confirm this first; if it cannot, data and server-error cases use temporary patches instead.
