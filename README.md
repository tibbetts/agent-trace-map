# trace-map

A picture of what your coding agents are doing, made from the Claude Code and Codex session logs already on your computer.

![Sample picture with made-up projects](docs/sample.png)

You are at the top, your agents are the circles, and the kinds of tool call they make are at the bottom. Pick a period, a group or one agent, or play the whole history as a time lapse.

- Runs on your computer and makes no network requests. The live page listens on 127.0.0.1 only.
- The result holds names, times and counts. Prompts, commands, file paths and tool output never go into it.
- Needs Python 3.9 or later and nothing else. Made for macOS and Linux.

## Try it with made-up data

```sh
cd trace-map                       # your clone of this repository
python3 skills/trace-map/scripts/trace_map.py sample /tmp/sample
python3 skills/trace-map/scripts/trace_map.py html --claude /tmp/sample/claude --codex /tmp/sample/codex --data /tmp/sample/data -o sample.html
```

Open `sample.html` in a browser.

## Use it on your own sessions

```sh
python3 skills/trace-map/scripts/trace_map.py projects             # what it found, and how it is grouped
python3 skills/trace-map/scripts/trace_map.py html                 # writes trace-map.html
python3 skills/trace-map/scripts/trace_map.py serve                # a live page that refreshes every 15 minutes
```

It reads `~/.claude/projects` and `~/.codex/sessions`. For other folders use `--claude FOLDER` and `--codex FOLDER`; each may be repeated.

### As a skill

Copy the folder `skills/trace-map` to `~/.claude/skills/` for Claude Code, or `~/.agents/skills/` for Codex. Then ask for "a map of what my agents have been doing".

## Before you share a picture

The normal picture shows the names of your projects, worktrees and subagents. For other people, use:

```sh
python3 skills/trace-map/scripts/trace_map.py html --share --show orchard-api -o share.html
```

`--share` hides every name except those you give with `--show`. Look at the page before you send it. It still shows when agents were active, how much they did, and how many there are.

## Settings

Put them in `~/.cache/trace-map/config.json`, or give a file with `--config`. All are optional.

| Setting | What it does |
|---|---|
| `groups` | `{"Work": ["orchard-api", "~/work/*"]}`. Without it, projects are grouped by parent folder. |
| `names` | `{"orchard-api": "Orchard"}` |
| `ignore` | Projects to leave out, by name or path; `*` works |
| `subagents` | `"circles"` (default) or `"fold"`, to count them in the agent that ran them |
| `skip_single_prompt` | `true` leaves out sessions with a single prompt, such as scripted runs |
| `title`, `person` | Words on the page |
| `folders` | `{"claude": [...], "codex": [...]}` |

## What it reads and keeps

It opens the session files read-only. It uses folder names, times, tool names and the first words of shell commands, to sort calls into kinds. Between runs it keeps folder paths and counts in `~/.cache/trace-map/`, readable only by you. Delete that folder to forget them.

## Known limits

- A shell command that does several things counts once, under the more specific kind. So reading files is undercounted.
- "Working" means that something was recorded in the last 5 minutes. The logs do not say whether an agent is waiting for you.
- Messages between agents are drawn only where the logs identify both sides.
- Neither log format is documented as stable. Records it does not understand are skipped, and unreadable ones are counted and reported.
- Claude Code deletes old sessions after a while. Sessions already counted stay in the picture until you use `--fresh`.
- With hundreds of agents, the smaller names appear only when you zoom in.

More: [connect other sources](docs/adapters.md), [how the logs are read](docs/readers.md).

## Tests

```sh
python3 -m unittest discover tests
node --test tests/logic.test.mjs
```

## Credit

The layout is inspired by a figure from [METR](https://metr.org), used under CC BY.
