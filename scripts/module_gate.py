#!/usr/bin/env python3
"""Regression and module-coverage gate of the verify step: touched modules, a baseline snapshot, a comparison.

  module_gate.py modules  --base <ref> [--with <snapshot>] [--repo <dir>] [--source-root <rel dir>]
  module_gate.py snapshot --xcresult <bundle> --modules A,B --out <file> [--repo <dir>] [--source-root <rel dir>]
  module_gate.py compare  --before <file> --after <file> [--tolerance 0.1] [--flaky id,id] [--json]

A module is the first folder under the app's source root (Payment, CustomerExperience), the same name
`run-tests -f` takes. `modules` prints the modules the diff touches, comma separated. `snapshot` saves, for the
given modules (its scope), the per-module line coverage and the passed and failed test ids of one `.xcresult`.
The after run must cover the baseline's scope (`modules --with <baseline>` prints the union to run), else
`compare` exits 2, because module coverage depends on which suites ran. `compare`
checks the after snapshot against the before one: a test that failed now and did not fail before is a new
failure (also a test that did not exist before), and a module whose coverage fell by more than the tolerance
(percentage points) is a drop. A module with no baseline is listed and never fails.

Exit: 0 pass, 1 new failure or drop, 2 error.

shortcut: coverage is summed over the files `xccov` reports, once per path, with the business-logic filter of
run-tests' generate_report.py when it can be read (same as changed_coverage.py), upgrade to a shared module
when run-tests next changes.
"""
import argparse
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import changed_coverage as cc  # noqa: E402
import repo_profile  # noqa: E402


def modules_from_paths(paths, source_root):
    """Sorted module names (first folder under source_root) of the production Swift files in paths."""
    prefix = source_root.strip("/") + "/"
    out = set()
    for p in paths:
        if not p.endswith(".swift") or not p.startswith(prefix) or cc.is_test_file(p):
            continue
        if any("/" + d in "/" + p for d in cc.THIRD_PARTY) or "/Pods/" in "/" + p:
            continue
        parts = p[len(prefix):].split("/")
        if len(parts) > 1:
            out.add(parts[0])
    return sorted(out)


def parse_tests(doc):
    """{"passed": [id], "failed": [id]} from `xcresulttool get test-results tests` JSON. Id = bundle/suite/test."""
    res = {"passed": [], "failed": []}

    def walk(node, bundle):
        if node.get("nodeType") == "Unit test bundle" or node.get("nodeType") == "UI test bundle":
            bundle = node.get("name", "")
        if node.get("nodeType") == "Test Case":
            tid = f"{bundle}/{node.get('nodeIdentifier') or node.get('name')}"
            if node.get("result") == "Passed":
                res["passed"].append(tid)
            elif node.get("result") == "Failed":
                res["failed"].append(tid)
        for child in node.get("children", []):
            walk(child, bundle)

    for node in doc.get("testNodes", []):
        walk(node, "")
    return res


def coverage_by_module(report, root, source_root, modules, exclude_reason=None):
    """{module: {"covered", "executable"}} from `xccov view --report --json`. A file listed under several
    targets counts once."""
    prefix = source_root.strip("/") + "/"
    files = {}
    for target in report.get("targets", []):
        for f in target.get("files", []):
            rel = os.path.relpath(os.path.realpath(f["path"]), os.path.realpath(root))  # /tmp vs /private/tmp
            if rel.startswith(prefix) and not cc.is_test_file(rel):
                old = files.get(rel)
                if old is None or f["coveredLines"] > old["coveredLines"]:
                    files[rel] = f
    out = {m: {"covered": 0, "executable": 0} for m in modules}
    for rel, f in files.items():
        module = rel[len(prefix):].split("/")[0]
        if module not in out or (exclude_reason and exclude_reason(rel)):
            continue
        out[module]["covered"] += f["coveredLines"]
        out[module]["executable"] += f["executableLines"]
    return out


def _percent(m):
    return 100.0 * m["covered"] / m["executable"] if m["executable"] else None


