#!/usr/bin/env python3
"""Ticket-flow gate: PreToolUse hook (Bash, github create/merge PR) plus a small CLI.

CLI:  ticket_gate.py mark-active|mark-verified|clear <KEY>   (run inside the ticket's checkout)
      ticket_gate.py record-review <KEY> <security_high> [<code_review>]   (audit-changes, after its last round)
      ticket_gate.py list                                    (active tickets, age, verified or not)
Hook: reads the tool call as JSON on stdin. It acts only when <state>/active/<KEY> exists and is younger
than 7 days for the ticket key found in the current git branch name. Any other branch or session is untouched.

mark-verified refuses unless record-review ran on the current files (a new TestForge macro file directly under a macros/ or TestForgeMacros/ folder inside BlibliMobile-iOS/ may be added after it) and found no High or Critical security finding.
While active:
  - git commit / git push / gh pr create need a `verified` marker for <KEY>.
  - git commit also needs every changed file to match the hash recorded for it at mark-verified, so the verified
    work can be committed in several steps while any later edit is denied.
  - gh pr create needs --draft or -d as a flag of that command, the last --draft flag winning (not a word inside a quoted value). gh pr merge is always denied. gh pr ready (or the GraphQL markPullRequestReadyForReview) is denied unless it is --undo.
  - mcp create_pull_request needs the marker and draft=true. merge_pull_request is always denied. update_pull_request
    may not set draft=false. Any MCP server name counts (mcp__<server>__create_pull_request), and the ticket is read
    from the call's `head` branch and the session branch; if they name different tickets and one is armed, it is denied.
  - git commit also needs what is staged to equal what was verified.
  - A gated command that contains a heredoc (<<) is denied: use `git commit -F <file>` or a plain `-m`.
  - git stash|reset|cherry-pick are always denied. git merge|rebase are denied unless they sync with a remote
    branch (the command names `origin/...`) or continue/abort one.
Always, even with no active ticket: a branch named inject/* may not be pushed or turned into a PR, and a gh api PR create
whose body comes from a file (--input, a @file field) or cannot be read is denied, since its head cannot be checked.
The branch is read from the directory the command targets (`git -C <dir>`, `cd <dir>` or `pushd <dir>`), else from the session cwd.
While a ticket is armed, a gated command that names two different folders is denied, and commit, push and
gh pr create must stand alone (optionally after `cd <dir> &&`).
Fails open (allows the call) on any unexpected error, so a bug here cannot block unrelated work. The one exception:
while any ticket is armed, an error on a command that commit/push/PR/merge/stash/reset/syncs is a deny.

State folder: ~/.claude/ios-ticket-flow/state/gate (override the base with IOS_TICKET_FLOW_HOME).

shortcut: matches commands by regex, so `git -c k=v commit` or a script that runs git is not seen;
upgrade to a shell parser if that ever matters.
"""
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import time
from pathlib import Path

TTL_SECONDS = 7 * 24 * 3600
KEY_RE = re.compile(r"[A-Z]+-\d+")
MACRO_RE = re.compile(r"^BlibliMobile-iOS/(?:.+/)?(?:macros|TestForgeMacros)/[^/]+$")  # TestForge writes these after the review, during verify
GIT = r"\bgit\b(?:\s+-C\s+(?:\"[^\"]+\"|'[^']+'|\S+))?\s+"
PUSH_OR_PR = re.compile(GIT + r"push\b|\bgh\s+pr\s+(create|ready)\b|\bgh\s+api\b[^;&|]*/pulls(?![\w/-])")
API_PR_CREATE = re.compile(r"\bgh\s+api\b(?=[^;&|]*/pulls(?![\w/-]))"
                           r"(?=[^;&|]*(?:(?i:-X\s*POST|--method[\s=]+POST)|\s-[fF]\b|--(?:raw-)?field\b|--input\b))")
