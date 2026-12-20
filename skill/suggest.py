#!/usr/bin/env python3
"""Suggest skill tripwires from past Claude Code sessions.

  suggest.py repos [DIR]          git repositories under DIR (default: .) with recent agent sessions
  suggest.py measure REPO FILE=PATTERN...
                                  for each file and the paths it covers: how many sessions changed those paths,
                                  and in how many of them the file was never read, with the latest of those sessions
  suggest.py changes REPO PATTERN SESSION
                                  what one of those sessions changed in matching paths, to compare with the file's rules
  suggest.py [--days N] [--user-skills] [--json] REPO...
                                  each instruction file in each repository: how many sessions read it, and the
                                  paths those sessions changed more often than others

It reads ~/.claude/projects (or $CLAUDE_CONFIG_DIR/projects): the transcripts Claude Code keeps on this machine.
Nothing leaves the machine. Output is a chart for people and, with --json, data for the agent running setup.
Only `changes` prints anything from a session besides names, paths and counts.
"""
import collections, functools, glob, json, multiprocessing, os, re, subprocess, sys, time

HOME = os.path.expanduser("~")
CONFIG = os.environ.get("CLAUDE_CONFIG_DIR", os.path.join(HOME, ".claude"))
SKIP = re.compile(r"(^|/)(README|CHANGELOG|CHANGES|LICENSE|LICENCE|CONTRIBUTING|CODE_OF_CONDUCT|SECURITY|CLAUDE|AGENTS|HISTORY)(\.[a-z]+)?\.md$", re.I)
# Commands whose file arguments they change, and commands whose file arguments they show.
WRITER = re.compile(r"^(?:sed\s+(?:-\S+\s+)*-[a-zA-Z]*i|perl\s+(?:-\S+\s+)*-[a-zA-Z]*i|tee\b|mv\b|cp\b|git\s+(?:-C\s+\S+\s+)?mv\b|patch\b)")
READER = re.compile(r"^(?:cat|head|tail|less|more|bat|nl|sed|awk|for\s+\w+\s+in|git\s+(?:-C\s+\S+\s+)?show)\b")
REDIRECT = re.compile(r"(?<![=\-<&\d])\d?>>?\s*([^\s&|;<>()]+)")
# A script fed to an interpreter that writes files: the paths in its string literals count as changed.
SCRIPT = re.compile(r"\b(?:python3?|ruby|node|perl)\b[^\n]*?<<-?\s*['\"]?(\w+)['\"]?[^\n]*\n(.*?)(?:\n\s*\1(?=\n|$)|\Z)", re.S)
SCRIPT_WRITES = re.compile(r"""open\([^)\n]*,\s*(?:mode=)?['"][wa]|write_text|\.write\(|File\.write|writeFile""")
QUOTED = re.compile(r"""'''.*?'''|\"\"\".*?\"\"\"|'(?:\\.|[^'\\\n])*'|"(?:\\.|[^"\\\n])*\"""", re.S)
SCRIPT_READS = re.compile(r"""(?:open|File\.read|load_file|readFileSync|Path)\(\s*['"][^'"\n]*['"]\s*(?:,\s*['"](?:r|utf-?8)\w*['"]\s*)?\)(?!\.write)""")
PATH = re.compile(r"(?:~?/|\.\.?/)?[\w.-]+(?:/[\w.-]+)*\.\w{1,6}")
SHELL_QUOTED = re.compile(r"""'[^']*'|"(?:\\.|[^"\\])*\"""")
HEREDOC = re.compile(r"(<<-?\s*['\"]?(\w+)['\"]?[^\n]*\n).*?(?:\n\s*\2(?=\n|$)|\Z)", re.S)
GUIDE = re.compile(r"(guide|style|convention|principle|rule|standard|howto|instruction|practice|checklist|writing)", re.I)


def git(repo, *args):
    try:
        return subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True, timeout=30).stdout
    except Exception:
        return ""


