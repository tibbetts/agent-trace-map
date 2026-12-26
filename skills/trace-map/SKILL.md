---
name: trace-map
description: Use when someone wants to see, chart, replay or share what their coding agents have been doing - which projects, worktrees and subagents were active, what kinds of tools they called, or how that changed over time - from Claude Code or Codex session logs on this computer. Also for "map my agents", "agent activity", "tool usage by project", or a time lapse of agent work.
---

# trace-map

Draws one picture from the session logs on this computer: the person at the top, their agents as circles in the middle, the kinds of tool call at the bottom, plus a time lapse. The result holds counts and names only. Prompts, commands, paths and tool output never go in, and nothing is sent anywhere.

Run the script with `python3` (3.9 or later, nothing to install). `SCRIPT` is `scripts/trace_map.py` in this skill's folder.

## Steps

1. List what is there: `python3 SCRIPT projects`. This prints each project's name, group and counts. The first run reads the whole archive, which can take a minute or more; later runs read only what is new.
2. If the names or groups are poor, write `~/.cache/trace-map/config.json` (below). Propose groups from the folder names; ask only if you cannot tell.
3. Make the picture:
   - one file: `python3 SCRIPT html -o trace-map.html`
   - a page that refreshes itself, on this computer only: `python3 SCRIPT serve`
4. Pass on what the script reported: sessions it skipped and why, and the path or address.

## If anyone else will see it

Use share-safe mode, which hides project, worktree, subagent and group names:

`python3 SCRIPT html --share --show NAME --show "GROUP NAME" -o trace-map-share.html`

`--show` keeps a name visible, for that project's worktrees and subagents too. Give only names the person has said may be shown; with no answer, show none.

Before they send it, tell them:
- which names are visible (list them), and to look at the page themselves;
- that the file still holds activity times, counts, and how many projects and agents there are.

Leave sending or uploading to them.

## Settings

All optional:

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
| Counts look old or doubled | Run once with `--fresh`, which reads everything again and moves the circles |
| Logs in another format, or live status from another program | `docs/adapters.md` and `docs/readers.md` in the trace-map repository |