NEEDS_VERIFIED = re.compile(GIT + r"(commit|push)\b|\bgh\s+pr\s+create\b|" + API_PR_CREATE.pattern)
GH_CREATE = re.compile(r"\bgh\s+pr\s+create\b")
MCP_TOOL = re.compile(r"^mcp__.*__(create|merge|update)_pull_request$")
GH_MERGE = re.compile(r"\bgh\s+pr\s+merge\b|mergePullRequest|/pulls/\d+/merge\b")
GH_GRAPHQL_CREATE = re.compile(r"createPullRequest")  # its draft flag is not read here, so it is never allowed
GH_READY = re.compile(r"\bgh\s+pr\s+ready\b|markPullRequestReadyForReview")
TARGET_DIR = re.compile(r"(?:\bgit\s+-C|\bcd|\bpushd)\s+(\"[^\"]+\"|'[^']+'|[^\s;&|]+)")
ALWAYS_BLOCKED = re.compile(GIT + r"(stash|reset|cherry-pick)\b")
SYNC_CMD = re.compile(GIT + r"(merge|rebase)\b")
GATED = re.compile("|".join(r.pattern for r in (NEEDS_VERIFIED, GH_MERGE, GH_GRAPHQL_CREATE, GH_READY, ALWAYS_BLOCKED, SYNC_CMD)))
SYNC_OK = re.compile(r"origin/|--continue|--abort|--quit")
COMMIT = re.compile(GIT + r"commit\b")


def state_dir():
    base = os.environ.get("IOS_TICKET_FLOW_HOME") or str(Path.home() / ".claude" / "ios-ticket-flow")
    return Path(base) / "state" / "gate"


def git(cwd, *args):
    return subprocess.run(["git", "-C", cwd, *args], capture_output=True, check=True).stdout


def first_substitution(cmd):
    """Offset of the first `$(` or backtick that the shell runs (not in single quotes), else None. It runs in a
    subshell, also inside double quotes, so a `cd` after it is not a `cd` of the shell that runs the gated command."""
    in_single = in_double = False
    i = 0
    while i < len(cmd):
        c = cmd[i]
        if in_single:
            in_single = c != "'"
        elif c == "\\":
            i += 1
        elif c == "'" and not in_double:
            in_single = True
        elif c == '"':
            in_double = not in_double
        elif c == "`" or (c == "$" and cmd[i + 1:i + 2] == "("):
            return i
        i += 1
    return None


def has_subshell(cmd):
    """True when cmd has a `(` outside quotes: a subshell, whose `cd` does not change the folder of what follows.
    A parenthesis in a quoted commit message is only text. Fails closed (True) on what this scan does not model:
    `$'` and `$"` quoting, a `#` that starts a comment, and a quote that is never closed, since each can hide a `(`."""
    if "$'" in cmd or '$"' in cmd:
        return True
    in_single = in_double = False
    i = 0
    while i < len(cmd):
        c = cmd[i]
        if not in_single and not in_double and c == "#" and (i == 0 or cmd[i - 1] in " \t\n;&|("):
            return True
        if in_single:
            in_single = c != "'"
        elif c == "\\":
            i += 1
        elif c == "'" and not in_double:
            in_single = True
        elif c == '"':
            in_double = not in_double
        elif c == "(" and not in_double:
            return True
        i += 1
    return in_single or in_double


def command_cwd(cmd, cwd):
    """(directory, resolved) for a Bash command: the last `git -C <dir>`, `cd <dir>` or `pushd <dir>` target that
    exists, else the session cwd. resolved is False when a target needs the shell to expand it ($VAR, backticks,
    globs, ~user) or is an option or `cd -`, when the command names two different folders, or when a subshell
    hides which folder what follows runs in: the folder a gated command runs in is then unknown, so it must not
    trust the answer."""
    unreadable = any(re.search(r"[$`*?\[{]|^[\"']?(-|~\w)", h) for h in TARGET_DIR.findall(cmd))
    real = []  # (offset, folder) of the targets that exist; `cd into` in a commit message names no real folder
    for m in TARGET_DIR.finditer(cmd):
        target = Path(cwd) / Path(m.group(1).strip("\"'")).expanduser()
        if target.is_dir():
            real.append((m.start(), str(target.resolve())))
    dirs = [d for _, d in real]
    sub = first_substitution(cmd)
    subshell = bool(real) and (has_subshell(cmd)
                               or (sub is not None and any(m.start() > sub for m in TARGET_DIR.finditer(cmd))))
    if not real or GATED.search(cmd[:real[0][0]]) or subshell:  # these run in the session cwd
        dirs.insert(0, str(Path(cwd).resolve()))
    resolved = not (unreadable or subshell or len(set(dirs)) > 1)
    return (dirs[-1] if dirs else cwd), resolved


