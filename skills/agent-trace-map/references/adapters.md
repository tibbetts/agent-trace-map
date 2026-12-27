# Connect other sources

An adapter is a Python file with a class `Mine`, based on `Setup`. Use it with `--adapter mine.py`. Override only what you need; the defaults are in [`setup.py`](../scripts/agenttracemap/setup.py).

Adapters are ordinary Python and run with your permissions, so read one before you use it.

An agent is known by a key: `(project path, worktree, subagent type)`, with empty strings for the parts that do not apply.

```python
import time
from agenttracemap.setup import PERSON, Setup


class Mine(Setup):
    machines = {'local': 'this computer', 'attic': 'the attic server'}

    def status(self):
        """Who is working, from a program that knows."""
        api = ('/home/you/work/orchard-api', '', '')
        return {api: {'local': ['working']}}, {'local': True, 'attic': False}, set()

    def links(self, store):
        """Messages from a chat system: who wrote to whom, and when."""
        api, web = ('/home/you/work/orchard-api', '', ''), ('/home/you/work/checkout-web', '', '')
        yield time.time() - 600, api, web
        yield time.time() - 300, PERSON, web
```

| Method | Gives |
|---|---|
| `place(cwd, machine)` | `(project, worktree)` for a folder, or `None` to leave it out |
| `counted(session)` | Whether a session counts |
| `lead(key, known)` | The agent that a worktree or subagent belongs to |
| `prepare(sizes)`, `groups()`, `group(project)`, `home(group)` | The groups, their colors and where they gather |
| `label(key)` | The text shown, and whether it is a real name |
| `status()` | Live status per agent and machine, which machines answered, and the ids of open sessions |
| `links(store)` | Messages between agents, or with you (`PERSON`) |
| `problems()` | Sentences the page should show, such as a source that did not answer |

Share-safe mode comes last, after your adapter. It gives every name, title, note, machine and problem from it a neutral text, unless the name was allowed with `--show`. Counts, times and lines from your adapter stay.

Status words are `working`, `blocked`, `done` and `idle`. When a machine did not answer, the page says that status there is not known.

## Kinds of tool call

Settings can add your own commands without an adapter. Calls already counted keep their old kind unless you run once with `--fresh`.

```json
{"kinds": {"commands": ["my-agent-runner"], "wrappers": ["careful\\s+\\d+"], "tools": ["my-chat"]}}
```

`commands` start or message agents. `wrappers` are regular expressions for commands to look past. `tools` are words in a connected tool's name that mean it messages agents.
