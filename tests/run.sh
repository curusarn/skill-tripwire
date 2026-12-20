#!/usr/bin/env bash
# Runs the hook against throwaway repositories with made-up hook inputs. Usage: tests/run.sh
T=$(cd "$(dirname "$0")" && pwd); H="$T/../skill-tripwire"
W=$(mktemp -d); trap 'rm -rf "$W"' EXIT
export TMPDIR="$W/tmp" XDG_STATE_HOME="$W/state" SKILL_TRIPWIRE_GLOBAL="$W/global" PATH="$T/bin:$PATH"
unset SKILL_TRIPWIRE_LOG; mkdir -p "$TMPDIR"
git() { command git -c user.name=t -c user.email=t@t "$@"; }
fails=0
hook() { printf '%s' "$1" | "$H"; }
pre() { hook "{\"session_id\":\"$1\",\"hook_event_name\":\"PreToolUse\",\"tool_name\":\"Bash\",\"cwd\":\"$2\",\"tool_input\":{\"command\":\"$3\"}}"; }
post() { hook "{\"session_id\":\"$1\",\"hook_event_name\":\"PostToolUse\",\"tool_name\":\"Bash\",\"cwd\":\"$2\",\"tool_input\":{\"command\":\"$3\"}}"; }
edit() { hook "{\"session_id\":\"$1\",\"hook_event_name\":\"PostToolUse\",\"tool_name\":\"Edit\",\"cwd\":\"/\",\"transcript_path\":\"$W/$1.jsonl\",\"tool_input\":{\"file_path\":\"$2\"}}"; }
stop() { hook "{\"session_id\":\"$1\",\"hook_event_name\":\"Stop\",\"transcript_path\":\"$W/$1.jsonl\"}"; }
skill() { printf '{"type":"assistant","message":{"content":[{"type":"tool_use","name":"Skill","input":{"skill":"%s"}}]}}\n' "$2" >> "$W/$1.jsonl"; }
check() { if [ "$2" = "$3" ]; then echo "ok   $1"; else echo "FAIL $1: got [$2] want [$3]"; fails=$((fails + 1)); fi; }
kind() { case "$1" in *'"decision":"block"'*'Skill tripwire:'*'SKILL.md'*) echo block ;; *'Skill tripwire:'*'SKILL.md'*) echo remind ;; '') echo none ;; *) echo "other: $1" ;; esac; }
log() { grep -c "\"session\":\"$1\",\"event\":\"$2\"" "$XDG_STATE_HOME/skill-tripwire/log.jsonl" 2>/dev/null; }
mk() {
  git init -q -b main "$W/$1"; mkdir -p "$W/$1/.claude" "$W/$1/app/tools"
  { cat "$T/../skill-tripwires"; printf '^app/tools/   .claude/skills/tool-text/SKILL.md\nno-file-here\n'; } > "$W/$1/.claude/skill-tripwires"
  echo a > "$W/$1/a.md"; git -C "$W/$1" add -A; git -C "$W/$1" commit -qm init
}

mk r1
check "change in the area: reminded" "$(kind "$(edit s1 "$W/r1/app/tools/t.rb")")" remind
echo x > "$W/r1/app/tools/t.rb"
check "stop without loading the skill: blocked" "$(kind "$(stop s1)")" block
check "the block is logged" "$(log s1 stop-block)" 1
check "second stop: passes" "$(kind "$(stop s1)")" none
check "ignoring it is logged" "$(log s1 ignored)" 1

mk r2; edit s2 "$W/r2/a.md" >/dev/null; echo b > "$W/r2/a.md"
check "change outside the area: stop passes" "$(kind "$(stop s2)")" none

mk r3; skill s3 tool-text
check "skill already loaded: no reminder" "$(kind "$(edit s3 "$W/r3/app/tools/t.rb")")" none
check "already-loaded is logged" "$(log s3 already-loaded)" 1

mk r4; edit s4 "$W/r4/app/tools/t.rb" >/dev/null; echo x > "$W/r4/app/tools/t.rb"; skill s4 tool-text
check "skill loaded after the reminder: stop passes" "$(kind "$(stop s4)")" none
check "loaded-after is logged" "$(log s4 loaded-after)" 1

check "Bash outside any repository with tripwires: silent" "$(post s5 / ls)" ""

mk r6; pre s6 "$W/r6" "touch app/tools/u.rb"; touch "$W/r6/app/tools/u.rb"
check "Bash change in the area: reminded" "$(kind "$(post s6 "$W/r6" "touch app/tools/u.rb")")" remind

mk r7; git -C "$W/r7" rm -q .claude/skill-tripwires; git -C "$W/r7" commit -qm none
check "no config: silent" "$(kind "$(edit s7a "$W/r7/app/tools/t.rb")")" none
printf '^app/tools/ ~/.claude/skills/tool-text/SKILL.md\n' > "$W/global"
check "global config applies to every repository" "$(kind "$(edit s7 "$W/r7/app/tools/t.rb")")" remind
rm "$W/global"

