#!/usr/bin/env python3
"""Suggest skill tripwires from past Claude Code sessions.

  suggest.py repos [DIR]          git repositories under DIR (default: .) with recent agent sessions
  suggest.py measure REPO FILE=PATTERN...
                                  for each file and the paths it covers: how many sessions changed those paths,
                                  and in how many of them the file was never read
  suggest.py [--days N] [--user-skills] [--json] REPO...
                                  for each instruction file in each repository: which paths the sessions that
                                  read it changed, and how often sessions changing those paths never read it

It reads ~/.claude/projects (or $CLAUDE_CONFIG_DIR/projects): the transcripts Claude Code keeps on this machine.
Nothing leaves the machine. Output is a chart for people and, with --json, data for the agent running setup.
"""
import collections, glob, json, os, re, subprocess, sys, time

HOME = os.path.expanduser("~")
CONFIG = os.environ.get("CLAUDE_CONFIG_DIR", os.path.join(HOME, ".claude"))
SKIP = re.compile(r"(^|/)(README|CHANGELOG|CHANGES|LICENSE|LICENCE|CONTRIBUTING|CODE_OF_CONDUCT|SECURITY|CLAUDE|AGENTS|HISTORY)(\.[a-z]+)?\.md$", re.I)
WRITES = re.compile(r"(sed -[a-zA-Z]*i|perl -[a-zA-Z]*i|\btee\b|\bmv\b|\bcp\b|\bgit mv\b|\bpatch\b|apply_patch|>)")
PATHLIKE = re.compile(r"(?<![\w@:/.-])((?:/|\./)?[\w.-]+(?:/[\w.-]+)+\.[A-Za-z0-9]{1,6})(?![\w/])")
GUIDE = re.compile(r"(guide|style|convention|principle|rule|standard|howto|instruction|practice|checklist|writing)", re.I)


def git(repo, *args):
    try:
        return subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True, timeout=30).stdout
    except Exception:
        return ""


def toplevel(path):
    return git(path, "rev-parse", "--show-toplevel").strip() or None


def main_name(repo):
    """The main checkout's folder name, also from a worktree whose folder is named differently."""
    common = git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir").strip()
    return os.path.basename(os.path.dirname(common)) if common.endswith("/.git") else os.path.basename(repo)


def checkouts(repo):
    """The repository's root and its worktrees: sessions may have worked in any of them."""
    paths = [l[9:] for l in git(repo, "worktree", "list", "--porcelain").splitlines() if l.startswith("worktree ")]
    return sorted(set(paths + [repo]), key=len, reverse=True)


def sessions(days):
    """sessionId -> {"edits": [abs path], "loads": [text naming what was read or loaded], "cwd": str}"""
    since = time.time() - days * 86400
    out = collections.defaultdict(lambda: {"edits": [], "loads": [], "cwd": "", "t": ""})
    for f in glob.glob(os.path.join(CONFIG, "projects", "**", "*.jsonl"), recursive=True):
        try:
            if os.path.getmtime(f) < since:
                continue
            for line in open(f, errors="ignore"):
                if '"tool_use"' not in line:
                    continue
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                s = out[d.get("sessionId") or f]
                s["cwd"] = s["cwd"] or d.get("cwd", "")
                s["t"] = min(s["t"] or "9", d.get("timestamp") or "9")
                for c in (d.get("message") or {}).get("content") or []:
                    if not isinstance(c, dict) or c.get("type") != "tool_use":
                        continue
                    name, inp = c.get("name"), c.get("input") or {}
                    if name in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
                        s["edits"].append(inp.get("file_path") or inp.get("notebook_path") or "")
                    elif name == "Skill":
                        s["loads"].append("skill:" + str(inp.get("skill", "")).split(":")[-1])
                    elif name == "Read":
                        s["loads"].append(str(inp.get("file_path", "")))
                    elif name == "Bash":
                        cmd = str(inp.get("command", ""))
                        if ".md" in cmd:
                            s["loads"].append(cmd)
                        # Many agents change files through the shell: count the paths named by a command that
                        # writes (sed -i, a redirect, tee, mv, cp, patch), relative to where it ran.
                        if WRITES.search(cmd):
                            for tok in PATHLIKE.findall(cmd):
                                s["edits"].append(tok if tok.startswith("/") else os.path.join(d.get("cwd") or "/", tok))
        except OSError:
            pass
    return out


def rel(path, roots, name):
    for r in roots:
        if path.startswith(r + "/"):
            return path[len(r) + 1:]
    # A worktree removed since: <name>/.worktrees/<x>/, <name>-worktrees/<x>/ or <anything>-worktrees/<x>/<name>/.
    n = re.escape(name)
    m = re.search(rf"/(?:{n}/\.?worktrees/[^/]+|{n}-worktrees/[^/]+|[^/]+-worktrees/[^/]+/{n})/(.+)", path)
    return m.group(1) if m else None


