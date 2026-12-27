"""Claude Code: <folder>/projects/<project>/<session>.jsonl, and <session>/subagents/**/agent-<id>.jsonl beside it."""
import json, os

from ..kinds import kind
from . import Batch, Session, epoch, files, key, text

NAME = 'Claude Code'
DEFAULT = ['~/.claude/projects']


def find(folders):
    """-> [(id, stamp, path)]"""
    return [('claude:' + rel[:-6], stamp, path) for rel, stamp, path in files.find(
        folders, 'projects', lambda p: p.endswith('.jsonl') and os.sep in p and os.path.basename(p) != 'journal.jsonl')]


def _sub(path):
    """Subagent type for a file under subagents/, else ''."""
    if '/subagents/' not in path.replace(os.sep, '/'):
        return ''
    try:
        with files.opened(path[:-6] + '.meta.json') as f:
            return text(json.loads(f.read(1 << 20)).get('agentType'))[:60] or 'subagent'
    except (OSError, files.NotAFile, ValueError, AttributeError, RecursionError):
        return 'subagent'


def _text(c):
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return next((b.get('text') or '' for b in c if isinstance(b, dict) and b.get('type') == 'text'), '')
    return ''


def _record(d, sub):
    """-> (events, links, whether it is a prompt of yours, whether it can be what started this subagent)"""
    t, msg = epoch(d.get('timestamp')), d['message']
    c = msg.get('content')
    if t is None:
        raise ValueError
    if d['type'] == 'assistant':
        events, links = [(t, 'm', key('m', msg.get('id') or d.get('uuid') or t))], []
        for b in c if isinstance(c, list) else []:
            if isinstance(b, dict) and b.get('type') == 'tool_use':
                name, inp = str(b.get('name') or ''), b.get('input')
                events.append((t, kind(name, inp), key('c', b.get('id') or (d.get('uuid'), name))))
                if name == 'SendMessage' and not sub and isinstance(inp, dict):
                    links.append((t, '', str(inp.get('to') or inp.get('recipient') or ''), events[-1][2]))
        return events, links, 0, False
    origin = d.get('origin') if isinstance(d.get('origin'), dict) else {}
    u, p = (t, 'm', key('m', d.get('uuid') or t)), key('p', d.get('uuid') or t)
    if origin.get('kind') == 'peer':
        return [u, (t, 'peer', p)], [] if sub else [(t, 'from:', str(origin.get('from') or ''), p)], 0, False
    if sub:
        return [u, (t, 'start', p)], [], 0, True
    if d.get('isMeta') or d.get('isCompactSummary') or d.get('isSidechain') or d.get('promptSource') == 'system':
        return [], [], 0, False
    if not _text(c).lstrip().startswith('<') or _text(c).startswith('<command-'):
        return [u, (t, 'typed', p)], [], 1, False
    return [], [], 0, False


def read(ref, path, state):
    state = dict(state or {})
    it, more, pos = files.lines(path, state)
    if not more:
        state = {}
    sub, cwd, prompts = _sub(path), state.get('cwd', ''), state.get('prompts', 0)
    started, events, links, skipped = state.get('started', False), [], [], 0
    for line in it:
        user = b'"type":"user"' in line or b'"type": "user"' in line
        if user and b'"tool_result"' in line and b'"tool_use_id"' in line:
            continue                         # a tool's output: never looked at
        if not user and b'"type":"assistant"' not in line and b'"type": "assistant"' not in line:
            if not line.startswith(b'{'):
                skipped += bool(line.strip())
            continue
        try:
            d = json.loads(line)
            if d.get('type') not in ('user', 'assistant'):
                continue
            new, to, mine, begun = _record(d, sub)
            cwd = cwd or text(d.get('cwd'))
        except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
            skipped += 1                     # the whole record, or none of it
            continue
        if begun and started:
            new = [e for e in new if e[1] != 'start']
        events += new
        links += to
        prompts += mine
        started = started or begun
    base = os.path.basename(path)[:-6]
    alias = [base, base[6:]] if base.startswith('agent-') else [base]
    state.update(pos, cwd=cwd, prompts=prompts, started=started)
    return Batch(Session(ref, cwd, None, sub, prompts, alias), events, links, 'add' if more else None, state, skipped)