# A file to read outside the skills: counts once the session read it.
mk r12; printf '^docs/ docs/STYLE.md\n' >> "$W/r12/.claude/skill-tripwires"
mkdir -p "$W/r12/docs"; echo x > "$W/r12/docs/a.md"; out=$(edit s12 "$W/r12/docs/a.md")
names() { case "$1" in *'docs/a.md'*'^docs/'*'Read docs/STYLE.md'*) echo yes ;; *) echo "$1" ;; esac; }
check "reminder names the changed path and the file to read" "$(names "$out")" yes
printf '{"type":"assistant","message":{"content":[{"type":"tool_use","name":"Read","input":{"file_path":"%s"}}]}}\n' "$W/r12/docs/STYLE.md" >> "$W/s12.jsonl"
check "file read after the reminder: stop passes" "$(stop s12)" ""

# Merging main's change in the area is not the session's change.
mk r8; ( cd "$W/r8" && git checkout -qb feat && echo mine > a.md && git commit -qam mine && git checkout -q main \
  && echo theirs > a.md && echo x > app/tools/m.rb && git add -A && git commit -qm main && git checkout -q feat )
pre s8 "$W/r8" "git merge main"; ( cd "$W/r8" && git merge -q main >/dev/null 2>&1 )
check "unfinished merge: silent" "$(post s8 "$W/r8" "git merge main")" ""
( cd "$W/r8" && echo r > a.md && git add a.md && git commit -qm merged )
check "after the merge commit: silent" "$(post s8 "$W/r8" "git commit")" ""

# A Stop killed by its timeout after deciding to block r9 (while a slow repository is still being read)
# never reached the agent, so it must not count: the next Stop blocks again.
mk r9; mk slow; edit s9 "$W/r9/app/tools/t.rb" >/dev/null; echo x > "$W/r9/app/tools/t.rb"
edit s9 "$W/slow/a.md" >/dev/null; echo y > "$W/slow/a.md"
printf '%s' "{\"session_id\":\"s9\",\"hook_event_name\":\"Stop\",\"transcript_path\":\"$W/s9.jsonl\"}" | SLOWGIT=1 "$H" >/dev/null 2>&1 &
pid=$!; sleep 1; kill "$pid" 2>/dev/null; wait "$pid" 2>/dev/null
check "killed stop logs no block" "$(log s9 stop-block)" 0
check "next stop blocks" "$(kind "$(stop s9)")" block

mk "with space"
check "repository path with a space: reminded" "$(kind "$(edit s10 "$W/with space/app/tools/t.rb")")" remind

# A repository with no commits yet: a file committed through Bash in the area still counts.
git init -q -b main "$W/empty"; mkdir -p "$W/empty/.claude" "$W/empty/app/tools"
cp "$W/r1/.claude/skill-tripwires" "$W/empty/.claude/"
pre s11 "$W/empty" "git add -A && git commit -qm first"; echo x > "$W/empty/app/tools/t.rb"
( cd "$W/empty" && git add -A && git commit -qm first )
check "no commits yet, committed through Bash: reminded" "$(kind "$(post s11 "$W/empty" "git add -A && git commit -qm first")")" remind

mk r13; pre s13 "$W/r13" "touch app/tools/z.rb"; touch "$W/r13/app/tools/z.rb"
check "read-only Bash command: skips the check" "$(post s13 "$W/r13" "git status && ls app | grep z")" ""
check "changing command after a read-only one: reminded" "$(kind "$(post s13 "$W/r13" "ls && make build")")" remind

# The installer: registers once in settings.json, keeps other settings, updates in place, uninstalls cleanly.
C="$W/claude"; mkdir -p "$C"; printf '{"model":"x","hooks":{"Stop":[{"hooks":[{"type":"command","command":"other"}]}]}}' > "$C/settings.json"
CLAUDE_CONFIG_DIR="$C" "$T/../install.sh" >/dev/null; CLAUDE_CONFIG_DIR="$C" "$T/../install.sh" >/dev/null
check "install: hook and skill copied" "$([ -x "$C/hooks/skill-tripwire" ] && [ -f "$C/skills/skill-tripwire/SKILL.md" ] && [ -f "$C/skills/skill-tripwire/suggest.py" ] && [ -f "$C/skills/skill-tripwire/skill-tripwires" ] && echo yes)" yes
check "install twice: registered once per event" "$(grep -o 'hooks/skill-tripwire' "$C/settings.json" | wc -l | tr -d ' ')" 3
check "install: other settings kept" "$(grep -c '"other"\|"model"' "$C/settings.json")" 2
CLAUDE_CONFIG_DIR="$C" "$T/../install.sh" --uninstall >/dev/null
check "uninstall: hook entries, hook and skill removed" "$(grep -c skill-tripwire "$C/settings.json"; ls "$C/hooks" "$C/skills" | grep -c skill-tripwire)" "0
0"
check "uninstall: other settings kept" "$(grep -c '"other"\|"model"' "$C/settings.json")" 2
printf '{bad' > "$C/settings.json"; rm -rf "$C/hooks" "$C/skills"
check "invalid settings.json: install fails, file untouched" "$(CLAUDE_CONFIG_DIR="$C" "$T/../install.sh" >/dev/null 2>&1; echo "$? $(cat "$C/settings.json") $(ls "$C" | tr '\n' ' ')")" "1 {bad settings.json "

# suggest.py: its counts and chart.
python3 "$T/suggest_test.py" || fails=$((fails + 1))

[ "$fails" = 0 ] && echo "all passed" || { echo "$fails failed"; exit 1; }
