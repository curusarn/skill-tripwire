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

   > I'll check whether agents skip any of this repository's guides when they change the code those cover, and whether a tripwire would help. A script on this machine scans your Claude Code sessions from the last 30 days, in all projects, and gives me file names, paths and counts. Where a guide was skipped, I'll also read what those sessions changed, to see what went wrong. If you have a lot of sessions, the scan can take a while. Then I'll show you a chart and the case for each tripwire worth adding, if any. I won't change anything until you confirm.
2. **Check what's there.** The hook is installed if `~/.claude/hooks/skill-tripwire` exists. If it doesn't, give the user the install command from the template's header and continue. Also look for anything that already makes agents read a guide: an existing `.claude/skill-tripwires`, other hooks in `.claude/` or `~/.claude/settings.json`. Measure a guide that's already covered, but don't suggest it again.
3. **Pick repositories.**
   - Inside a git repository: set up that one.
   - Otherwise, list candidates with `python3 <this folder>/suggest.py repos .` (repositories under here, by how many recent sessions changed them). Ask which to set up, recommending the top few.
4. **Find the instruction files.** Run `python3 <this folder>/suggest.py <repo>`. It lists the repository's skills and Markdown guides, how many sessions read each, and where those sessions worked. Add any other file that holds rules for one part of the code. Leave out files about a workflow rather than an area (deploying, filing issues, reviewing).
5. **Work out a pattern for each file.**
   - Read the file and work out which paths its rules apply to. Check the pattern with `git -C <repo> ls-files | grep -E '<pattern>' | head`: it should match the files the rules are about, and little else.
   - The areas `suggest.py` printed are hints: they can include unrelated folders.
6. **Measure.** Run `python3 <this folder>/suggest.py measure <repo> '<file>=<pattern>' …` with all your pairs. It prints a bar chart of how often sessions changed matching paths without ever reading the file, and lists the sessions that skipped it. It counts only sessions after the file was added.
7. **Decide which tripwires would help.** Take the files with medium or high confidence that at least 2 sessions skipped. For each, see what those sessions did: `python3 <this folder>/suggest.py changes <repo> '<pattern>' <session>` prints what one changed in matching paths. Compare the changes of up to 3 sessions with the file's rules.
   - Suggest a tripwire only if you find a rule in the file that such a change broke, or a mistake the file would have prevented. Check that the rule was in the file at the time, and that the agent didn't fix it later in the session.
   - If the changes follow the rules anyway, don't suggest it: the agents didn't need the reminder.
8. **Show the chart, make the case and ask, all in one message that ends your turn.** Don't use a question dialog or any other tool after it: Claude Code shortens a message that a tool call follows to a one-line summary, so the user would never see the chart. They don't see the output of your commands either. The message holds:
   - **The chart**, copied from `measure` into a code block, every row. Show it even when you suggest nothing.
   - **The case for each tripwire you suggest**: what the file protects, what a session that skipped it got wrong (the date, the changed file, and the rule it broke, quoted), what that led to or could have, and how strong the evidence is. Say it plainly when it's only a few sessions.
   - **One line for each other file in the chart**: why it gets no tripwire.
   - **The question**, last: which of the tripwires to add, and whether to also copy this skill into the repository as `.claude/skills/skill-tripwire/`, so teammates' agents can run setup and measure without installing anything. Recommend the copy for shared repositories. Say what to reply, such as "yes" for all of it.

   If no tripwire would clearly help, say so and stop there: no question, no file.
9. **Write the file.**
   - If `.claude/skill-tripwires` doesn't exist, start from the template next to this skill, header included: it's what tells teammates' agents how the file works and how to get the hook.
   - Append the confirmed lines, aligned. Keep any lines already there.
10. **Copy this folder** to `.claude/skills/skill-tripwire/` in the repository if they said yes to that.
11. **Finish.** Tell the user to commit `.claude/skill-tripwires`, plus the skill if they added it. Teammates' agents will see the header and suggest the one-command install to them.

## When you get a "Skill tripwire" message

Read the file it names, follow it for the rest of the change, and review your diff against it before you finish. Reading it once is enough for the whole session.

## Adding or changing one tripwire

Add a line to `.claude/skill-tripwires`: an extended regex over repo-relative paths, whitespace, then the file to read (relative to the repository root, absolute, or `~/`). Repeat a line for one file over several areas. Check the pattern with `git ls-files | grep -E`. If the file doesn't exist yet, start from the template next to this skill.

## Checking how tripwires do

Every reminder, block, and what the agent did next goes to `~/.local/state/skill-tripwire/log.jsonl`. Events are `remind`, `already-loaded`, `loaded-after`, `stop-block` and `ignored`. To compare with before, run `measure` with `--days`.
