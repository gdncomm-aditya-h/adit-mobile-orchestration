import json
import os
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

from gitfixture import SCRIPTS

WATCH = str(SCRIPTS / "pr_watch.sh")
FAKE_GH = """#!/bin/sh
d="$FAKE_DIR"
case "$1 $2" in
  "pr view") [ -f "$d/fail" ] && exit 1
    n=$(cat "$d/n" 2>/dev/null || echo 0); echo $((n + 1)) > "$d/n"
    if [ "$n" -gt 0 ] && [ -f "$d/view2.json" ]; then cat "$d/view2.json"; else cat "$d/view.json"; fi ;;
  "api graphql") cat "$d/threads.json" ;;
  "repo view") echo o/r ;;
  "api user") [ -f "$d/nouser" ] && exit 1; echo me ;;
esac
"""


def view(state="OPEN", draft=False, mergeable="MERGEABLE", merge_state="CLEAN", checks=(), comments=(), reviews=(),
         decision=""):
    return {"state": state, "isDraft": draft, "mergeable": mergeable, "mergeStateStatus": merge_state,
            "statusCheckRollup": list(checks), "comments": list(comments), "reviews": list(reviews),
            "reviewDecision": decision}


def comment(author, at):
    return {"author": {"login": author}, "createdAt": at}


def review(author, state, at):
    return {"author": {"login": author}, "state": state, "submittedAt": at}


SINCE = ("--since", "2026-01-01T00:00:00Z")


def threads(*resolved, last="reviewer", at="2026-06-01T00:00:00Z"):
    return {"data": {"repository": {"pullRequest": {"reviewThreads": {"nodes": [
        {"isResolved": r, "isOutdated": False, "comments": {"nodes": [{"createdAt": at, "author": {"login": last}}]}}
        for r in resolved]}}}}}


