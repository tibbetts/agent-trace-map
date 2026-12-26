"""Claude Code: <folder>/projects/<project>/<session>.jsonl, and <session>/subagents/**/agent-<id>.jsonl beside it."""
import glob, json, os

from ..kinds import kind
from . import Batch, Session, epoch, key
from .files import lines, stamp

NAME = 'Claude Code'
DEFAULT = ['~/.claude/projects']


def find(folders):
    """-> [(id, stamp, path)]"""
    out = []
    for d in folders:
        d = os.path.expanduser(d)
        if os.path.isdir(os.path.join(d, 'projects')):
            d = os.path.join(d, 'projects')
        for p in glob.iglob(os.path.join(glob.escape(d), '*', '**', '*.jsonl'), recursive=True):
            if os.path.basename(p) != 'journal.jsonl':
                out.append(('claude:' + os.path.relpath(p, d)[:-6], stamp(p), p))
    return out


def _sub(path):
    """Subagent type for a file under subagents/, else ''."""
    if '/subagents/' not in path.replace(os.sep, '/'):
        return ''
    try:
        with open(path[:-6] + '.meta.json') as f:
            return str(json.load(f).get('agentType') or 'subagent')[:60]
    except (OSError, ValueError, AttributeError):
        return 'subagent'


def _text(c):
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return next((b.get('text') or '' for b in c if isinstance(b, dict) and b.get('type') == 'text'), '')
    return ''


def read(ref, path, state):
    state = dict(state or {})
    it, more, pos = lines(path, state)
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
            what = d.get('type')
            if what not in ('user', 'assistant'):
                continue
            t, msg = epoch(d.get('timestamp')), d['message']
            c = msg.get('content')
            if t is None:
                raise ValueError
        except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
            skipped += 1
            continue
        cwd = cwd or d.get('cwd') or ''
        if what == 'assistant':
            events.append((t, 'm', key('m', msg.get('id') or d.get('uuid') or t)))
            for b in c if isinstance(c, list) else []:
                if isinstance(b, dict) and b.get('type') == 'tool_use':
                    name, inp = str(b.get('name') or ''), b.get('input')
                    events.append((t, kind(name, inp), key('c', b.get('id') or (d.get('uuid'), name))))
                    if name == 'SendMessage' and not sub and isinstance(inp, dict):
                        links.append((t, f"{inp.get('to') or inp.get('recipient') or ''}"))
            continue
        origin = d.get('origin') if isinstance(d.get('origin'), dict) else {}
        k, u = origin.get('kind'), key('m', d.get('uuid') or t)
        if k == 'peer':
            events += [(t, 'm', u), (t, 'peer', key('p', d.get('uuid') or t))]
            if not sub:
                links.append((t, 'from:' + str(origin.get('from') or '')))
        elif sub:
            events.append((t, 'm', u))
            if not started:
                events.append((t, 'start', key('p', d.get('uuid') or t)))
            started = True
        elif d.get('isMeta') or d.get('isCompactSummary') or d.get('isSidechain') or d.get('promptSource') == 'system':
            continue
        elif not _text(c).lstrip().startswith('<') or _text(c).startswith('<command-'):
            events += [(t, 'm', u), (t, 'typed', key('p', d.get('uuid') or t))]
            prompts += 1
    base = os.path.basename(path)[:-6]
    alias = [base, base[6:]] if base.startswith('agent-') else [base]
    state.update(pos, cwd=cwd, prompts=prompts, started=started)
    return Batch(Session(ref, cwd, None, sub, prompts, alias), events, links, 'add' if more else None, state, skipped)