def pushed_refs(cmd):
    """Branch names a command pushes or opens a PR for: the destination of each `git push <remote> <refspec>` and the
    `--head`/`-H` of `gh pr create`, without `owner:`, `+` or `refs/heads/`. Raises ValueError on an unreadable command."""
    lex = shlex.shlex(one_line(cmd), posix=True, punctuation_chars=True)
    lex.whitespace_split = True
    lex.commenters = ""  # a # is read as text: the shell comment it may start must not hide the command after it
    tokens = list(lex)
    names, seg = set(), []
    for t in tokens + [";"]:
        if not re.fullmatch(r"[;&|()]+", t):
            seg.append(t)
            continue
        for i, w in enumerate(seg):
            if w == "git":
                j = i + 1 + (2 if seg[i + 1:i + 2] == ["-C"] else 0)
                if seg[j:j + 1] == ["push"]:
                    positional = [a for a in seg[j + 1:] if not a.startswith("-")]
                    for ref in positional[1:]:  # the first is the remote
                        names.add(ref.split(":")[-1].lstrip("+").removeprefix("refs/heads/"))
            elif seg[i:i + 2] == ["gh", "api"] and any(re.search(r"/pulls(?![\w/-])", a) for a in seg[i + 2:]):
                for a in seg[i + 2:]:  # `gh api repos/o/r/pulls -f head=<branch>` opens a PR for that branch
                    m = re.fullmatch(r"(?:-[fF]|--(?:raw-)?field=)?head=(.*)", a)
                    if m:
                        names.add(m.group(1).split(":", 1)[-1])
            elif seg[i:i + 3] == ["gh", "pr", "create"]:
                args = seg[i + 3:]
                for k, a in enumerate(args):
                    m = re.fullmatch(r"(?:--head|-H)(?:=(.*))?", a)
                    value = (m.group(1) if m and m.group(1) is not None else args[k + 1] if m and k + 1 < len(args) else "")
                    if m or a.startswith("-H") and len(a) > 2:
                        names.add((value or a[2:]).split(":", 1)[-1])
        seg = []
    return names


def ready_is_undo(cmd):
    """True only for the one plain form `gh pr ready [<pr>] [--repo=<x>] --undo` as the whole command. Anything
    else that marks a PR ready (a chain, a substitution, `-R <repo>` whose value could be read as a flag, any other
    flag, the GraphQL mutation) is not an undo. Raises ValueError on an unreadable command."""
    if "markPullRequestReadyForReview" in cmd or has_substitution(cmd):
        return False
    lex = shlex.shlex(one_line(cmd), posix=True, punctuation_chars=True)
    lex.whitespace_split = True
    lex.commenters = ""
    tokens = list(lex)
    rest = tokens[3:]
    return (tokens[:3] == ["gh", "pr", "ready"] and rest.count("--undo") == 1
            and all(a == "--undo" or re.fullmatch(r"--repo=[\w.-]+/[\w.-]+", a) or re.fullmatch(r"[^\W-][\w./:@%+-]*", a)
                    for a in rest)
            and sum(not a.startswith("-") for a in rest) <= 1)


def api_head_unreadable(cmd):
    """True when a `gh api` call reads its body from a file the gate cannot see: `--input`, or a field whose value
    starts with `@`. Found on the shell tokens, not the raw text. Raises ValueError on an unreadable command."""
    lex = shlex.shlex(one_line(cmd), posix=True, punctuation_chars=True)
    lex.whitespace_split = True
    lex.commenters = ""
    return has_substitution(cmd) or any(
        t == "--input" or t.startswith("--input=") or re.search(r"[{}*?$`]|^~", t)
        or re.search(r"[\[\]]", re.sub(r"^((?:-[fF]|--(?:raw-)?field=)?[\w.-]+)(?:\[\])+=", r"\1=", t)) or re.match(r"(?:-[fF]|--(?:raw-)?field=)?[\w.\[\]-]+=@", t)
        for t in lex)  # a $VAR, substitution, brace, glob or ~ in a field may expand to the head, so it is unreadable too


