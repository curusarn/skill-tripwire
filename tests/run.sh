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
kind() { case "$1" in *'"decision":"block"'*'Skill tripwire tool-text:'*) echo block ;; *'Skill tripwire tool-text:'*) echo remind ;; '') echo none ;; *) echo "other: $1" ;; esac; }
log() { grep -c "\"session\":\"$1\",\"event\":\"$2\"" "$XDG_STATE_HOME/skill-tripwire/log.jsonl" 2>/dev/null; }
mk() {
  git init -q -b main "$W/$1"; mkdir -p "$W/$1/.claude/tripwires" "$W/$1/app/tools"
  printf -- '---\npaths: ^app/tools/\nskills: tool-text\n---\nTool descriptions cost tokens on every call.\n' > "$W/$1/.claude/tripwires/tool-text.md"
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

mk r7; mkdir -p "$W/global"; git -C "$W/r7" rm -q .claude/tripwires/tool-text.md; git -C "$W/r7" commit -qm none
printf -- '---\npaths: ^app/tools/\nskills: tool-text\n---\nGlobal.\n' > "$W/global/tool-text.md"
check "global tripwire applies to every repository" "$(kind "$(edit s7 "$W/r7/app/tools/t.rb")")" remind
rm "$W/global/tool-text.md"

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
git init -q -b main "$W/empty"; mkdir -p "$W/empty/.claude/tripwires" "$W/empty/app/tools"
cp "$W/r1/.claude/tripwires/tool-text.md" "$W/empty/.claude/tripwires/"
pre s11 "$W/empty" "git add -A && git commit -qm first"; echo x > "$W/empty/app/tools/t.rb"
( cd "$W/empty" && git add -A && git commit -qm first )
check "no commits yet, committed through Bash: reminded" "$(kind "$(post s11 "$W/empty" "git add -A && git commit -qm first")")" remind

[ "$fails" = 0 ] && echo "all passed" || { echo "$fails failed"; exit 1; }
