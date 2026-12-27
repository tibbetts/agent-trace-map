# agent-trace-map

A picture of what your coding agents are doing, made from the Claude Code and Codex session logs already on your computer.

![Sample picture with made-up projects](docs/sample.png)

You are at the top, your agents are the circles, and the kinds of tool call they make are at the bottom. Pick a period, a group or one agent, or play the whole history as a time lapse.

- Runs on your computer and makes no network requests. The live page listens on 127.0.0.1 only, so other computers cannot open it. Other accounts on the same computer can.
- The result holds names, times and counts: the names of projects, worktrees, subagent types and groups. A project or group is named after one folder, or two if names repeat, unless you choose the names. Prompts, commands, whole file paths and tool output never go into it. Your home folder is not named, but one in an unusual place, such as `/data/home/pat` in logs from another computer, looks like any other folder.
- Needs Python 3.9 or later and nothing else. Made for macOS and Linux. What it has not been tried on is under [Known limits](#known-limits).

## Try it with made-up data

```sh
git clone https://github.com/tibbetts/agent-trace-map.git
cd agent-trace-map
python3 skills/agent-trace-map/scripts/agent_trace_map.py sample /tmp/sample
python3 skills/agent-trace-map/scripts/agent_trace_map.py html --claude /tmp/sample/claude --codex /tmp/sample/codex --data /tmp/sample/data -o sample.html
```

Open `sample.html` in a browser.

## Use it on your own sessions

```sh
python3 skills/agent-trace-map/scripts/agent_trace_map.py projects  # what it found, and how it is grouped
python3 skills/agent-trace-map/scripts/agent_trace_map.py html      # writes agent-trace-map.html
python3 skills/agent-trace-map/scripts/agent_trace_map.py serve     # a live page that refreshes every 15 minutes
```

It reads `~/.claude/projects` and `~/.codex/sessions`. For other folders use `--claude FOLDER` and `--codex FOLDER`; each may be repeated. They replace the defaults, so name every folder you want.

### As a skill

From your clone, for Claude Code:

```sh
mkdir -p ~/.claude/skills
cp -R skills/agent-trace-map ~/.claude/skills/
```

For Codex, use `~/.agents/skills` instead of `~/.claude/skills`. Then start a new session and ask for "a map of what my agents have been doing". To update, run `git pull`, delete the copy and copy it again.

## Before you share a picture

The normal picture shows the names of your projects, worktrees, subagent types and groups, and parent folders are among the group names. For other people, use:

```sh
python3 skills/agent-trace-map/scripts/agent_trace_map.py html --share --show orchard-api -o share.html
```

`--share` hides every name except those you give with `--show`. Places, colors and order come from counts and chance. Only between projects that are alike in every count and time does the name decide which come first. `--show docs` shows a project or group called docs, and nothing else with that name. For a worktree or subagent type give the full name, such as `--show "orchard-api / fix-login"`. The script reads the finished file and lists the names that can be seen. Look at the page before you send it.

**Hiding a name does not make a project unrecognisable.** Someone who knows a few times when it was worked on, for example from its public commits, can often tell which circle it is. The file still shows:

- when each agent was active: to 15 minutes in the last day, to the hour in the last week, and by day or week before that. A history under ten days is shown by the hour throughout, and one under two days in steps of 15 minutes. It also shows when the file was made, and which agents were working just then
- how many prompts and messages each agent had, and which kinds of tool it used, how often
- how many worktrees and subagent types each project has, who messages whom, and which projects are grouped together

Days and times in it are UTC, so they do not give your time zone, though the hours you keep may suggest it. If nobody may learn that a project exists, leave it out with `ignore`, and check with `projects` that it is gone.

## Settings

Put them in `config.json` in the data folder, or give a file with `--config`. The data folder is `~/.cache/agent-trace-map/` unless you use `--data`. All settings are optional.

| Setting | What it does |
|---|---|
| `groups` | `{"Work": ["orchard-api", "~/work/*"]}`. Without it, projects are grouped by parent folder. With it, projects in none of your groups become "Other projects". |
| `names` | `{"orchard-api": "Orchard"}` |
| `ignore` | Projects to leave out, by name or path, with everything in that folder. `*` works, and capitals do not matter. The script says so if something here matches nothing. A worktree kept outside its project cannot be traced to it once it is deleted, so list that too. |
| `subagents` | `"circles"` (default) or `"fold"`, to count them in the agent that ran them |
| `skip_single_prompt` | `true` leaves out sessions with a single prompt, such as scripted runs |
| `title`, `person` | Words on the page |
| `folders` | `{"claude": [...], "codex": [...]}` |
| `kinds` | Your own commands that start or message agents: see [adapters](skills/agent-trace-map/references/adapters.md#kinds-of-tool-call) |

## What it reads and keeps

It opens the session files read-only. It uses folder names, times, tool names and shell commands, to sort calls into kinds. Between runs it keeps counts and times, folder paths, the ids of sessions and digests of record ids in `~/.cache/agent-trace-map/`, in files only you can read. It keeps no text from your sessions. Do not share that folder; delete it to forget everything.

## Known limits

- Not tried: the page in Safari or Firefox (only in Chromium), anything on Windows, and the skill installed in Codex. Codex logs are read and tested.
- A shell command that does several things counts once, under the more specific kind. So reading files is undercounted.
- "Working" means that something was recorded in the last 5 minutes. The logs do not say whether an agent is waiting for you.
- Messages between agents are drawn only where the logs identify both sides.
- Neither log format is documented as stable. Records it does not understand are skipped, and unreadable ones are counted and reported.
- Claude Code deletes old sessions after a while. Sessions already counted stay in the picture until you use `--fresh`, which cannot bring them back.
- With hundreds of agents, the smaller names appear only when you zoom in.

More: [connect other sources](skills/agent-trace-map/references/adapters.md), [how the logs are read](skills/agent-trace-map/references/readers.md).

## Tests

```sh
python3 -m unittest discover tests
node --test tests/logic.test.mjs
```

## License

MIT, Copyright (c) 2026 Richard Tibbetts. See [LICENSE](LICENSE).

## Credit

The layout is inspired by the figure "Over a thousand agent ensembles directly worked on METR's investigation" in [METR's assessment of 22 December 2026](https://metr.org/blog/2026-12-22-anthropic-alignment-assessment/). The drawing and the code here are our own.
