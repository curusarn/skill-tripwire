# skill-tripwire

Make coding agents read the right skill when they touch the code it covers.

<p align="center"><img src="docs/tripwire.png" width="640" alt="The Claude app icon, with arms and legs, reaches for a folder; a rope from the folder holds an anvil labelled SKILL.md over its head"></p>

## Install

```bash
curl -fsSL https://raw.githubusercontent.com/curusarn/skill-tripwire/main/install.sh | bash
```

Then, in Claude Code, run the skill:

```text
/skill-tripwire
```

It looks at the repository you're in, or asks which ones to set up when you're above several. It finds the skills and guides in them, and measures from your past sessions how often agents changed the code each one covers without reading it. You get a chart, for example:

```text
shop: how often agents changed the code without reading its guide, last 30 days

  product-copy (skill)    █████████████████░░░  83%  15 of 18 sessions, high confidence
  docs/API_GUIDELINES.md  ██████████░░░░░░░░░░  50%  9 of 18 sessions, high confidence
  docs/TESTING.md         ██░░░░░░░░░░░░░░░░░░  10%  2 of 20 sessions, high confidence
```

For each guide agents skipped, it reads what those sessions changed and compares that with the guide's rules. It suggests a tripwire only where a change broke a rule, and shows you which change and which rule. If nothing would help, it says so.

You confirm, and it writes `.claude/skill-tripwires`. Commit that file. Teammates' agents read its header, notice when they don't have the hook, and suggest the same one-line install to their users.

The installer:
- puts the hook in `~/.claude/hooks/skill-tripwire` and registers it in `~/.claude/settings.json`, leaving your other settings as they are;
- puts the skill in `~/.claude/skills/skill-tripwire/`.

Restart running sessions to pick it up. Run the command again to update, or with `-s -- --uninstall` after `bash` to remove it. The hook does nothing in a repository without a tripwire file, and quits quietly when something it needs is missing.

## What it is

Coding agents have skills, the written know-how for one part of the code: how tool descriptions are worded, how the API is designed, how product copy reads. The agent is supposed to load a skill when it works on that part, but often it doesn't. It edits the file from memory and ships something the skill would have caught.

A skill tripwire ties paths in a repository to the file that says how to work on them. When a [Claude Code](https://code.claude.com/docs/en/overview) agent changes a matching file, the tripwire tells it to read that file and check its change against it. If the agent tries to end its turn without reading it, the tripwire stops it once and asks again.

```text
agent edits app/tools/search.rb
  → Skill tripwire: you changed app/tools/search.rb, which matches ^app/tools/ in
    .claude/skill-tripwires. Read .claude/skills/tool-descriptions/SKILL.md now and
    follow it for the rest of this change. Before you call the change done, review
    your diff against it.
```

The hook is one bash script that needs only git, grep, awk and sed.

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

## The tripwire file

The skill writes it for you; to write it by hand, copy [`skill-tripwires`](skill-tripwires) to `.claude/skill-tripwires` and add lines under its header:

```text
^app/tools/                      .claude/skills/tool-descriptions/SKILL.md
^config/locales/|^app/views/     docs/WRITING_STYLE.md
```

Or ask an agent: "add a skill tripwire so changes to app/tools read our tool-descriptions skill".

Each line is a path pattern, then the file to read:
- **The pattern** is an extended regex over paths relative to the repository root. It can't contain spaces; use `[ ]` for one.
- **The file** is relative to the repository root, absolute, or starts with `~/`. It can be any Markdown file: a skill's `SKILL.md`, a style guide, a design doc.
- **Repeating lines**: to tie one file to several areas, or several files to one area, repeat the line.

The template's header explains the format and the hook, so any agent that opens the file knows how to use it. Commit the file, and every teammate who installed skill-tripwire gets the same tripwires.

Tripwires in `~/.claude/skill-tripwires` apply to every repository. Set `SKILL_TRIPWIRE_GLOBAL` to use another file.

## What it does

- **On a change** (Edit, Write, NotebookEdit, or a Bash command that changes files): at the first change to a path a line matches, the hook tells the agent to read that line's file, unless the session already read it. It reminds once per file.
- **On Stop**: if the session changed a matching path and never read the file, the hook blocks the stop once with the same instruction. The second time, it lets the agent stop.
- **What counts as read**: a tool call (Read, or a Bash command such as `cat`) whose path or command names the file. For a skill's `SKILL.md`, running the Skill tool on that skill also counts. Subagents' reads count too.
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

The tests run the hook and the installer against throwaway repositories and settings. They pass under the stock macOS bash 3.2 and under bash 5.

## License

MIT
