---
name: skill-tripwire
description: Add, change or explain skill tripwires, the .claude/skill-tripwires file that makes coding agents read a skill or guide when they change matching paths. Use when you create a skill or guide that covers one part of a repository, when asked to make agents follow a guide in some area, or when a "Skill tripwire" message appears and you need to know what it means.
---

# Skill tripwires

A repository's `.claude/skill-tripwires` file maps path patterns to files to read. A hook (installed with skill-tripwire) watches every change an agent makes. At the first change to a matching path, it tells the agent to read that file and review the change against it. If the agent tries to finish without reading it, the hook stops it once. `~/.claude/skill-tripwires` applies to every repository.

## When you get a "Skill tripwire" message

Read the file it names, follow it for the rest of the change, and review your diff against it before you finish. Reading it once is enough for the whole session.

## Adding a tripwire

1. Find the file that holds the know-how: a skill's `SKILL.md`, a style guide, a design doc.
2. Find the paths it covers, relative to the repository root: the folders and file types where that work happens.
3. Add a line to `.claude/skill-tripwires`: an extended regex for the paths, whitespace, then the file. If the file doesn't exist yet, copy the template from https://github.com/curusarn/skill-tripwire (its header explains the format to the next agent) and add your line below it.

```
^app/tools/                      .claude/skills/tool-descriptions/SKILL.md
^config/locales/|^app/views/     docs/WRITING_STYLE.md
```

- The pattern can't contain spaces; use `[ ]` for one. Anchor it with `^`.
- The file is relative to the repository root, absolute, or starts with `~/`.
- Repeat a line for one file over several areas, or several files over one area.
- Keep patterns narrow. A tripwire that fires on most changes trains agents to ignore it.

## Checking it

Run `git ls-files | grep -E '<pattern>'` to see which files a pattern covers. Every reminder, block, and what the agent did next is logged to `~/.local/state/skill-tripwire/log.jsonl`.