def one_line(cmd):
    """cmd with each backslash-newline continuation joined and every other newline turned into `;`, so a command
    split over several lines reads as one command and a real second line as a second command."""
    return re.sub(r"(?<!\\)((?:\\\\)*)\\\n", r"\1 ", cmd).replace("\n", ";")  # odd run of backslashes only


def _draft_state(tokens):
    """Whether the last draft flag of a gh pr create segment turns draft on: `--draft --draft=false` is off."""
    on = False
    for t in tokens:
        m = re.fullmatch(r"(?:--draft|-d)(?:=(.*))?", t)
        if m:
            on = m.group(1) is None or m.group(1) in ("true", "1", "t", "T", "True", "TRUE")
        elif re.fullmatch(r"-[A-Za-z]*d[A-Za-z]*(=.*)?", t):
            on = False  # a short-flag group or odd form that names d: unreadable, so not draft
    return on


def create_is_draft(cmd):
    """True when every `gh pr create` in cmd carries --draft (or -d) as a flag of its own segment. A flag inside a
    quoted value (--body "use --draft") or in another command (git branch -d) does not count."""
    lex = shlex.shlex(one_line(cmd), posix=True, punctuation_chars=True)
    lex.whitespace_split = True
    lex.commenters = ""  # a # is read as text: the shell comment it may start must not hide the command after it
    tokens = list(lex)
    segments, i = [], 0
    while i < len(tokens):
        if tokens[i:i + 3] == ["gh", "pr", "create"]:
            j = i + 3
            while j < len(tokens) and not re.fullmatch(r"[;&|()]+", tokens[j]):
                j += 1
            segments.append(tokens[i + 3:j])
            i = j
        else:
            i += 1
    if not segments:  # GH_CREATE matched but the lexer found no `gh pr create`: unreadable, so not draft
        return False
    return all(_draft_state(seg) for seg in segments)


def api_create_is_draft(cmd):
    """True when a `gh api .../pulls` create sets draft=true as a field and never draft=false. A JSON --input body is
    unreadable here, so it is not draft."""
    try:
        tokens = shlex.split(one_line(cmd))
    except ValueError:
        return False
    if "--input" in tokens or any(t.startswith("--input=") for t in tokens):
        return False
    if any(v != "true" for v in re.findall(r"draft=(\w*)", cmd)):  # draft=false anywhere, even quoted, fails closed
        return False
    # a grouped short flag that carries f or F (-sf, -sFdraft=false) hides a field from the token scan below
    if any(t[:1] == "-" and t[1:2] not in ("-", "f", "F") and len(t) > 2 and re.search(r"[fF]", t.split("=")[0])
           for t in tokens):
        return False
    drafts = []  # every draft field, read from its own token: text inside another field's value does not count
    for i, t in enumerate(tokens):
        m = re.fullmatch(r"(?:-[fF]|--field|--raw-field)=?(.*)", t)
        if m:
            field = m.group(1) or (tokens[i + 1] if i + 1 < len(tokens) else "")
            if field.startswith("draft="):
                drafts.append((t.startswith(("-F", "--field")), field))
    return bool(drafts) and all(typed and field == "draft=true" for typed, field in drafts)


def has_substitution(cmd):
    """True when cmd runs a command substitution (backtick, $(, <(, >() outside single quotes. Inside single quotes they are text."""
    if "$'" in cmd or '$"' in cmd:  # ANSI-C and locale quoting have escape rules the scan below does not model
        return True
    in_single = in_double = False
    i = 0
    while i < len(cmd):
        c = cmd[i]
        if in_single:  # the shell reads no escape here: only the next ' ends it
            in_single = c != "'"
        elif c == "\\":
            i += 1  # the next character is literal, in double quotes too
        elif c == "'" and not in_double:
            in_single = True
        elif c == '"':
            in_double = not in_double
        elif c == "`" or (c == "$" and cmd[i + 1:i + 2] == "(") or (c in "<>" and not in_double and cmd[i + 1:i + 2] == "("):
            return True
        i += 1
    return False


