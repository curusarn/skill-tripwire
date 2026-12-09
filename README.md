# skill-tripwire

Coding agents have skills, the written know-how for one part of the code: how tool descriptions are worded, how the API is designed, how product copy reads. The agent is supposed to load a skill when it works on that part, but often it doesn't. It edits the file from memory and ships something the skill would have caught.

A skill tripwire ties an area of a repository to the skills that cover it. When a [Claude Code](https://code.claude.com/docs/en/overview) agent changes a file in that area, the tripwire tells it to load those skills and check its change against them. If the agent tries to finish without loading them, the tripwire stops it once and asks again.

```text
you changed app/tools/search.rb
  → Skill tripwire tool-text: you changed app/tools/search.rb, an area it covers.
    Tool descriptions cost agents tokens on every call. Load its skills now and
    follow them for the rest of this change: tool-text. If the Skill tool does not
    list one, read the SKILL.md in its folder (…). Before you call the change done,
    review your diff against it.
```

It is one bash script with no dependencies beyond git, grep, awk and sed.

## Does it work?

We ran tripwires for a week on a team's coding agents across four production repositories. We compared the trial with the agents' transcripts from the weeks before any tripwire existed, for the two skills that existed then.

| Agents that changed a skill's area | Before tripwires | With tripwires |
|---|---|---|
| Loaded the skill on their own, before the change | 19 of 35 (54%) | 16 of 22 (73%) |
| Loaded it on their own, later | 3 of 35 | not visible |
| Loaded it after the tripwire's reminder | – | 4 |
| Loaded it after the tripwire stopped them | – | 2 |
| **Never loaded it** | **13 of 35 (37%)** | **0 of 22** |

For two newer skills, which came with their tripwires, 42 of 64 agents loaded the skill only after a tripwire stepped in. Across all four skills, a tripwire stepped in for 53 of 86 agents, and 48 of them then loaded the skill.

The samples are small, and we didn't measure whether loading the skill changed the code the agents shipped.

## Setup

1. Copy `skill-tripwire` into the repository, as `.claude/hooks/skill-tripwire`, and make it executable.
2. Register it in the repository's `.claude/settings.json`:

```json
{
  "hooks": {
    "PreToolUse": [
      { "matcher": "Bash", "hooks": [{ "type": "command", "command": "\"$CLAUDE_PROJECT_DIR\"/.claude/hooks/skill-tripwire", "timeout": 60 }] }
    ],
    "PostToolUse": [
      { "matcher": "Edit|Write|NotebookEdit|Bash", "hooks": [{ "type": "command", "command": "\"$CLAUDE_PROJECT_DIR\"/.claude/hooks/skill-tripwire", "timeout": 60 }] }
    ],
    "Stop": [
      { "hooks": [{ "type": "command", "command": "\"$CLAUDE_PROJECT_DIR\"/.claude/hooks/skill-tripwire", "timeout": 60 }] }
    ]
  }
}
```

To use it for all your projects instead, put the script anywhere and register it the same way in `~/.claude/settings.json`, with its absolute path. Don't do both, or every reminder comes twice.

3. Add a tripwire.

## Tripwires

Each tripwire is a file `.claude/tripwires/<name>.md`:

```markdown
---
paths: ^app/tools/|^config/locales/
skills: tool-text
---
Tool descriptions cost agents tokens on every call, so their length follows how often agents call the tool.
```

- `paths:` is an extended regex matched against file paths relative to the repository root.
- `skills:` lists the skills to load, separated by commas. A skill counts as loaded once the agent, or one of its subagents, runs the Skill tool on it or reads its `SKILL.md`.
- `read:` names files to read instead of, or as well as, skills, such as `API_GUIDELINES.md`. A file counts as read once a tool's file path or command names it.
- The body says why the area needs the skill. It goes into the message the agent gets, so keep it to a sentence or two.

Tripwires in `~/.claude/tripwires/` apply to every repository. Set `SKILL_TRIPWIRE_GLOBAL` to use another folder.

## What it does

- **On a change** (Edit, Write, NotebookEdit, or a Bash command that changes files): at the first change in a tripwire's area, if the skills aren't loaded yet, it adds the reminder to the agent's context. Each tripwire reminds once per session.
- **On Stop**: if the session changed files in a tripwire's area and never loaded its skills, it blocks the stop once with the same instruction. The second time, it lets the agent stop.
- **What counts as the session's change**:
  - Counted: files it edited, files that changed after it arrived (such as generated files), and commits it made.
  - Not counted: changes already in the checkout when it arrived, and the default branch merged or rebased in.
  - During an unfinished merge, rebase or cherry-pick, it stays quiet.
- **The log**: every reminder, block, and what the agent did next goes to `skill-tripwire/log.jsonl` under `$XDG_STATE_HOME` (by default `~/.local/state`), one JSON line each. Events are `remind`, `already-loaded`, `loaded-after`, `stop-block` and `ignored`. Set `SKILL_TRIPWIRE_LOG=/dev/null` to turn it off.

A Stop check lists the changed files in each repository the session touched. With many large checkouts that can take a few seconds, hence the 60-second timeout.

## Tests

```bash
tests/run.sh
```

The tests run the hook against throwaway repositories, and pass under the stock macOS bash 3.2 and under bash 5.

## License

MIT
