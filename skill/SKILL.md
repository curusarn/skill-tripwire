---
name: skill-tripwire
description: Set up skill tripwires, so coding agents read the right skill or guide when they change the code it covers. Run it to find, from past sessions, which instructions in a repository agents ignore and which paths should trigger them, and to write the .claude/skill-tripwires file. Also use it to add or change a single tripwire, or to explain a "Skill tripwire" message.
---

# Skill tripwires

A repository's `.claude/skill-tripwires` file maps path patterns to files to read. The skill-tripwire hook watches every change an agent makes. At the first change to a matching path, it tells the agent to read that file. If the agent tries to end its turn without reading it, the hook stops it once. `~/.claude/skill-tripwires` applies to every repository.

The tools this skill uses sit next to this file: `suggest.py` (Python 3, reads only local Claude Code transcripts) and `skill-tripwires` (the template, whose header explains everything to other agents).

## Setup: find and add tripwires

Run this when the user invokes the skill without a narrower ask. The user should only have to pick repositories and confirm. Do the rest yourself.

1. **Say what you're going to do, before you run any command.** Keep it to a few sentences that cover what you'll do, what you'll read, where it goes, and that nothing changes without a yes. For example, inside a repository:

   > I'll find which of this repository's instruction files agents tend to skip, and suggest tripwires that remind them. To do that, I'll run a script on this machine that scans your Claude Code sessions from the last 30 days, in all projects. It gives me only file names, paths and counts, not the conversations. If you have a lot of sessions, the scan can take a while. Then I'll show you what I found, and I won't change anything until you confirm.
2. **Check the hook is installed.** It is if `~/.claude/hooks/skill-tripwire` exists. If it doesn't, give the user the install command from the template's header and continue.
3. **Pick repositories.**
   - Inside a git repository: set up that one.
   - Otherwise, list candidates with `python3 <this folder>/suggest.py repos .` (repositories under here, by how many recent sessions changed them). Ask which to set up, recommending the top few.
4. **Find the instruction files.** Run `python3 <this folder>/suggest.py <repo>`. It lists the repository's skills and Markdown guides, and suggests areas where past sessions give enough data. Add any other file that holds rules for one part of the code. Leave out files about a workflow rather than an area (deploying, filing issues, reviewing).
5. **Propose a pattern for each file.**
   - Read the file and work out which paths its rules apply to. Check the pattern with `git -C <repo> ls-files | grep -E '<pattern>' | head`: it should match the files the rules are about, and little else.
   - Where `suggest.py` suggested an area, compare it with yours. The data shows where sessions that read the file worked, which can include unrelated folders.
6. **Measure.** Run `python3 <this folder>/suggest.py measure <repo> '<file>=<pattern>' …` with all your pairs. For each pair it reports how many recent sessions changed matching paths (edits, and shell commands that write) and in how many the file was never read. It counts only sessions after the file was added.
7. **Show the result.** Show the chart it prints, in a code block, ranked from most to least confident. For each tripwire, add one line on what the file covers.
   - Leave out pairs with low confidence (fewer than 4 sessions) unless the user asks. List them by name below the chart.
   - A file that's rarely ignored needs no tripwire: say so instead of suggesting one.
8. **Confirm.** Ask once: "Add these N tripwires?" Offer all, some, or none.
9. **Write the file.**
   - If `.claude/skill-tripwires` doesn't exist, start from the template next to this skill, header included: it's what tells teammates' agents how the file works and how to get the hook.
   - Append the confirmed lines, aligned. Keep any lines already there.
10. **Offer to add this skill to the repository** as `.claude/skills/skill-tripwire/` (copy this folder). Teammates' agents can then run setup and measure without installing anything. Recommend it for shared repositories.
11. **Finish.** Tell the user to commit `.claude/skill-tripwires`, plus the skill if they added it. Teammates' agents will see the header and suggest the one-command install to them.

## When you get a "Skill tripwire" message

Read the file it names, follow it for the rest of the change, and review your diff against it before you finish. Reading it once is enough for the whole session.

## Adding or changing one tripwire

Add a line to `.claude/skill-tripwires`: an extended regex over repo-relative paths, whitespace, then the file to read (relative to the repository root, absolute, or `~/`). Repeat a line for one file over several areas. Check the pattern with `git ls-files | grep -E`. If the file doesn't exist yet, start from the template next to this skill.

## Checking how tripwires do

Every reminder, block, and what the agent did next goes to `~/.local/state/skill-tripwire/log.jsonl`. Events are `remind`, `already-loaded`, `loaded-after`, `stop-block` and `ignored`. To compare with before, run `measure` with `--days`.