def candidates(repo, user_skills):
    """Instruction files: the repository's skills and Markdown guides; with --user-skills, the user's own skills
    too (most of those are about a workflow, not an area of one repository)."""
    out = []
    for f in sorted(glob.glob(os.path.join(repo, ".claude", "skills", "*", "SKILL.md"))):
        out.append({"file": os.path.relpath(f, repo), "skill": os.path.basename(os.path.dirname(f))})
    for f in git(repo, "ls-files", "*.md").splitlines():
        if "/.claude/skills/" in "/" + f or SKIP.search(f) or re.search(r"(^|/)(node_modules|vendor|generated|dist|build|third_party)/", f):
            continue
        base = os.path.basename(f)
        if GUIDE.search(base) or (base.upper() == base and "/" not in f) or f.startswith(("docs/", "doc/")) and GUIDE.search(f):
            out.append({"file": f, "skill": None})
    for f in sorted(glob.glob(os.path.join(CONFIG, "skills", "*", "SKILL.md")) if user_skills else []):
        if "skill-tripwire" in f:
            continue
        out.append({"file": "~/" + os.path.relpath(f, HOME), "skill": os.path.basename(os.path.dirname(f))})
    return out


def did_load(sess, cand):
    f = cand["file"].replace("~/", HOME + "/", 1) if cand["file"].startswith("~/") else cand["file"]
    for t in sess["loads"]:
        if (cand["skill"] and t == "skill:" + cand["skill"]) or f in t:
            return True
    return False


TRACKED = set()  # folders the repository tracks: an area is one of these, never tmp/ or a build folder


def prefixes(path):
    parts = path.split("/")[:-1]
    return [p for p in ("/".join(parts[:i]) + "/" for i in range(1, min(len(parts), 3) + 1)) if p in TRACKED]


def prefixes_all(path):
    parts = path.split("/")[:-1]
    return ["/".join(parts[:i]) + "/" for i in range(1, min(len(parts), 3) + 1)]


def area(loaded, other):
    """Folders that sessions reading the file changed far more often than sessions that didn't."""
    def share(group):
        c = collections.Counter(p for s in group for p in {p for e in s for p in prefixes(e)})
        return c, max(len(group), 1)
    lc, ln = share(loaded)
    oc, on = share(other)
    picks = []
    for p, n in lc.most_common():
        if n < 2:
            break
        lift = (n / ln) / ((oc[p] + 1) / (on + 1))
        if lift >= 2 and not any(p.startswith(q) for q, _ in picks):
            picks = [(q, l) for q, l in picks if not q.startswith(p)] + [(p, lift)]
        if len(picks) == 3:
            break
    if not picks:
        return None, 0
    return "|".join("^" + re.escape(p).replace("\\/", "/") for p, _ in picks), min(l for _, l in picks)


def analyse(repo, all_sessions, user_skills):
    roots = checkouts(repo)
    TRACKED.clear()
    for f in git(repo, "ls-files").splitlines():
        TRACKED.update(prefixes_all(f))
    mine = []  # per session in this repo: (repo-relative edited paths, session)
    for s in all_sessions.values():
        edits = sorted({r for r in (rel(e, roots, main_name(repo)) for e in s["edits"]) if r})
        if edits:
            mine.append((edits, s))
    rows = []
    for c in candidates(repo, user_skills):
        loaded = [e for e, s in mine if did_load(s, c)]
        other = [e for e, s in mine if not did_load(s, c)]
        pattern, lift = area(loaded, other)
        row = {"file": c["file"], "skill": c["skill"], "pattern": pattern, "read_in": len(loaded), "sessions": len(mine)}
        if pattern:
            rx = re.compile(pattern)
            touched = [(e, s) for e, s in mine if any(rx.search(x) for x in e)]
            ignored = [1 for e, s in touched if not did_load(s, c)]
            row.update(changed=len(touched), ignored=len(ignored), lift=round(lift, 1))
            row["confidence"] = ("high" if len(loaded) >= 5 and len(touched) >= 8 and lift >= 3
                                 else "medium" if len(loaded) >= 3 and len(touched) >= 4 else "low")
        else:
            row["confidence"] = "none"
        rows.append(row)
    order = {"high": 0, "medium": 1, "low": 2, "none": 3}
    rows.sort(key=lambda r: (order[r["confidence"]], -(r.get("ignored", 0) / max(r.get("changed", 1), 1))))
    return {"repo": repo, "sessions": len(mine), "suggestions": rows}