def is_standalone(cmd):
    """True when cmd is one command, optionally after `cd <dir> &&`. While a ticket is armed, commit, push and PR
    creation must stand alone: nothing before them in the same call can then change the index, the files or the
    folder after the gate has looked, and no later `cd` or pipe can change what it saw."""
    if has_substitution(cmd):  # a substitution runs other commands before this one; single-quoted text is only text
        return False
    lex = shlex.shlex(one_line(cmd), posix=True, punctuation_chars=True)
    lex.whitespace_split = True
    lex.commenters = ""  # a # is read as text: the shell comment it may start must not hide the command after it
    statements, cur = [], []
    for t in lex:
        if re.fullmatch(r"[;&|()<>]+", t):
            if t != "&&":
                return False
            statements.append(cur)
            cur = []
        else:
            cur.append(t)
    statements.append(cur)
    return all(st[:1] in (["cd"], ["pushd"]) and len(st) == 2 for st in statements[:-1]) and bool(statements[-1])


def branch_name(cwd):
    """Current branch; mid-rebase HEAD is detached, so the branch being rebased comes from the rebase state."""
    branch = git(cwd, "branch", "--show-current").decode().strip()
    if branch:
        return branch
    for d in ("rebase-merge", "rebase-apply"):
        f = Path(git(cwd, "rev-parse", "--path-format=absolute", "--git-path", f"{d}/head-name").decode().strip())
        if f.is_file():
            return f.read_text().strip().removeprefix("refs/heads/")
    return ""


def ticket_key(branch):
    m = KEY_RE.search(branch)
    return m.group(0) if m else None


def file_hashes(cwd):
    """{path: sha256 of its bytes} for every changed or untracked file. Same before and after `git add`."""
    root = Path(git(cwd, "rev-parse", "--show-toplevel").decode().strip())
    out = git(cwd, "status", "--porcelain", "-z", "--untracked-files=all").decode().split("\0")
    paths, i = [], 0
    while i < len(out):
        entry = out[i]
        i += 1
        if len(entry) < 4:
            continue
        paths.append(entry[3:])
        if entry[0] in "RC":  # renames carry a second path: the old one, now gone
            paths.append(out[i])
            i += 1
    return {p: hashlib.sha256((root / p).read_bytes() if (root / p).is_file() else b"<gone>").hexdigest()
            for p in set(paths)}


def blob_ids(cwd, paths):
    """{path: the blob id git would store} for each path that exists: the clean filter (LFS, line endings) applied
    for a file, the link target for a symlink. Kept under the key "" of the verified marker (no path is empty)."""
    root = Path(git(cwd, "rev-parse", "--show-toplevel").decode().strip())
    out = {}
    for p in paths:
        full = root / p
        if full.is_symlink():
            out[p] = subprocess.run(["git", "hash-object", "--stdin"], cwd=root, input=os.readlink(full).encode(),
                                    capture_output=True, check=True).stdout.decode().strip()
        elif full.is_file():
            out[p] = git(str(root), "hash-object", "--", p).decode().strip()
    return out


def verified_record(cwd):
    files = file_hashes(cwd)
    return {**files, "": blob_ids(cwd, files)}


def matches_verified(marker, cwd):
    """True when every file still changed matches what was verified. Files already committed drop out of the list,
    so the verified work can go in over several commits; an edit, or a file added after verification, does not match."""
    try:
        verified = json.loads(marker.read_text())
    except ValueError:
        return False
    if not all(verified.get(p) == h for p, h in file_hashes(cwd).items()):
        return False
    # `git commit` commits the index: what is staged must be what was verified, not only the file on disk
    staged = git(cwd, "diff", "--cached", "--name-only", "--no-renames", "-z").decode().split("\0")
    blobs = verified.get("") or {}
    for p in filter(None, staged):
        try:
            blob = git(cwd, "show", f":{p}")
        except subprocess.CalledProcessError:
            blob = b"<gone>"  # staged deletion
        if p in blobs:  # what git stores can differ from the bytes on disk (symlink, clean filter)
            if git(cwd, "rev-parse", f":{p}").decode().strip() != blobs[p]:
                return False
        elif verified.get(p) != hashlib.sha256(blob).hexdigest():
            return False
    return True


