import importlib.util
import os
import shutil
import stat
import tempfile
import unittest
from pathlib import Path

from gitfixture import SCRIPTS, env, git, make_repo

spec = importlib.util.spec_from_file_location("lint_new", SCRIPTS / "lint_new.py")
ln = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ln)

# A stand-in for swiftlint: every line containing BAD is a violation.
STUB = '''#!/usr/bin/env python3
import json, os, sys
a = sys.argv[sys.argv.index("lint") + 1:]
files, i = [], 0
while i < len(a):
    if a[i] in ("--config", "--reporter"):
        i += 2
    elif a[i].startswith("--"):
        i += 1
    else:
        files.append(a[i]); i += 1
found = []
for f in files:
    for n, line in enumerate(open(f), 1):
        if "BAD" in line:
            found.append({"file": os.path.abspath(f), "line": n, "rule_id": "bad", "reason": line.strip()})
print(json.dumps(found))
sys.exit(2 if found else 0)
'''


class LintNewTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.repo = make_repo(root, "app", files={
            "App/.swiftlint.yml": "rules: []\n",
            "App/Old.swift": "let a = 1 // BAD old\nlet b = 2\n",
            "App/Gone.swift": "let g = 1 // BAD gone\n",
        })
        self.stub = root / "swiftlint"
        self.stub.write_text(STUB)
        self.stub.chmod(self.stub.stat().st_mode | stat.S_IEXEC)
        self.e = env(root)

    def tearDown(self):
        self.tmp.cleanup()

    def check(self, **kw):
        return ln.new_violations(str(self.repo), "develop", str(self.stub), "App/.swiftlint.yml", **kw)

    def test_an_old_violation_in_a_changed_file_is_ignored_and_a_new_one_is_reported(self):
        (self.repo / "App/Old.swift").write_text("let a = 1 // BAD old\nlet b = 2\nlet c = 3 // BAD new\n")
        got = self.check()
        self.assertEqual([(v["file"], v["reason"]) for v in got], [("App/Old.swift", "let c = 3 // BAD new")])

    def test_every_violation_in_a_new_file_is_new(self):
        (self.repo / "App/Fresh.swift").write_text("let x = 1 // BAD one\nlet y = 2 // BAD two\n")
        self.assertEqual(len(self.check()), 2)

    def test_a_deleted_file_is_not_linted(self):
        (self.repo / "App/Gone.swift").unlink()
        self.assertEqual(self.check(), [])

    def test_nothing_changed_means_nothing_to_report(self):
        self.assertEqual(self.check(), [])

    def test_numbers_in_a_message_do_not_make_an_old_violation_new(self):
        (self.repo / "App/Old.swift").write_text("let a = 1 // BAD old 520 lines\n")
        git(self.repo, "add", "-A", e=self.e)
        git(self.repo, "commit", "-q", "-m", "long", e=self.e)
        git(self.repo, "push", "-q", e=self.e)
        (self.repo / "App/Old.swift").write_text("let a = 1 // BAD old 530 lines\n")
        self.assertEqual(self.check(), [])

    def test_swiftlint_failing_with_no_output_is_an_error_not_a_pass(self):
        (self.repo / "App/Old.swift").write_text("let a = 1\n")
        self.stub.write_text("#!/bin/sh\necho 'boom' >&2\nexit 1\n")
        with self.assertRaises(RuntimeError):
            self.check()

    def test_a_relative_swiftlint_path_is_found_from_the_caller_cwd_and_from_the_config_folder(self):
        (self.repo / "App/Old.swift").write_text("let a = 1 // BAD old\nlet c = 3 // BAD new\n")
        tools = self.repo / "tools"
        tools.mkdir()
        shutil.copy(self.stub, tools / "swiftlint")
        (tools / "swiftlint").chmod(0o755)
        old_cwd = os.getcwd()
        try:
            for cwd, rel in ((self.repo, "tools/swiftlint"), (self.repo / "App", "../tools/swiftlint"),
                             (self.repo.parent, "../tools/swiftlint")):  # last one: only the config folder (App) finds it
                os.chdir(cwd)
                got = ln.new_violations(str(self.repo), "develop", rel, "App/.swiftlint.yml")
                self.assertEqual([v["reason"] for v in got], ["let c = 3 // BAD new"], rel)
        finally:
            os.chdir(old_cwd)
        with self.assertRaises(RuntimeError):
            ln.new_violations(str(self.repo), "develop", "../nope/swiftlint", "App/.swiftlint.yml")

    def test_a_missing_config_is_an_error(self):
        (self.repo / "App/Old.swift").write_text("let a = 1\n")
        with self.assertRaises(RuntimeError):
            ln.new_violations(str(self.repo), "develop", str(self.stub), "App/missing.yml")


@unittest.skipUnless(os.environ.get("SWIFTLINT_BIN"), "set SWIFTLINT_BIN to run against the real SwiftLint")
class RealSwiftLintTest(unittest.TestCase):
    def test_trailing_whitespace_added_to_a_file_that_already_had_some(self):
        with tempfile.TemporaryDirectory() as d:
            repo = make_repo(d, "app", files={"App/.swiftlint.yml": "only_rules:\n  - trailing_whitespace\n",
                                              "App/A.swift": "let a = 1   \nlet b = 2\n"})
            (repo / "App/A.swift").write_text("let a = 1   \nlet b = 2\nlet c = 3   \n")
            got = ln.new_violations(str(repo), "develop", os.environ["SWIFTLINT_BIN"], "App/.swiftlint.yml")
            self.assertEqual([(v["file"], v["rule"], v["line"]) for v in got], [("App/A.swift", "trailing_whitespace", 3)])


if __name__ == "__main__":
    unittest.main()
