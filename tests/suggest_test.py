#!/usr/bin/env python3
"""suggest.py: what counts as changing a file and as reading one, and the chart, on made-up transcripts."""
import json, os, subprocess, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(HERE, "..", "skill"))
import suggest

ago = lambda days: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - days * 86400))
NOW = ago(1)
failed = 0


def check(name, got, want):
    global failed
    failed += got != want
    print("ok  " if got == want else "FAIL", name, "" if got == want else f"\n  got  {got}\n  want {want}")


def writes(cmd):
    return suggest.shell(cmd, "/r")[0]


def unit():
    check("a command that only reads changes nothing", suggest.shell("grep x schema/a.rb 2>/dev/null | head 2>&1", "/r"), ([], []))
    check("a redirect changes only its target", writes("cat a/b.rb > c/d.rb"), ["/r/c/d.rb"])
    check("cd is followed", writes("cd cli && sed -i '' 's|a|b/c.rs|' src/main.rs"), ["/r/cli/src/main.rs"])
    check("separators in quotes don't split", writes("sed -i '' 's|x (;&) `{}` |y|' src/mod.rs && git diff"), ["/r/src/mod.rs"])
    check("a script that writes changes its paths", writes("python3 - <<'EOF'\np='src/a.rs'\ns=open(p).read()\nold='''f(\"n\", \"src/main.rs\")'''\nopen(p,'w').write(s)\nEOF\necho x"), ["/r/src/a.rs"])
    check("a script that reads changes nothing", writes("python3 - <<'EOF'\nprint(open('src/a.rs').read())\nEOF"), [])
    check("a script's read isn't a change", writes("python3 - <<'EOF'\na=open('a/in.json').read()\nopen('b/out.json','w').write(a)\nEOF"), ["/r/b/out.json"])
    check("text in a heredoc isn't a command", writes("cat > docs/a.md <<'E'\nfoo > bar.rb\nE"), ["/r/docs/a.md"])
    check("committing a guide isn't reading it", suggest.shell("git add GUIDE.md && git commit -m 'x > y.md'", "/r"), ([], []))
    check("cat reads a guide", suggest.shell("cat GUIDE.md | head", "/r")[1], ["/r/GUIDE.md"])
    check("a path with a variable still names the guide", suggest.shell("cat $D/docs/GUIDE.md", "/r")[1], ["$D/docs/GUIDE.md"])
    for path, want in (("/x/app/src/a.rb", "src/a.rb"), ("/x/app/.worktrees/gone/src/a.rb", "src/a.rb"), ("/x/app/.claude/worktrees/gone/src/a.rb", "src/a.rb"),
                       ("/x/app-worktrees/gone/src/a.rb", "src/a.rb"), ("/x/other/src/a.rb", None)):
        check(f"path in the repository: {path}", suggest.rel(path, ["/x/app"], "app"), want)


def end_to_end():
    with tempfile.TemporaryDirectory() as tmp:
        tmp = os.path.realpath(tmp)
        repo, config = os.path.join(tmp, "app"), os.path.join(tmp, "config")
        os.makedirs(repo); os.makedirs(os.path.join(config, "projects", "p"))
        git = lambda *a, **k: subprocess.run(["git", "-C", repo, "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True, capture_output=True, **k)
        open(os.path.join(repo, "GUIDE.md"), "w").write("rules")
        git("init", "-q"); git("add", "."); git("commit", "-qm", "x", env={**os.environ, "GIT_AUTHOR_DATE": ago(20)})

        def session(sid, *calls, t=NOW, sub=None):
            path = os.path.join(config, "projects", "p", *([sid, "subagents", sub] if sub else [sid])) + ".jsonl"
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "a") as f:
                for name, inp in calls:
                    f.write(json.dumps({"sessionId": sid, "timestamp": t, "cwd": repo, "message": {"content": [{"type": "tool_use", "name": name, "input": inp}]}}) + "\n")
                f.write('{"broken "tool_use"\n')

        edit = lambda p: ("Edit", {"file_path": f"{repo}/{p}", "old_string": "a", "new_string": "b"})
        read = ("Read", {"file_path": f"{repo}/GUIDE.md"})
        session("read", read, edit("src/a.rb"))
        session("read-by-subagent", edit("src/a.rb")); session("read-by-subagent", read, sub="agent-1")
        session("skipped", edit(".worktrees/gone/src/b.rb"))
        session("only-looked", ("Bash", {"command": "grep x src/a.rb 2>/dev/null"}))
        session("elsewhere", edit("docs/a.txt"))
        session("before-the-guide", edit("src/a.rb"), t=ago(25))
        session("long-ago", edit("src/a.rb"), t=ago(40))
        session("read-long-ago", edit("src/a.rb")); session("read-long-ago", read, t=ago(60), sub="agent-2")
        os.utime(os.path.join(config, "projects", "p", "read-long-ago", "subagents", "agent-2.jsonl"), (0, 0))
        env = {**os.environ, "CLAUDE_CONFIG_DIR": config}
        run = lambda *a: subprocess.run([sys.executable, "-B", os.path.join(HERE, "..", "skill", "suggest.py"), *a], capture_output=True, text=True, env=env).stdout
        out = run("measure", repo, "GUIDE.md=^src/")
        check("measure counts 1 of 4", "25%  1 of 4 sessions, medium confidence" in out, True)
        check("measure names the session that skipped", f"skipped by skipped on {NOW[:10]}: src/b.rb" in out, True)
        check("changes shows what it changed", run("changes", repo, "^src/", "skipped"), "== src/b.rb\n- a\n+ b\n")
        check("repos counts sessions, worktrees as their repository", run("repos", tmp).split(), ["6", repo])
        check("the guide is listed with how many read it", "GUIDE.md: read in 3 sessions" in run(repo), True)


if __name__ == "__main__":
    unit()
    end_to_end()
    sys.exit(bool(failed))
