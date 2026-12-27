---
name: agent-trace-map
description: Use when someone wants to see, chart, replay or share what their coding agents have been doing - which projects, worktrees and subagents were active, what kinds of tools they called, or how that changed over time - from Claude Code or Codex session logs on this computer. Also for "map my agents", "agent activity", "tool usage by project", or a time lapse of agent work.
license: MIT, Copyright (c) 2026 Richard Tibbetts
---

# agent-trace-map

Draws one picture from the session logs on this computer: the person at the top, their agents as circles in the middle, the kinds of tool call at the bottom, plus a time lapse. The result holds names, counts and times only. Prompts, commands, paths and tool output never go in, and nothing is sent anywhere.

Run the script with `python3` (3.9 or later, nothing to install). `SCRIPT` is `scripts/agent_trace_map.py` in this skill's folder.

Decide first who will see it. For anyone but the person themselves, make only the share-safe file described under "If anyone else will see it".

## Steps

1. List what is there: `python3 SCRIPT projects`. This prints each project's name, group and counts. The first run reads the whole archive, which can take a minute or more; later runs read only what is new.
2. If the names or groups are poor, write `config.json` in the data folder, `~/.cache/agent-trace-map/` (below). Propose groups from the folder names; ask only if you cannot tell.
3. Make the picture:
   - one file: `python3 SCRIPT html -o agent-trace-map.html`
   - a page that refreshes itself every 15 minutes: `python3 SCRIPT serve` (`--port N`, `--every MINUTES`). It runs until it is stopped, so start it in the background if it should stay open, and tell the person how to stop it. Other computers cannot reach it, but other accounts on this one can. If someone else uses this computer, say so, and use the file or `serve --share`
4. Open the page and look at it, if you can. Then pass on the path or address, and any sessions the script says it skipped and why.

The page can show the last 15 minutes, hour, day or all time, filter by group, zoom, show details for a circle, and replay the last day, the last week or everything.

Options for every command: `--claude FOLDER` and `--codex FOLDER` read other logs than `~/.claude/projects` and `~/.codex/sessions`; `--data FOLDER` moves the data folder; `--config FILE` uses other settings.

## If anyone else will see it

Use share-safe mode, which hides project, worktree, subagent and group names:

`python3 SCRIPT html --share --show NAME --show "GROUP NAME" -o agent-trace-map-share.html`

It also replaces the title and the person's name with neutral words. `--show` takes one project or group name and makes just that visible, wherever a project or group has it. A project's worktrees and subagent types stay hidden unless named in full: `--show "orchard-api / fix-login"`, `--show "orchard-api / reviewer"`. Give only names the person has said may be shown; with no answer, show none.

`python3 SCRIPT serve --share --show NAME` takes the same options and gives a live page. It also shows when agents are working right now.

Before they send it or leave it open, tell them:
- which names are visible, as the script lists them from the finished file, and to look at the page themselves;
- that hiding a name does not make a project unrecognisable. Someone who knows a few times when it was worked on, for example from its public commits, can often tell which circle it is;
- what the file still shows: when each agent was active (to 15 minutes in the last day, to the hour in the last week, by day or week before that; finer throughout if the history is shorter than ten days), prompts, messages and kinds of tool per agent, how many worktrees and subagent types each project has, who messages whom, and which projects are grouped together. Days and times are UTC, but the hours someone keeps may suggest their time zone.

If a project must not be recognised, leave it out with `ignore` in the settings, by name or path, and make the file again. Then run `projects` with the same settings and look: the project must be gone, and so must any old worktree of it under another name. If the script says that something in `ignore` matches no session, it left nothing out: correct it before you share.

If they want a still image, take a screenshot of the share-safe page.

Leave sending or uploading to them, and send only the HTML file: the data folder holds real folder paths.

## Settings

All optional. Once you set any group, there are no automatic ones: projects that are in none of yours become "Other projects". So to add one group, write the others that `projects` lists too.

```json
{
  "title": "What my agents are doing",
  "groups": {"Work": ["orchard-api", "~/work/*"], "Games": {"projects": ["paper-kites"], "color": "#3b82dc"}},
  "names": {"orchard-api": "Orchard"},
  "ignore": ["scratch*"],
  "subagents": "fold",
  "skip_single_prompt": true,
  "folders": {"claude": ["~/.claude/projects", "~/.claude-work/projects"]}
}
```

`subagents: "fold"` counts subagents in the agent that ran them, which helps when there are too many circles. `skip_single_prompt` leaves out sessions with one prompt, such as scripted runs.

## When something looks wrong

| What you see | What to do |
|---|---|
| No sessions found | Give the folders: `--claude FOLDER`, `--codex FOLDER` (each may be repeated) |
| Compressed sessions skipped | Needs Python 3.14 or later, or the `zstd` program |
| It says the counts came from other folders | Give all the folders, or another `--data`. `--fresh` starts again, but loses sessions whose logs have been deleted: ask first |
| Logs in another format, or live status from another program | Read `references/adapters.md` (connect another program) or `references/readers.md` (log formats), in this skill's folder |
