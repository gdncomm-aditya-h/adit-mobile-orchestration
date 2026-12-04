#!/usr/bin/env python3
"""SwiftLint violations that the change added: the lint check of the verify gate.

  lint_new.py --base <ref> --swiftlint <binary> --config <.swiftlint.yml> [--repo <dir>] [--json]

Lints the Swift files the working tree changed or added, and the old content of those that existed at the
merge-base of <base> and HEAD, then reports what the working files have beyond the old ones. Violations are
matched by file, rule and message with counts, not by line, so moving code does not make it new. A file that is
new has every violation reported. Deleted files are skipped. SwiftLint's own `--baseline` is not used: it keys
on absolute paths, so a baseline written from a copy of the old files never matches.

Exit: 0 no new violation, 1 some, 2 on an error (no config, SwiftLint unreadable).

shortcut: a renamed file has no old content at its new path, so all its violations count as new, upgrade to
`git diff -M` when that blocks real work.
shortcut: only the config file itself is copied next to the old content, so a `parent_config` or `included` path
outside it is not followed in the baseline run, upgrade to copying the config's folder if a repo needs that.
"""
import argparse
import collections
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import changed_coverage as cc  # noqa: E402


def _run(cmd, cwd):
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)


def _lint(swiftlint, config, files, cwd, base_dir):
    """Violations SwiftLint reports for `files` run from `cwd`, with file paths relative to `base_dir`."""
    r = _run([swiftlint, "lint", "--quiet", "--config", config, "--reporter", "json", *files], cwd)
    if not r.stdout.strip():
        if r.returncode:
            raise RuntimeError(((r.stderr or "").strip().splitlines() or [f"SwiftLint exited {r.returncode} with no output"])[-1])
        return []
    try:
        found = json.loads(r.stdout)
    except ValueError:
        raise RuntimeError(((r.stderr or r.stdout).strip().splitlines() or ["SwiftLint printed no JSON"])[-1])
    return [{"file": os.path.relpath(os.path.realpath(v["file"]), base_dir), "line": v.get("line"),
             "rule": v.get("rule_id"), "reason": v.get("reason")} for v in found]


def _key(v):
    """File, rule and message with the numbers blanked: "currently contains 520 lines" changes with any edit."""
    return (v["file"], v["rule"], re.sub(r"\d+", "N", v["reason"] or ""))


def _resolve_binary(swiftlint, cfg):
    """A path with a slash is made absolute: against the caller's cwd, else the config's folder (a profile path such
    as ../tools/swiftlint/swiftlint is relative to the app folder). _lint runs it from other folders."""
    if "/" not in swiftlint or os.path.isabs(swiftlint):
        return swiftlint
    for base in (os.getcwd(), os.path.dirname(cfg)):
        cand = os.path.abspath(os.path.join(base, swiftlint))
        if os.path.isfile(cand):
            return cand
    raise RuntimeError(f"SwiftLint binary not found: {swiftlint}")


def new_violations(repo, base, swiftlint, config, files=None):
    """[{"file", "line", "rule", "reason"}] the change added. `files` defaults to the changed Swift files."""
    root = os.path.realpath(cc.run(["git", "rev-parse", "--show-toplevel"], repo).strip())
    cfg = config if os.path.isabs(config) else os.path.join(root, config)
    if not os.path.isfile(cfg):
        raise RuntimeError(f"no SwiftLint config at {config}")
    swiftlint = _resolve_binary(swiftlint, cfg)
    if files is None:
        files = sorted(cc.changed_lines(repo, base)[1])
    files = [f for f in files if f.endswith(".swift") and os.path.isfile(os.path.join(root, f))
             and not any("/" + d in "/" + f for d in cc.THIRD_PARTY)]
    if not files:
        return []
    merge_base = cc.run(["git", "merge-base", base, "HEAD"], root).strip()
    with tempfile.TemporaryDirectory() as tmp:
        tmp = os.path.realpath(tmp)
        old = []
        for f in files:
            if _run(["git", "cat-file", "-e", f"{merge_base}:{f}"], root).returncode == 0:
                dest = os.path.join(tmp, f)
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                with open(dest, "wb") as out:
                    out.write(subprocess.run(["git", "show", f"{merge_base}:{f}"], cwd=root, capture_output=True,
                                             check=True).stdout)
                old.append(f)
        before = collections.Counter()
        if old:
            tmp_cfg = os.path.join(tmp, os.path.relpath(cfg, root))
            os.makedirs(os.path.dirname(tmp_cfg), exist_ok=True)
            shutil.copy(cfg, tmp_cfg)
            for v in _lint(swiftlint, tmp_cfg, old, tmp, tmp):
                before[_key(v)] += 1
        found = _lint(swiftlint, cfg, files, root, root)
    new = []
    for v in sorted(found, key=lambda v: (v["file"], v["line"] or 0)):
        key = _key(v)
        if before[key] > 0:
            before[key] -= 1
        else:
            new.append(v)
    return new


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--base", required=True)
    ap.add_argument("--swiftlint", required=True)
    ap.add_argument("--config", required=True)
    ap.add_argument("--repo", default=".")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    try:
        found = new_violations(args.repo, args.base, args.swiftlint, args.config)
    except Exception as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(found, indent=1))
    elif found:
        print(f"lint: {len(found)} new violation(s)")
        for v in found:
            print(f"  {v['file']}:{v['line']} {v['rule']}: {v['reason']}")
    else:
        print("lint: no new violations")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