def toplevel(path):
    return git(path, "rev-parse", "--show-toplevel").strip() or None


@functools.lru_cache(None)
def main_name(repo):
    """The main checkout's folder name, also from a worktree whose folder is named differently."""
    common = git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir").strip()
    return os.path.basename(os.path.dirname(common)) if common.endswith("/.git") else os.path.basename(repo)


def checkouts(repo):
    """The repository's root and its worktrees: sessions may have worked in any of them."""
    paths = [l[9:] for l in git(repo, "worktree", "list", "--porcelain").splitlines() if l.startswith("worktree ")]
    return sorted(set(paths + [repo]), key=len, reverse=True)


def shell(cmd, cwd):
    """(files a shell command changes, Markdown files it shows), as absolute paths. Follows `cd` and `git -C`."""
    writes, reads, here = [], [], cwd or "/"
    scripts = [body for _, body in SCRIPT.findall(cmd) if SCRIPT_WRITES.search(body)]
    cmd = HEREDOC.sub(r"\1", cmd.replace("\\\n", " "))
    cmd = SHELL_QUOTED.sub(lambda m: re.sub(r"[|;&<>\n]", " ", m[0]), cmd)  # no separators or redirects in quotes
    for part in re.split(r"&&|\|\||[|;\n]", cmd):
        part = re.sub(r"^\s*(?:(?:do|then|else|sudo|nice|time)\s+|[({]\s*|\w+=\S*\s+)*", "", part).strip()
        words = [w.strip("'\"") for w in part.split()]
        if not words:
            continue
        if words[0] == "cd":
            if len(words) > 1 and "$" not in words[1]:
                here = os.path.normpath(os.path.join(here, os.path.expanduser(words[1])))
            continue
        at = os.path.join(here, os.path.expanduser(words[2])) if words[:2] == ["git", "-C"] and len(words) > 2 else here
        full = lambda w: os.path.normpath(os.path.join(at, os.path.expanduser(w)))
        for t in REDIRECT.findall(part):
            t = t.strip("'\"")
            if "$" not in t and not t.startswith("/dev/"):
                writes.append(full(t))
        args = [w.strip("'\"") for w in re.findall(r"""'[^']*'|"[^"]*"|\S+""", REDIRECT.sub(" ", part))[1:]]
        args = [w for w in args if re.search(r"\.\w{1,6}$", w) and not re.search(r"[\s|]", w)]
        if WRITER.match(part):
            writes += [full(w) for w in (args[-1:] if words[0] == "cp" else args) if not re.search(r"[${}]", w)]
        elif READER.match(part):
            reads += [w if "$" in w else full(w.split(":", 1)[-1]) for w in args if w.endswith(".md")]
    for body in scripts:
        writes += [os.path.normpath(os.path.join(here, os.path.expanduser(w))) for w in (q[1:-1] for q in QUOTED.findall(SCRIPT_READS.sub("", body))) if PATH.fullmatch(w)]
    return writes, reads


def parse(f):
    """One transcript: sessionId -> {"edits": {abs path: last time changed}, "loads": [abs path read, or skill:<name>]}"""
    out, t = collections.defaultdict(lambda: {"edits": {}, "loads": []}), ""
    try:
        for line in open(f, errors="ignore"):
            if '"tool_use"' not in line:
                continue
            try:
                d = json.loads(line)
            except ValueError:
                continue
            s = out[d.get("sessionId") or f]
            t = d.get("timestamp") or t  # some entries carry no time: use the one before
            for c in (d.get("message") or {}).get("content") or []:
                if not isinstance(c, dict) or c.get("type") != "tool_use":
                    continue
                name, inp = c.get("name"), c.get("input") or {}
                if name in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
                    s["edits"][inp.get("file_path") or inp.get("notebook_path") or ""] = t
                elif name == "Skill":
                    s["loads"].append("skill:" + str(inp.get("skill", "")).split(":")[-1])
                elif name == "Read":
                    s["loads"].append(str(inp.get("file_path", "")))
                elif name == "Bash":
                    writes, reads = shell(str(inp.get("command", "")), d.get("cwd"))
                    s["edits"].update(dict.fromkeys(writes, t))
                    s["loads"] += reads
    except OSError:
        pass
    return dict(out)