def any_active(now=None):
    return any(is_active(f.name, now) for f in (state_dir() / "active").glob("*"))


def is_active(key, now=None):
    marker = state_dir() / "active" / key
    try:
        started = float(marker.read_text())
    except (OSError, ValueError):
        return False
    return (now or time.time()) - started < TTL_SECONDS


def folder_armed(path):
    """True when the checkout at path is on an armed ticket's branch; not a checkout is not armed."""
    try:
        key = ticket_key(branch_name(path))
    except (subprocess.CalledProcessError, OSError):
        return False
    return bool(key) and is_active(key)


def could_run_in_armed(cmd, cwd):
    """True when a command whose folder the gate cannot read might run in an armed ticket's checkout: the session
    folder, a sibling worktree of its repo, or a folder the command text names."""
    dirs = {cwd}
    try:
        dirs |= {l[9:] for l in git(cwd, "worktree", "list", "--porcelain").decode().splitlines() if l.startswith("worktree ")}
    except (subprocess.CalledProcessError, OSError):
        pass
    for m in re.findall(r"[~/][^\s\"'<>;&|()$`]+", cmd):
        p = Path(m).expanduser()
        if p.is_dir():
            dirs.add(str(p))
    return any(folder_armed(d) for d in dirs)


def in_head(cwd, path):
    """True when path exists in HEAD, so it is a committed file and not one the ticket adds."""
    try:
        git(cwd, "cat-file", "-e", f"HEAD:{path}")
        return True
    except subprocess.CalledProcessError:
        return False


def review_problem(key, cwd):
    """Why mark-verified must refuse, or None: needs a security review of exactly these files with no High/Critical finding."""
    try:
        rec = json.loads((state_dir() / "reviewed" / key).read_text())
    except (OSError, ValueError):
        return "no security review recorded. Run ios-orchestration-audit-changes (its security loop ends with record-review)."
    reviewed = rec.get("files") or {}
    # a macro file the ticket adds after the review is exempt; an edit or deletion of a committed macro, or of a file
    # that was reviewed, is not
    now = {p: h for p, h in file_hashes(cwd).items()
           if p in reviewed or not MACRO_RE.search(p) or in_head(cwd, p)}
    if reviewed != now:
        return "files changed since the security review. Run ios-orchestration-audit-changes again."
    if rec.get("security_high") != 0:
        return f"{rec.get('security_high')} High or Critical security finding(s) are still open. Fix them and review again."
    return None


def deny(reason):
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": reason,
    }}))
    sys.exit(0)


def cli(action, key=None, extra=()):
    usage = "Usage: ticket_gate.py mark-active|mark-verified|clear <KEY> | record-review <KEY> <security_high> [<code_review>] | list"
    if action not in ("list", "mark-active", "mark-verified", "clear", "record-review"):
        sys.exit(f"unknown action {action}. {usage}")
    if action != "list" and not (key and KEY_RE.fullmatch(key)):
        sys.exit(f"{action} needs a ticket key like IOS-123. {usage}")
    st = state_dir()
    for sub in ("active", "verified", "reviewed"):
        (st / sub).mkdir(parents=True, exist_ok=True)
    if action == "list":
        now = time.time()
        for f in sorted((st / "active").iterdir()):
            try:
                age = int((now - float(f.read_text())) / 3600)
            except (OSError, ValueError):
                age = -1
            state = "verified" if (st / "verified" / f.name).exists() else "not verified"
            expired = " EXPIRED" if age * 3600 >= TTL_SECONDS else ""
            print(f"{f.name}: {state}, armed {age}h ago{expired}")
        return
    if action == "mark-active":
        (st / "active" / key).write_text(str(time.time()))
    elif action == "record-review":
        if not 1 <= len(extra) <= 2 or not all(a.isdigit() for a in extra):
            sys.exit(f"record-review needs the High/Critical security finding count and optionally the open code-review count. {usage}")
        (st / "reviewed" / key).write_text(json.dumps({"files": file_hashes(str(Path.cwd())), "security_high": int(extra[0]),
                                                        "code_review": int(extra[1]) if len(extra) > 1 else None}))
    elif action == "mark-verified":
        why = review_problem(key, str(Path.cwd()))
        if why:
            sys.exit(f"mark-verified {key}: {why}")
        (st / "verified" / key).write_text(json.dumps(verified_record(str(Path.cwd()))))
    elif action == "clear":
        for sub in ("active", "verified", "reviewed"):
            (st / sub / key).unlink(missing_ok=True)
    print(f"{action} {key}: ok")


