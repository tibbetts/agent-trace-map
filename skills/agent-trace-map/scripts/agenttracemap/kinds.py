"""Sort one tool call into a kind. Reads the call's input, returns only the kind."""
import json, re

_P = r'(?:^|[;&|(\n`{]|\$\(|\bdo\b|\bthen\b|\belse\b|\bcmd["\']?\s*:\s*["\'`])\s*(?:[A-Z_]{1,60}=\S{0,400}\s+){0,40}(?:(?:sudo|time|nohup|exec|command|env|%WRAP%timeout\s+\S{1,400}|uv run(?: --\S{1,400}(?: (?!--)\S{1,400})?){0,40}|npx|pnpm exec|poetry run)\s+){0,6}(?:\S{0,400}/)?'
END = r'(?=[\s\x22\x27\x60;)&|]|$)'
# Every repeat has a limit: a pattern without one can take minutes on a long or odd command.
# First match wins: a command that does several things counts once, under the more specific kind.
_RULES = [
    ('agents', _P + r'(?:%AGENTS%)' + END),
    ('tests', _P + r'(?:pytest|py\.test|cargo|vitest|jest|tsc|ruff|mypy|eslint|playwright|make|just|lake|go|swift|xcodebuild|tox)' + END + r'|\b(?:python3?|uv run)\b[^\n;&|]{0,400}-m (?:pytest|unittest)|\b(?:npm|pnpm|yarn|bun)\s+(?:run\s+)?(?:test|build|lint|typecheck|check|e2e)|\btest/run\b'),
    ('data', _P + r'(?:psql|sqlite3|duckdb|pg_dump|pg_restore)' + END + r'|docker exec[^\n;|]{0,400}psql'),
    ('data', _P + r'(?:ssh|scp|rsync|docker|orb|vercel|aws|gcloud|kubectl|fly|tailscale|launchctl|systemctl)' + END),
    ('git', _P + r'(?:git|gh)' + END),
    ('web', r'node_repl__js|playwright\.|\"search_query\"|^\W{0,40}\"open\"|ref_id|\"image_query\"|web__run|' + _P + r'(?:curl|wget)' + END),
    ('edit', r'\bcat\s*>>?\s*\S{1,400}\s*<<|<<-?\s*[\'"]?\w{1,100}[\'"]?\s*>>?\s*\S|\bsed\s+-i|\btee\s+\S|apply_patch|Begin Patch|\bperl\s+-\w*i'),
    ('scripts', _P + r'(?:python3?(?:\.\d+)?|node|deno|bun|tsx|ruby|perl|bash|sh|zsh|uv|npm|pnpm|lean|\.venv\S*)' + END),
    ('read', _P + r'(?:cat|ls|grep|rg|find|sed|head|tail|wc|awk|nl|jq|diff|stat|du|df|tree|file|cut|sort|less|echo|printf|cd|test|pwd|ps|which|md5|shasum)' + END),
]
RULES, TALK, BLANK = [], (), re.compile(r'\s+')


def configure(commands=(), wrappers=(), tools=()):
    """Add your own: commands that message or start agents, wrappers to look past (regular expressions),
    and words in a connected tool's name that mean it messages agents."""
    global TALK
    fill = lambda p: p.replace('%AGENTS%', '|'.join(['claude', 'codex', *map(re.escape, commands)])).replace('%WRAP%', ''.join(w + '|' for w in wrappers))
    RULES[:] = [(k, re.compile(fill(p), re.M)) for k, p in _RULES]
    TALK = tuple(t.lower() for t in tools)


configure()
AGENTS = {'wait_agent', 'send_message', 'Agent', 'Task', 'SubagentHandback', 'SendMessage', 'list_agents', 'spawn_agent',
          'followup_task', 'interrupt_agent', 'ListAgents', 'communicate', 'read_transcript', 'Workflow'}
DIRECT = {'Read': 'read', 'Grep': 'read', 'Glob': 'read', 'LS': 'read', 'read_file': 'read', 'grep': 'read',
          'Edit': 'edit', 'Write': 'edit', 'apply_patch': 'edit', 'MultiEdit': 'edit', 'NotebookEdit': 'edit',
          'WebFetch': 'web', 'WebSearch': 'web', 'web_search': 'web'}
SHELLS = {'Bash', 'exec', 'exec_command', 'shell', 'shell_command', 'bash', 'mcp__workspace__bash', 'run'}
KINDS = ('read', 'edit', 'git', 'tests', 'scripts', 'agents', 'web', 'apps', 'data', 'other')


def _text(v):
    if isinstance(v, str):
        return v
    if isinstance(v, dict):
        return '\n'.join(_text(x) for k, x in v.items() if k not in ('description', 'workdir', 'justification'))
    if isinstance(v, list):
        return ' '.join(_text(x) for x in v)
    return ''


def shell_kind(raw):
    if not isinstance(raw, (dict, list)):
        try:
            raw = json.loads(raw)
        except (TypeError, ValueError, RecursionError):
            raw = raw or ''
    t = _text(raw)
    t = BLANK.sub(lambda m: '\n' if '\n' in m.group() else ' ', t.replace('\\n', '\n')[:6000])
    if 'write_stdin' in t and 'exec_command' not in t:
        return 'other'
    return next((k for k, r in RULES if r.search(t)), 'other')


def kind(name, raw):
    if name in SHELLS:
        return shell_kind(raw)
    if name in AGENTS:
        return 'agents'
    if name in DIRECT:
        return DIRECT[name]
    low = name.lower()
    if 'chrome' in low or 'browser' in low or name == 'js':
        return 'web'
    if name.startswith('mcp__'):
        return 'agents' if any(t in low for t in TALK) else 'apps'
    return 'other'
