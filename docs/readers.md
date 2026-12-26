# How the logs are read

Each reader turns one kind of log into sessions and events: a message, a prompt you typed, a message from another agent, or a tool call of some kind. To add one, write a module with `find(folders)` and `read(...)` like those in [`readers/`](../skills/trace-map/scripts/tracemap/readers), and add it to `READERS` in `store.py`.

## Claude Code

Files: `<folder>/<project>/<session>.jsonl`, with subagents in `<session>/subagents/`.

- One reply is spread over several lines with the same message id. It counts as one message.
- Resumed and forked sessions repeat earlier records. Each record counts once, where it was first written.
- A prompt counts as yours if the log says a person wrote it. Reminders, summaries and messages from the program do not count.

## Codex

Files: `<folder>/YYYY/MM/DD/rollout-*.jsonl`, and `.jsonl.zst` once Codex has compressed them. Reading compressed files needs Python 3.14 or the `zstd` program.

- Some subagent files start with a copy of the parent's history, marked by a second header. The copy is left out.

## agentsview

If you use agentsview, `--agentsview FILE` reads its database, read-only. Do not also give the folders that it already covers, or sessions will count twice.

## Refreshing

A file that has grown is read from where the last run stopped. If its earlier part changed, it is read again from the start.
