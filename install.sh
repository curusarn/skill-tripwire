#!/usr/bin/env bash
# Installs skill-tripwire for every Claude Code project on this machine: the hook goes to
# ~/.claude/hooks/skill-tripwire and is registered in ~/.claude/settings.json, and the skill-tripwire skill,
# which teaches agents to add tripwires, goes to ~/.claude/skills/skill-tripwire/. Running it again updates it.
#   curl -fsSL https://raw.githubusercontent.com/curusarn/skill-tripwire/main/install.sh | bash
#   curl -fsSL https://raw.githubusercontent.com/curusarn/skill-tripwire/main/install.sh | bash -s -- --uninstall
set -eu
base="https://raw.githubusercontent.com/curusarn/skill-tripwire/main"
dir="${CLAUDE_CONFIG_DIR:-$HOME/.claude}"
hook="$dir/hooks/skill-tripwire"
skill="$dir/skills/skill-tripwire/SKILL.md"
skilldir="$(dirname "$skill")"
settings="$dir/settings.json"
fail() { echo "skill-tripwire: $*" >&2; exit 1; }

command -v python3 >/dev/null || fail "needs python3 to edit $settings; nothing was changed."

# Registers the hook in settings.json (or, with --uninstall, removes it), leaving every other setting as it is.
register() {
  python3 - "$settings" "$hook" "$1" <<'EOF'
import json, os, sys
path, hook, mode = sys.argv[1:]
try:
    settings = json.load(open(path)) if os.path.exists(path) and os.path.getsize(path) else {}
except ValueError as e:
    sys.exit(f"skill-tripwire: {path} isn't valid JSON ({e}); nothing was changed.")
hooks = settings.setdefault("hooks", {})
for event in list(hooks):
    groups = []
    for g in hooks[event]:
        g["hooks"] = [h for h in g.get("hooks", []) if "skill-tripwire" not in h.get("command", "")]
        if g["hooks"]:
            groups.append(g)
    hooks[event] = groups
    if not groups:
        del hooks[event]
if mode == "install":
    cmd = {"type": "command", "command": f'"{hook}"', "timeout": 60}
    for event, matcher in [("PreToolUse", "Bash"), ("PostToolUse", "Edit|Write|MultiEdit|NotebookEdit|Bash"), ("Stop", None)]:
        group = {"hooks": [cmd]}
        if matcher:
            group = {"matcher": matcher, **group}
        hooks.setdefault(event, []).append(group)
if not hooks:
    del settings["hooks"]
tmp = path + ".tmp"
with open(tmp, "w") as f:
    json.dump(settings, f, indent=2)
    f.write("\n")
os.replace(tmp, path)
EOF
}

if [ "${1:-}" = --uninstall ]; then
  [ -f "$settings" ] && register uninstall
  rm -f "$hook" "$skill" "$skilldir/suggest.py" "$skilldir/skill-tripwires"; rmdir "$skilldir" 2>/dev/null || true
  echo "skill-tripwire: removed. Tripwire files in your repositories stay, and do nothing without the hook."
  exit 0
fi

# Copies <path in this project> to <target>: from the clone this runs in, else downloaded.
here="$(cd "$(dirname "${BASH_SOURCE[0]:-.}")" 2>/dev/null && pwd)"
fetch() {
  if [ -f "$here/install.sh" ] && [ -f "$here/$1" ]; then
    cp "$here/$1" "$2.tmp"
  else
    command -v curl >/dev/null || fail "needs curl to download $1; nothing was changed."
    curl -fsSL "$base/$1" -o "$2.tmp" || { rm -f "$2.tmp"; fail "couldn't download $base/$1; nothing was changed."; }
  fi
}
if [ -s "$settings" ]; then
  python3 -c 'import json, sys; json.load(open(sys.argv[1]))' "$settings" 2>/dev/null || fail "$settings isn't valid JSON; nothing was changed."
fi
mkdir -p "$dir/hooks" "$(dirname "$skill")"
fetch skill-tripwire "$hook"; fetch skill/SKILL.md "$skill"
fetch skill/suggest.py "$skilldir/suggest.py"; fetch skill-tripwires "$skilldir/skill-tripwires"
chmod +x "$hook.tmp" && mv "$hook.tmp" "$hook" && mv "$skill.tmp" "$skill"
mv "$skilldir/suggest.py.tmp" "$skilldir/suggest.py" && mv "$skilldir/skill-tripwires.tmp" "$skilldir/skill-tripwires"
register install
echo "skill-tripwire: installed the hook in $hook (registered in $settings) and the skill in $skill."
echo "Next: in Claude Code, run the skill-tripwire skill (type /skill-tripwire). It finds instructions agents ignore and sets up tripwires for them."
echo "Claude Code sessions that are already running pick it up after a restart."