def compare(before, after, tolerance=0.1, flaky=()):
    """Compare two snapshots. Only the modules in `after` (the touched ones) are checked."""
    missing = sorted(set(before.get("scope", [])) - set(after.get("scope", [])))
    if missing:
        raise ValueError(f"the after run did not cover the baseline's modules: {', '.join(missing)}")
    failed_before = set(before["tests"]["failed"])
    passed_before = set(before["tests"]["passed"])
    failed_after = after["tests"]["failed"]
    flaky = set(flaky)
    fresh = [t for t in failed_after if t not in failed_before and t not in flaky]
    drops, no_base = [], []
    for module in sorted(after["modules"]):
        a = _percent(after["modules"][module])
        b = _percent(before["modules"][module]) if module in before["modules"] else None
        if b is None:
            no_base.append(module)
        elif a is None:
            raise ValueError(f"{module} has no executable lines in the after run: wrong paths, or its suites did not run")
        elif round(b - a, 2) > tolerance:
            drops.append({"module": module, "before": round(b, 2), "after": round(a, 2)})
    # A failing test the baseline never saw is a new test. With a baseline for every module it is the change's own
    # failing test and counts; with a module that has no baseline it cannot be told from an unrelated one, so it is listed.
    unknown = [t for t in fresh if t not in passed_before] if no_base else []
    new = [t for t in fresh if t not in unknown]
    return {"newFailures": new, "unknownFailures": unknown,
            "preExisting": [t for t in failed_after if t in failed_before],
            "flaky": [t for t in failed_after if t in flaky and t not in failed_before],
            "drops": drops, "noBaseline": no_base, "tolerance": tolerance}


def default_source_root(root):
    prof = repo_profile.detect(root)
    app_dir = prof.get("appDir") or "."
    stem = os.path.splitext(prof.get("workspace") or prof.get("project") or "")[0]
    cand = os.path.normpath(os.path.join(app_dir, stem)) if stem else app_dir
    return cand if os.path.isdir(os.path.join(root, cand)) else os.path.normpath(app_dir)


def _run_json(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(((r.stderr or r.stdout).strip().splitlines() or [f"{cmd[0]} failed"])[-1])
    return json.loads(r.stdout)


def snapshot(xcresult, root, source_root, modules, exclude_reason=None):
    report = _run_json(["xcrun", "xccov", "view", "--report", "--json", xcresult])
    tests = _run_json(["xcrun", "xcresulttool", "get", "test-results", "tests", "--path", xcresult])
    return {"modules": coverage_by_module(report, root, source_root, modules, exclude_reason),
            "tests": parse_tests(tests), "scope": sorted(modules)}


def _load(path):
    with open(path) as f:
        return json.load(f)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("modules", "snapshot"):
        p = sub.add_parser(name)
        p.add_argument("--repo", default=".")
        p.add_argument("--source-root")
    sub.choices["modules"].add_argument("--base", required=True)
    sub.choices["modules"].add_argument("--with", dest="with_snapshot",
                                        help="a snapshot file: also print the modules of its scope")
    sub.choices["snapshot"].add_argument("--xcresult", required=True)
    sub.choices["snapshot"].add_argument("--modules", required=True)
    sub.choices["snapshot"].add_argument("--out", required=True)
    c = sub.add_parser("compare")
    c.add_argument("--before", required=True)
    c.add_argument("--after", required=True)
    c.add_argument("--tolerance", type=float, default=0.1)
    c.add_argument("--flaky", default="")
    c.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    try:
        if args.cmd == "compare":
            res = compare(_load(args.before), _load(args.after), args.tolerance,
                          [t for t in args.flaky.split(",") if t])
            bad = bool(res["newFailures"] or res["drops"])
            if args.json:
                print(json.dumps(res, indent=1))
            else:
                print(f"regression and module coverage: {'FAIL' if bad else 'PASS'}")
                for t in res["newFailures"]:
                    print(f"  new failure: {t}")
                for d in res["drops"]:
                    print(f"  coverage drop: {d['module']} {d['before']}% -> {d['after']}%")
                for key, label in (("unknownFailures", "failed, not in the baseline and a module has no baseline"),
                                   ("preExisting", "failed before the change too"), ("flaky", "flaky, passed on re-run"),
                                   ("noBaseline", "no baseline")):
                    if res[key]:
                        print(f"  {label}: {', '.join(res[key])}")
            return 1 if bad else 0
        root = cc.run(["git", "rev-parse", "--show-toplevel"], args.repo).strip()
        source_root = args.source_root or default_source_root(root)
        if args.cmd == "modules":
            _, changed = cc.changed_lines(args.repo, args.base)
            mods = set(modules_from_paths(sorted(changed), source_root))
            if args.with_snapshot:
                mods |= set(_load(os.path.expanduser(args.with_snapshot)).get("scope", []))
            print(",".join(sorted(mods)))
            return 0
        report_py = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "skills", "run-tests",
                                 "scripts", "generate_report.py")
        snap = snapshot(args.xcresult, root, source_root, [m for m in args.modules.split(",") if m],
                        cc.load_business_filter(report_py))
        out = os.path.expanduser(args.out)
        os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
        with open(out, "w") as f:
            json.dump(snap, f, indent=1)
        print(f"snapshot: {len(snap['tests']['passed'])} passed, {len(snap['tests']['failed'])} failed, "
              f"modules {', '.join(snap['modules']) or 'none'}")
        return 0
    except Exception as e:
        print(f"error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