@unittest.skipUnless(shutil.which("jq"), "jq is required by pr_watch.sh")
class PrWatchTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        gh = self.dir / "gh"
        gh.write_text(FAKE_GH)
        gh.chmod(gh.stat().st_mode | stat.S_IXUSR)
        self.set(view(), threads())

    def tearDown(self):
        self.tmp.cleanup()

    def set(self, v, t):
        (self.dir / "view.json").write_text(json.dumps(v))
        (self.dir / "threads.json").write_text(json.dumps(t))

    def run_watch(self, *args, timeout="0"):
        env = dict(os.environ, PATH=f"{self.dir}:{os.environ['PATH']}", FAKE_DIR=str(self.dir))
        r = subprocess.run(["bash", WATCH, *args, "--interval", "1", "--timeout", timeout],
                           capture_output=True, text=True, env=env, timeout=30)
        return r.returncode, json.loads(r.stdout.strip().splitlines()[-1])

    def event(self, v, t=None):
        self.set(v, t or threads())
        return self.run_watch("12", "--repo", "o/r")[1]["event"]

    def since_watch(self, v):
        self.set(v, threads())
        return self.run_watch("12", "--repo", "o/r", *SINCE)[1]

    def test_new_pr_comment_by_other_fires(self):
        out = self.since_watch(view(comments=[comment("reviewer", "2026-06-01T00:00:00Z")]))
        self.assertEqual((out["event"], out["detail"]), ("comments", "1 new PR comment(s)"))

    def test_old_pr_comment_ignored(self):
        self.assertEqual(self.since_watch(view(comments=[comment("reviewer", "2025-06-01T00:00:00Z")]))["event"],
                         "timeout")

    def test_own_pr_comment_ignored(self):
        self.assertEqual(self.since_watch(view(comments=[comment("me", "2026-06-01T00:00:00Z")]))["event"], "timeout")

    def test_changes_requested_fires(self):
        out = self.since_watch(view(reviews=[review("reviewer", "CHANGES_REQUESTED", "2026-06-01T00:00:00Z")]))
        self.assertEqual((out["event"], out["detail"]), ("comments", "changes requested by reviewer"))

    def test_bad_since_is_error(self):
        self.set(view(), threads())
        code, out = self.run_watch("12", "--repo", "o/r", "--since", "yesterday")
        self.assertEqual((code, out["event"]), (1, "error"))
        self.assertIn("--since", out["detail"])

    def test_approved_after_start_fires(self):
        self.set(view(), threads())
        (self.dir / "view2.json").write_text(json.dumps(view(decision="APPROVED")))
        code, out = self.run_watch("12", "--repo", "o/r", *SINCE, timeout="10")
        self.assertEqual((code, out["event"], out["detail"]), (0, "approved", "approved by review"))

    def test_already_approved_does_not_fire(self):
        self.assertEqual(self.since_watch(view(decision="APPROVED"))["event"], "timeout")

    def test_from_ready_silent_on_draft(self):
        v = view(draft=True, mergeable="CONFLICTING", merge_state="DIRTY",
                 reviews=[review("reviewer", "CHANGES_REQUESTED", "2026-06-01T00:00:00Z")])
        self.set(v, threads())
        self.assertEqual(self.run_watch("12", "--repo", "o/r", *SINCE, "--from", "ready")[1]["event"], "timeout")

    def test_from_draft_fires_on_draft(self):
        self.assertEqual(self.since_watch(view(draft=True, mergeable="CONFLICTING", merge_state="DIRTY"))["event"],
                         "dirty")

    def test_from_ready_merged_still_fires(self):
        self.set(view("MERGED", draft=True), threads())
        self.assertEqual(self.run_watch("12", "--repo", "o/r", "--from", "ready")[1]["event"], "merged")

    def test_from_ready_reports_ready_when_draft_ends(self):
        self.set(view(draft=True), threads())
        (self.dir / "view2.json").write_text(json.dumps(view(draft=False)))
        out = self.run_watch("12", "--repo", "o/r", "--from", "ready", timeout="10")[1]
        self.assertEqual(out["event"], "ready")

    def test_bad_from_is_error(self):
        self.set(view(), threads())
        code, out = self.run_watch("12", "--repo", "o/r", "--from", "later")
        self.assertEqual((code, out["event"]), (1, "error"))
        self.assertIn("--from", out["detail"])

    def test_terminal_states(self):
        self.assertEqual(self.event(view("MERGED")), "merged")
        self.assertEqual(self.event(view("CLOSED")), "closed")

    def test_conflicts_are_dirty(self):
        self.assertEqual(self.event(view(mergeable="CONFLICTING", merge_state="DIRTY")), "dirty")

    def test_failed_check_lists_names(self):
        checks = [{"name": "build", "conclusion": "FAILURE"}, {"name": "lint", "conclusion": "SUCCESS"},
                  {"context": "ci/legacy", "state": "ERROR"}]
        self.set(view(checks=checks), threads())
        code, out = self.run_watch("12", "--repo", "o/r")
        self.assertEqual((code, out["event"], out["detail"]), (0, "ci_fail", "build, ci/legacy"))

    def test_pending_and_green_checks_do_not_fire(self):
        checks = [{"name": "build", "conclusion": ""}, {"name": "lint", "conclusion": "SUCCESS"}]
        self.assertEqual(self.event(view(checks=checks)), "timeout")

    def test_unresolved_threads_only(self):
        self.assertEqual(self.event(view(), threads(True, False, False)), "comments")
        self.assertEqual(self.event(view(), threads(True, True)), "timeout")

    def test_a_thread_whose_last_comment_is_yours_does_not_wake_the_agent(self):
        # reply-pr-comments leaves pushback threads open; the restarted watcher must not fire on them again.
        self.assertEqual(self.event(view(), threads(False, last="me")), "timeout")
        self.assertEqual(self.event(view(), threads(False, last="reviewer")), "comments")

    def test_an_old_unresolved_thread_does_not_fire_after_a_later_since(self):
        # a restart with --since after a thread the agent skipped must not wake the agent every poll
        self.set(view(), threads(False, at="2025-06-01T00:00:00Z"))
        self.assertEqual(self.run_watch("12", "--repo", "o/r", *SINCE)[1]["event"], "timeout")
        self.set(view(), threads(False, at="2026-06-01T00:00:00Z"))
        self.assertEqual(self.run_watch("12", "--repo", "o/r", *SINCE)[1]["event"], "comments")

    def test_an_unknown_login_is_an_error_not_a_wake_up_on_your_own_threads(self):
        (self.dir / "nouser").write_text("")
        self.set(view(), threads(False, last="me"))
        code, out = self.run_watch("12", "--repo", "o/r")
        self.assertEqual((code, out["event"]), (1, "error"))
        self.assertIn("gh api user", out["detail"])

    def test_ready_fires_only_after_it_was_draft(self):
        # A single poll sees one state, so a PR that is already ready was never a draft: no `ready` event.
        self.assertEqual(self.event(view(draft=False)), "timeout")

    def test_url_argument_and_error_exit(self):
        self.set(view("MERGED"), threads())
        code, out = self.run_watch("https://github.com/o/r/pull/12")
        self.assertEqual((code, out["event"], out["pr"], out["repo"]), (0, "merged", 12, "o/r"))
        (self.dir / "fail").write_text("")
        code, out = self.run_watch("12", "--repo", "o/r", timeout="60")
        self.assertEqual((code, out["event"]), (1, "error"))
        self.assertEqual(self.run_watch("not-a-pr")[0], 1)


if __name__ == "__main__":
    unittest.main()