def measure(repo, pairs, all_sessions):
    """For each file=pattern: the sessions that changed a matching path, and how many never read the file."""
    roots, name = checkouts(repo), main_name(repo)
    mine = []
    for sess in all_sessions.values():
        edits = sorted({r for r in (rel(e, roots, name) for e in sess["edits"]) if r})
        if edits:
            mine.append((edits, sess))
    rows = []
    for f, pattern in pairs:
        c = {"file": f, "skill": (re.search(r"\.claude/skills/([^/]+)/SKILL\.md$", f) or [None, None])[1]}
        try:
            rx = re.compile(pattern)
        except re.error as e:
            rows.append({"file": f, "pattern": pattern, "error": str(e)}); continue
        # Only sessions after the file was added: before that, nobody could have read it.
        # A file outside the repository has no history here: count from the first session that read it.
        added = git(repo, "log", "--diff-filter=A", "--format=%at", "--", f).split()
        if added:
            since = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(int(added[-1])))
        else:
            since = min((s["t"] for e, s in mine if did_load(s, c)), default="")
        touched = [s for e, s in mine if any(rx.search(x) for x in e) and s["t"] >= since]
        ignored = sum(1 for s in touched if not did_load(s, c))
        n = len(touched)
        rows.append({"file": f, "pattern": pattern, "changed": n, "ignored": ignored,
                     "confidence": "high" if n >= 10 else "medium" if n >= 4 else "low"})
    order = {"high": 0, "medium": 1, "low": 2}
    rows.sort(key=lambda r: (order.get(r.get("confidence"), 3), -(r.get("ignored", 0) / max(r.get("changed", 0), 1))))
    return {"repo": repo, "sessions": len(mine), "suggestions": rows}


def chart(result):
    print(f"\n{result['repo']}  ({result['sessions']} sessions changed files here)\n")
    shown = [r for r in result["suggestions"] if r.get("confidence") in ("high", "medium")]
    if not shown:
        print("  No confident suggestions: too few sessions read these files, or they changed no common folder.")
    for i, r in enumerate(shown, 1):
        pct = r["ignored"] / r["changed"] if r["changed"] else 0
        bar = "█" * round(pct * 20) + "░" * (20 - round(pct * 20))
        print(f"  {i}. {r['file']}")
        print(f"     {r['pattern']}")
        print(f"     {bar} ignored in {r['ignored']} of {r['changed']} sessions that changed it ({pct:.0%}), {r['confidence']} confidence\n")
    rest = [r for r in result["suggestions"] if r.get("confidence") in ("low", "none")]
    if rest:
        print("  Too few sessions to tell: " + ", ".join(f"{r['file']} ({r.get('changed', 0)})" for r in rest[:12]) + (" …" if len(rest) > 12 else ""))
    for r in result["suggestions"]:
        if "error" in r:
            print(f"  {r['file']}: {r['pattern']} isn't a valid regex ({r['error']})")


def list_repos(top, all_sessions):
    top = os.path.abspath(top)
    seen = collections.Counter()
    for s in all_sessions.values():
        for d in {os.path.dirname(e) for e in s["edits"] if e.startswith(top + "/")}:
            r = toplevel(d) if os.path.isdir(d) else None
            if r:
                seen[r] += 1
    for r, n in seen.most_common():
        print(f"{n:5d}  {r}")


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__.strip()); return
    days = 30
    if "--days" in argv:
        i = argv.index("--days"); days = int(argv[i + 1]); del argv[i:i + 2]
    as_json, user_skills = "--json" in argv, "--user-skills" in argv
    argv = [a for a in argv if a not in ("--json", "--user-skills")]
    all_sessions = sessions(days)
    if argv[:1] == ["repos"]:
        return list_repos(argv[1] if len(argv) > 1 else ".", all_sessions)
    if argv[:1] == ["measure"]:
        repo = toplevel(argv[1]) if len(argv) > 1 else None
        if not repo:
            sys.exit("usage: suggest.py measure REPO FILE=PATTERN...")
        pairs = [a.split("=", 1) for a in argv[2:] if "=" in a]
        r = measure(repo, pairs, all_sessions)
        return print(json.dumps(r, indent=1)) if as_json else chart(r)
    results = []
    for a in argv or ["."]:
        repo = toplevel(a)
        if not repo:
            print(f"{a}: not a git repository", file=sys.stderr)
            continue
        results.append(analyse(repo, all_sessions, user_skills))
    if as_json:
        print(json.dumps(results, indent=1))
    else:
        for r in results:
            chart(r)


if __name__ == "__main__":
    main(sys.argv[1:])