def sessions(days):
    """Every session of the last days, its transcripts (subagents' included) merged. Parsed by a few processes."""
    since, root, groups = time.time() - days * 86400, os.path.join(CONFIG, "projects"), collections.defaultdict(list)
    for f in glob.glob(os.path.join(root, "**", "*.jsonl"), recursive=True):
        try:
            st = os.stat(f)
        except OSError:
            continue
        # <project>/<session>.jsonl, and its subagents' in <project>/<session>/
        groups["/".join(os.path.relpath(f, root).split(os.sep)[:2]).removesuffix(".jsonl")].append((st.st_mtime, st.st_size, f))
    # A session still in use keeps all its transcripts: a guide read long ago by a subagent was still read.
    files = [(size, f) for g in groups.values() if max(g)[0] >= since for _, size, f in g]
    out, first = {}, time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(since))
    files = [f for _, f in sorted(files, reverse=True)]
    try:
        with multiprocessing.Pool(max(1, min(6, (os.cpu_count() or 2) // 2))) as pool:
            parts = list(pool.imap_unordered(parse, files))
    except OSError:  # a sandbox that allows no worker processes
        parts = map(parse, files)
    for part in parts:
        for k, s in part.items():
            o = out.setdefault(k, {"edits": {}, "loads": []})
            for e, t in s["edits"].items():
                if t >= first:
                    o["edits"][e] = max(t, o["edits"].get(e, ""))
            o["loads"] += s["loads"]
    return out


def rel(path, roots, name):
    for r in roots:
        if path.startswith(r + "/"):
            # The main checkout's folder also holds worktrees, removed ones included.
            return re.sub(r"^(?:\.claude/|\.)?worktrees/[^/]+/", "", path[len(r) + 1:])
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
        if GUIDE.search(base) or (os.path.splitext(base)[0].isupper() and "/" not in f) or f.startswith(("docs/", "doc/")) and GUIDE.search(f):
            out.append({"file": f, "skill": None})
    for f in sorted(glob.glob(os.path.join(CONFIG, "skills", "*", "SKILL.md")) if user_skills else []):
        if "skill-tripwire" in f:
            continue
        out.append({"file": "~/" + os.path.relpath(f, HOME), "skill": os.path.basename(os.path.dirname(f))})
    return out


def did_load(sess, cand, roots, name):
    f, skill = os.path.expanduser(cand["file"]), cand["skill"]
    tail = "/" + "/".join(f.split("/")[-2 if skill else -1:])
    for t in sess["loads"]:
        if skill and t == "skill:" + skill or f == (t if f.startswith("/") else rel(t, roots, name)):
            return True
        # A copy saved outside any repository, such as one fetched into a temporary folder, counts too.
        if t.endswith(tail) and not main_checkout(os.path.dirname(t)):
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
        return None
    return "|".join("^" + re.escape(p).replace("\\/", "/") for p, _ in picks)


def analyse(repo, all_sessions, user_skills):
    roots, name = checkouts(repo), main_name(repo)
    TRACKED.clear()
    for f in git(repo, "ls-files").splitlines():
        TRACKED.update(prefixes_all(f))
    mine = []  # per session in this repo: (repo-relative edited paths, session)
    for s in all_sessions.values():
        edits = sorted({r for r in (rel(e, roots, name) for e in s["edits"]) if r})
        if edits:
            mine.append((edits, s))
    rows = []
    for c in candidates(repo, user_skills):
        loaded = [e for e, s in mine if did_load(s, c, roots, name)]
        other = [e for e, s in mine if not did_load(s, c, roots, name)]
        pattern = area(loaded, other)
        rows.append({"file": c["file"], "skill": c["skill"], "pattern": pattern, "read_in": len(loaded)})
    return {"repo": repo, "sessions": len(mine), "suggestions": rows}


def measure(repo, pairs, all_sessions):
    """For each file=pattern: the sessions that changed a matching path, and how many never read the file."""
    roots, name = checkouts(repo), main_name(repo)
    mine = []
    for sid, sess in all_sessions.items():
        edits = {}
        for e, t in sess["edits"].items():
            e = rel(e, roots, name)
            if e:
                edits[e] = max(t, edits.get(e, ""))
        if edits:
            mine.append((edits, dict(sess, id=sid)))
    rows = []
    for f, pattern in pairs:
        c = {"file": f, "skill": (re.search(r"([^/]+)/SKILL\.md$", f) or [None, None])[1]}
        try:
            rx = re.compile(pattern)
        except re.error as e:
            rows.append({"file": f, "pattern": pattern, "error": str(e)}); continue
        # Only changes made after the file was added: before that, nobody could have read it.
        # A file outside the repository has no history here: count from the first change by a session that read it.
        added = git(repo, "log", "--diff-filter=A", "--format=%at", "--", f).split()
        if added:
            since = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(int(added[-1])))
        else:
            since = min((t for e, s in mine if did_load(s, c, roots, name) for t in e.values()), default="")
        touched = [(m, s) for m, s in (({x: t for x, t in e.items() if rx.search(x) and t >= since}, s) for e, s in mine) if m]
        skipped = sorted(((max(m.values()), s["id"], sorted(m)) for m, s in touched if not did_load(s, c, roots, name)), reverse=True)
        n = len(touched)
        rows.append({"file": f, "pattern": pattern, "changed": n, "ignored": len(skipped),
                     "skipped_by": [{"session": i, "date": t[:10], "changed": x} for t, i, x in skipped],
                     "confidence": "high" if n >= 10 else "medium" if n >= 4 else "low"})
    order = {"high": 0, "medium": 1, "low": 2}
    rows.sort(key=lambda r: (order.get(r.get("confidence"), 3), -(r.get("ignored", 0) / max(r.get("changed", 0), 1))))
    return {"repo": repo, "sessions": len(mine), "suggestions": rows}


def listing(result):
    print(f"\n{result['repo']}: {result['sessions']} sessions changed files here\n")
    for r in sorted(result["suggestions"], key=lambda r: -r["read_in"]):
        area = f"; they changed {r['pattern']} far more often than others" if r["pattern"] else ""
        print(f"  {r['file']}: read in {r['read_in']} sessions{area}")
    if not result["suggestions"]:
        print("  No skills or guides found by name. Look for files that hold rules for one part of the code.")
    print("\nThese areas are hints. Work out each file's pattern from its rules, then run measure for the chart.")


def label(path):
    m = re.search(r"([^/]+)/SKILL\.md$", path)
    return m[1] + " (skill)" if m else path


def chart(result):
    """The bar chart to show the user, then what only the agent needs: patterns and the sessions that skipped a file."""
    rows = [r for r in result["suggestions"] if r.get("changed")]
    print(f"\n{main_name(result['repo'])}: how often agents changed the code without reading its guide, last {result['days']} days\n")
    if not rows:
        print("  No data: no session changed the code these files cover.")
    width = max((len(label(r["file"])) for r in rows), default=0)
    for r in rows:
        pct = r["ignored"] / r["changed"]
        bar = "█" * round(pct * 20) + "░" * (20 - round(pct * 20))
        sure = "too few sessions to tell" if r["confidence"] == "low" else r["confidence"] + " confidence"
        print(f"  {label(r['file']):{width}}  {bar} {pct:4.0%}  {r['ignored']} of {r['changed']} sessions, {sure}")
    print("\nFor the agent running setup, not part of the chart:")
    for r in rows:
        print(f"\n  {r['file']}\n    pattern: {r['pattern']}")
        for k in r.get("skipped_by", [])[:5]:
            more = f" and {len(k['changed']) - 3} more" if len(k["changed"]) > 3 else ""
            print(f"    skipped by {k['session']} on {k['date']}: {', '.join(k['changed'][:3])}{more}")
    rest = [r["file"] for r in result["suggestions"] if not r.get("changed") and "error" not in r]
    if rest:
        print("\n  No data: " + ", ".join(rest[:20]) + (f" and {len(rest) - 20} more" if len(rest) > 20 else ""))
    for r in result["suggestions"]:
        if "error" in r:
            print(f"\n  {r['file']}: {r['pattern']} isn't a valid regex ({r['error']})")


def changes(repo, pattern, session):
    """Print what a session, its subagents included, changed in matching paths: edits, and shell commands that write."""
    roots, name, rx = checkouts(repo), main_name(repo), re.compile(pattern)
    base = os.path.join(CONFIG, "projects", "*", glob.escape(session))
    cut = lambda text: text if len(text) <= 1500 else text[:1500] + " …"
    for f in glob.glob(base + ".jsonl") + glob.glob(os.path.join(base, "**", "*.jsonl"), recursive=True):
        for line in open(f, errors="ignore"):
            if '"tool_use"' not in line:
                continue
            try:
                d = json.loads(line)
            except ValueError:
                continue
            for c in (d.get("message") or {}).get("content") or []:
                if not isinstance(c, dict) or c.get("type") != "tool_use":
                    continue
                inp = c.get("input") or {}
                if c.get("name") in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
                    path = rel(inp.get("file_path") or inp.get("notebook_path") or "", roots, name)
                    if path and rx.search(path):
                        for e in inp.get("edits") or [inp]:
                            print(f"== {path}")
                            if e.get("old_string"):
                                print("- " + cut(e["old_string"]).replace("\n", "\n- "))
                            print("+ " + cut(str(e.get("new_string") or e.get("content") or e.get("new_source") or "")).replace("\n", "\n+ "))
                elif c.get("name") == "Bash":
                    cmd = str(inp.get("command", ""))
                    if any(p and rx.search(p) for p in (rel(w, roots, name) for w in shell(cmd, d.get("cwd"))[0])):
                        print("$ " + cut(cmd))


@functools.lru_cache(None)
def main_checkout(folder):
    """The main checkout a folder belongs to, also from a worktree or a folder that's gone."""
    if not os.path.exists(os.path.join(folder, ".git")):
        return None if folder in ("/", "") else main_checkout(os.path.dirname(folder))
    common = git(folder, "rev-parse", "--path-format=absolute", "--git-common-dir").strip()
    return os.path.dirname(common) if common.endswith("/.git") else toplevel(folder)


def list_repos(top, all_sessions):
    top = os.path.abspath(top)
    seen = collections.Counter()
    for s in all_sessions.values():
        seen.update({main_checkout(os.path.dirname(e)) for e in s["edits"] if e.startswith(top + "/")} - {None})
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
    if argv[:1] == ["changes"]:
        repo = toplevel(argv[1]) if len(argv) == 4 else None
        return changes(repo, *argv[2:]) if repo else sys.exit("usage: suggest.py changes REPO PATTERN SESSION")
    all_sessions = sessions(days)
    if argv[:1] == ["repos"]:
        return list_repos(argv[1] if len(argv) > 1 else ".", all_sessions)
    if argv[:1] == ["measure"]:
        repo = toplevel(argv[1]) if len(argv) > 1 else None
        if not repo:
            sys.exit("usage: suggest.py measure REPO FILE=PATTERN...")
        pairs = [a.split("=", 1) for a in argv[2:] if "=" in a]
        r = dict(measure(repo, pairs, all_sessions), days=days)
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
            listing(r)


if __name__ == "__main__":
    main(sys.argv[1:])