def hook(data):
    cwd = data.get("cwd") or "."
    tool, inp = data.get("tool_name", ""), data.get("tool_input", {})
    if tool == "Bash" and not re.search(r"\b(git|gh)\b", inp.get("command", "")):
        return  # most Bash calls: skip the git lookup entirely
    resolved = True
    session_cwd = cwd
    if tool == "Bash":
        cwd, resolved = command_cwd(inp.get("command", ""), cwd)
        if "<<" in inp.get("command", "") and GATED.search(inp.get("command", "")) and could_run_in_armed(inp.get("command", ""), session_cwd):
            # a heredoc body is a script or text the gate cannot tell apart by regex, so it is never read
            deny("ios-orchestration: a ticket is armed here and this gated command has a heredoc (<<). Write the commit "
                 "message with `git commit -F <file>` or a plain `-m '...'` instead.")
    cmd = inp.get("command", "") if tool == "Bash" else ""
    if cmd and any_active():  # whichever folder it runs in, as the MCP merge and update calls are
        if GH_MERGE.search(cmd):
            deny("ios-orchestration: merging is never done by the agent.")
        if GH_READY.search(cmd) and not ready_is_undo(cmd):
            deny("ios-orchestration: marking a PR ready is never done by the agent (gh pr ready --undo is fine).")
    if cmd and API_PR_CREATE.search(cmd):  # always, armed or not: the body may name an inject/* head
        try:
            unreadable_body = api_head_unreadable(cmd)
        except ValueError:
            unreadable_body = True
        if unreadable_body:
            deny("ios-orchestration: this gh api PR create reads its body (head branch included) from a file (--input or "
                 "a @file field) or cannot be read, so the gate cannot tell whether the head is an inject/* branch. "
                 "Use gh pr create --draft, or plain -f/-F fields.")
    try:
        named = pushed_refs(cmd) if PUSH_OR_PR.search(cmd) else set()  # the branches a push or PR names, not only the checked-out one
    except ValueError:
        if "inject/" in cmd and PUSH_OR_PR.search(cmd):  # unreadable: an inject/ branch is still never pushed
            deny("ios-orchestration: this command names an inject/* branch and cannot be read. inject/* is never pushed or turned into a PR.")
        raise
    mcp = MCP_TOOL.match(tool)
    action = mcp.group(1) if mcp else None
    try:
        branch = branch_name(cwd)
    except subprocess.CalledProcessError:
        if not mcp:
            raise
        branch = ""  # an MCP call can come from outside any checkout; its `head` still names the ticket

    head = inp.get("head") or ""
    if not isinstance(head, str):
        raise TypeError("head must be a string")  # the outer handler denies while a ticket is armed
    head = head.split(":", 1)[-1]  # `owner:branch` form
    injected = next((n for n in (branch, head, *sorted(named)) if n.startswith("inject/")), None)
    if injected:
        pushing = action == "create" or (tool == "Bash" and PUSH_OR_PR.search(cmd))
        if pushing:
            deny(f"ios-orchestration: {injected} is a throwaway SDK integration branch. It is never pushed or turned into a PR.")

    if not resolved and GATED.search(inp.get("command", "")) and could_run_in_armed(inp.get("command", ""), session_cwd):
        deny("ios-orchestration: this command's cd or git -C target is not known until the shell runs it, and a ticket "
             "is armed (or it names two folders, or a subshell). Use one literal folder path, or run it from the ticket's checkout.")
    if action in ("merge", "update") and any_active():  # these calls name no ticket, so any armed ticket gates them
        if action == "merge":
            deny("ios-orchestration: merging is never done by the agent.")
        if "draft" in inp and inp["draft"] is not True:
            deny("ios-orchestration: marking a PR ready is never done by the agent.")
    keys = {k for k in (ticket_key(head) if action == "create" else None, ticket_key(branch),
                        *(ticket_key(n) for n in named)) if k}
    armed = sorted(k for k in keys if is_active(k))
    if not armed:
        return
    if len(keys) > 1:
        deny(f"ios-orchestration: the PR head and the session branch name different tickets ({', '.join(sorted(keys))}) "
             "and one is armed. Run it from the ticket's own checkout.")
    key = armed[0]
    st = state_dir()
    marker = st / "verified" / key
    verified = marker.exists()

    if action == "merge":
        deny(f"ios-orchestration {key}: merging is never done by the agent.")
    if action == "update":
        if inp.get("draft") is False:
            deny(f"ios-orchestration {key}: marking a PR ready is never done by the agent.")
        return
    if action == "create":
        if not verified:
            deny(f"ios-orchestration {key}: run ios-orchestration-verify-ticket first (no verified marker).")
        if inp.get("draft") is not True:
            deny(f"ios-orchestration {key}: open the PR as a draft (draft: true).")
        return
    if tool != "Bash":
        return

    cmd = inp.get("command", "")
    if GH_MERGE.search(cmd):
        deny(f"ios-orchestration {key}: merging is never done by the agent.")
    if GH_READY.search(cmd) and not ready_is_undo(cmd):
        deny(f"ios-orchestration {key}: marking a PR ready is never done by the agent (gh pr ready --undo is fine).")
    if GH_GRAPHQL_CREATE.search(cmd):
        deny(f"ios-orchestration {key}: open the PR with gh pr create --draft, not the GraphQL createPullRequest mutation.")
    if API_PR_CREATE.search(cmd) and not api_create_is_draft(cmd):
        deny(f"ios-orchestration {key}: open the PR as a draft (gh api ... -f draft=true), or use gh pr create --draft.")
    if GH_CREATE.search(cmd) and not create_is_draft(cmd):
        deny(f"ios-orchestration {key}: open the PR as a draft (gh pr create --draft).")
    if ALWAYS_BLOCKED.search(cmd):
        deny(f"ios-orchestration {key}: stash/reset/cherry-pick are blocked during the flow.")
    if SYNC_CMD.search(cmd) and not SYNC_OK.search(cmd):
        deny(f"ios-orchestration {key}: merge/rebase are only allowed to sync with the base branch "
             "(name it as origin/<branch>) or to --continue/--abort.")
    if NEEDS_VERIFIED.search(cmd):
        if not is_standalone(cmd):
            deny(f"ios-orchestration {key}: run commit, push and PR creation as their own command (an optional "
                 "`cd <dir> &&` first). Do not chain them with other commands, pipes or redirects.")
        if not verified:
            deny(f"ios-orchestration {key}: run ios-orchestration-verify-ticket first (no verified marker). "
                 "Commit, push and PR creation stay blocked until build, tests, click tests and review pass.")
        if COMMIT.search(cmd) and not matches_verified(marker, cwd):
            deny(f"ios-orchestration {key}: files changed since verification. Re-run ios-orchestration-audit-changes, "
                 "then ios-orchestration-verify-ticket.")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        cli(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None, sys.argv[3:])
    else:
        data = {}
        try:
            data = json.load(sys.stdin)
            hook(data)
        except SystemExit:
            raise
        except Exception:
            if isinstance(data, dict) and MCP_TOOL.match(str(data.get("tool_name", ""))) and any_active():
                deny("ios-orchestration: the gate could not read this PR tool call, and a ticket is armed.")
            cmd = (data.get("tool_input") or {}).get("command", "") if isinstance(data, dict) else ""
            if cmd and GATED.search(cmd) and any_active():
                deny("ios-orchestration: the gate could not read this command's branch, and a ticket is armed. "
                     "Run the command from the ticket's checkout, or clear the ticket with ticket_gate.py clear <KEY>.")
            # otherwise fail open
