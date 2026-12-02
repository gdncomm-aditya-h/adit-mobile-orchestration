import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

from gitfixture import SCRIPTS

spec = importlib.util.spec_from_file_location("module_gate", SCRIPTS / "module_gate.py")
mg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mg)

ROOT = "/repo"
SRC = "App/App"

# Shapes copied from real `xcresulttool get test-results tests` and `xccov view --report --json` output (Xcode 26).
TESTS_DOC = {"testNodes": [{"nodeType": "Test Plan", "name": "Lib", "result": "Failed", "children": [
    {"nodeType": "Unit test bundle", "name": "LibTests", "result": "Failed", "children": [
        {"nodeType": "Test Suite", "name": "PayTests", "result": "Failed", "children": [
            {"nodeType": "Test Case", "name": "testA()", "result": "Passed", "nodeIdentifier": "PayTests/testA()"},
            {"nodeType": "Test Case", "name": "testFail()", "result": "Failed", "nodeIdentifier": "PayTests/testFail()",
             "children": [{"nodeType": "Failure Message", "name": "x"}]},
            {"nodeType": "Test Case", "name": "testSkip()", "result": "Skipped", "nodeIdentifier": "PayTests/testSkip()"},
        ]}]}]}]}


def cov_file(rel, covered, executable):
    return {"path": f"{ROOT}/{rel}", "coveredLines": covered, "executableLines": executable}


REPORT = {"targets": [
    {"name": "App", "files": [cov_file("App/App/Payment/Pay.swift", 2, 3), cov_file("App/App/Cart/Cart.swift", 1, 4),
                              cov_file("App/App/Payment/PayView.swift", 0, 10), cov_file("Other/Lib.swift", 5, 5)]},
    {"name": "AppTests", "files": [cov_file("App/App/Payment/Pay.swift", 2, 3),
                                   cov_file("App/AppTests/PayTests.swift", 6, 6)]},
]}


def snap(modules, passed=(), failed=()):
    return {"modules": {m: {"covered": c, "executable": e} for m, (c, e) in modules.items()},
            "tests": {"passed": list(passed), "failed": list(failed)}, "scope": sorted(modules)}


class ModulesTest(unittest.TestCase):
    def test_first_folder_under_source_root_and_skips(self):
        paths = ["App/App/Payment/A.swift", "App/App/Payment/Sub/B.swift", "App/App/Cart/C.swift",
                 "App/App/Root.swift", "App/AppTests/Payment/ATests.swift", "App/App/Pods/X/y.swift",
                 "README.md", "Other/Lib.swift"]
        self.assertEqual(mg.modules_from_paths(paths, SRC), ["Cart", "Payment"])


class ParseTestsTest(unittest.TestCase):
    def test_ids_carry_the_bundle_and_skipped_is_ignored(self):
        res = mg.parse_tests(TESTS_DOC)
        self.assertEqual(res["passed"], ["LibTests/PayTests/testA()"])
        self.assertEqual(res["failed"], ["LibTests/PayTests/testFail()"])


class CoverageTest(unittest.TestCase):
    def test_a_file_in_two_targets_counts_once_and_other_folders_are_ignored(self):
        got = mg.coverage_by_module(REPORT, ROOT, SRC, ["Payment", "Cart"])
        self.assertEqual(got["Payment"], {"covered": 2, "executable": 13})
        self.assertEqual(got["Cart"], {"covered": 1, "executable": 4})

    def test_a_symlinked_root_still_matches(self):
        with tempfile.TemporaryDirectory() as d:
            real = Path(d) / "real"
            real.mkdir()
            link = Path(d) / "link"
            link.symlink_to(real)
            report = {"targets": [{"files": [{"path": f"{link}/App/App/Payment/Pay.swift",
                                              "coveredLines": 1, "executableLines": 2}]}]}
            got = mg.coverage_by_module(report, str(real), SRC, ["Payment"])
            self.assertEqual(got["Payment"], {"covered": 1, "executable": 2})

    def test_the_business_filter_hides_files(self):
        exclude = lambda rel: "view" if rel.endswith("View.swift") else None
        got = mg.coverage_by_module(REPORT, ROOT, SRC, ["Payment"], exclude)
        self.assertEqual(got["Payment"], {"covered": 2, "executable": 3})


class CompareTest(unittest.TestCase):
    def test_drop_beyond_tolerance_fails_and_inside_it_passes(self):
        before = snap({"Payment": (80, 100)})
        r = mg.compare(before, snap({"Payment": (79, 100)}))  # -1.0 point
        self.assertEqual(r["drops"], [{"module": "Payment", "before": 80.0, "after": 79.0}])
        self.assertFalse(mg.compare(before, snap({"Payment": (799, 1000)}))["drops"])  # -0.1 point is within 0.1

    def test_new_failures_pre_existing_and_a_new_test_that_fails(self):
        before = snap({}, passed=["a"], failed=["old"])
        after = snap({}, failed=["a", "old", "brand-new"])
        r = mg.compare(before, after)
        self.assertEqual(r["newFailures"], ["a", "brand-new"])
        self.assertEqual(r["preExisting"], ["old"])

    def test_flaky_tests_are_not_failures(self):
        r = mg.compare(snap({}, passed=["a"]), snap({}, failed=["a"]), flaky=["a"])
        self.assertEqual(r["newFailures"], [])
        self.assertEqual(r["flaky"], ["a"])

    def test_unknown_failures_do_not_block_when_a_module_has_no_baseline(self):
        before = snap({"Payment": (8, 10)}, passed=["a"])
        after = snap({"Payment": (8, 10), "Cart": (1, 2)}, passed=[], failed=["a", "stranger"])
        r = mg.compare(before, after)
        self.assertEqual(r["newFailures"], ["a"])
        self.assertEqual(r["unknownFailures"], ["stranger"])

    def test_the_after_run_must_cover_the_baseline_scope(self):
        with self.assertRaises(ValueError):
            mg.compare(snap({"Payment": (8, 10), "Cart": (1, 2)}), snap({"Payment": (8, 10)}))

    def test_a_module_with_no_executable_lines_after_is_an_error(self):
        with self.assertRaises(ValueError):
            mg.compare(snap({"Payment": (8, 10)}), snap({"Payment": (0, 0)}))

    def test_module_without_baseline(self):
        before = snap({"Cart": (0, 0)})
        before["scope"] = []
        r = mg.compare(before, snap({"Payment": (1, 2), "Cart": (1, 2)}))
        self.assertEqual(r["noBaseline"], ["Cart", "Payment"])
        self.assertFalse(r["drops"])


class CliTest(unittest.TestCase):
    def run_compare(self, before, after):
        with tempfile.TemporaryDirectory() as d:
            b, a = Path(d) / "b.json", Path(d) / "a.json"
            b.write_text(json.dumps(before))
            a.write_text(json.dumps(after))
            return mg.main(["compare", "--before", str(b), "--after", str(a)])

    def test_exit_codes(self):
        ok = snap({"Payment": (8, 10)}, passed=["a"])
        self.assertEqual(self.run_compare(ok, ok), 0)
        self.assertEqual(self.run_compare(ok, snap({"Payment": (5, 10)}, passed=["a"])), 1)
        self.assertEqual(self.run_compare(ok, snap({"Payment": (8, 10)}, failed=["a"])), 1)

    def test_a_missing_baseline_file_is_an_error(self):
        self.assertEqual(mg.main(["compare", "--before", "/nonexistent.json", "--after", "/nonexistent.json"]), 2)


if __name__ == "__main__":
    unittest.main()
