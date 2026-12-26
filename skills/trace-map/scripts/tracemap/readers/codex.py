"""Codex: <folder>/YYYY/MM/DD/rollout-<time>-<id>.jsonl, or the same compressed as .jsonl.zst."""
import glob, json, os

from ..kinds import kind
from . import Batch, Session, epoch, key
from .files import lines, stamp

NAME = 'Codex'
DEFAULT = ['~/.codex/sessions', '~/.codex/archived_sessions']
WANT = (b'"session_meta"', b'_call"', b'"message"', b'"agent_message"')


def find(folders):
    out = {}
    for d in folders:
        d = os.path.expanduser(d)
        if os.path.isdir(os.path.join(d, 'sessions')):
            d = os.path.join(d, 'sessions')
        for p in glob.iglob(os.path.join(glob.escape(d), '**', '*.jsonl*'), recursive=True):
            if p.endswith(('.jsonl', '.jsonl.zst')):
                name = os.path.basename(p).split('.jsonl')[0]
                if name not in out or p.endswith('.jsonl'):     # the same session, before and after it is compressed
                    out[name] = ('codex:' + name, stamp(p), p)
    return list(out.values())


def _sub(m):
    src = m.get('source')
    s = src.get('subagent') if isinstance(src, dict) else None
    if s is None and not m.get('parent_thread_id'):
        return ''
    if m.get('agent_role'):
        return str(m['agent_role'])[:60]
    if isinstance(s, dict) and isinstance(s.get('other'), str):
        return s['other'][:60]
    return s[:60] if isinstance(s, str) else 'subagent'


def _calls(p):
    """A response item -> (tool name, input) or None."""
    t = p.get('type')
    if t == 'function_call':
        return p.get('name'), p.get('arguments')
    if t == 'custom_tool_call':
        return p.get('name'), p.get('input')
    if t == 'local_shell_call':
        return 'shell', p.get('action')
    if t == 'web_search_call':
        return 'web_search', None
    return None


def read(ref, path, state):
    state = dict(state or {})
    it, more, pos = lines(path, state)
    if not more:
        state = {}
    m, events, links, skipped = state.get('meta'), [], [], 0
    prompts, started = state.get('prompts', 0), state.get('started', False)
    for line in it:
        if not any(w in line for w in WANT):
            if not line.startswith(b'{'):
                skipped += bool(line.strip())
            continue
        try:
            d = json.loads(line)
            what, p, t = d.get('type'), d.get('payload'), epoch(d.get('timestamp'))
            if what == 'session_meta':
                if m is not None:            # a second one is the parent's: its history was copied in, up to the mark
                    m['own'] = m['mark']
                else:
                    m = dict(cwd=p.get('cwd') or '', sub=_sub(p), id=p.get('id'), root=p.get('session_id') or p.get('id'),
                             path=p.get('agent_path'), own=0, mark=p.get('subagent_history_start_ordinal') or 0)
                continue
            if what != 'response_item':
                continue
            if t is None:
                raise ValueError
            if m and isinstance(d.get('ordinal'), int) and d['ordinal'] < m['own']:
                continue                     # history copied from the parent session
            call = _calls(p)
            if call:
                events.append((t, kind(str(call[0] or ''), call[1]), key('c', p.get('call_id') or p.get('id') or (ref, t, call[0]))))
                if call[0] in ('send_message', 'followup_task') and m and not m['sub']:
                    to = str((json.loads(call[1]) if isinstance(call[1], str) else call[1] or {}).get('target') or '')
                    links.append((t, f"{m['root']}:{to if to.startswith('/') else '/root/' + to}"))
            elif p.get('type') == 'agent_message':
                events += [(t, 'm', key('m', p.get('id') or (ref, t))), (t, 'peer', key('p', p.get('id') or (ref, t)))]
                if m and not m['sub']:
                    links.append((t, f"from:{m['root']}:{p.get('author')}"))
            elif p.get('type') == 'message' and p.get('role') in ('user', 'assistant'):
                u = p.get('id') or (ref, t, p['role'])
                if p['role'] == 'assistant':
                    events.append((t, 'm', key('m', u)))
                    continue
                text = next((c.get('text') or '' for c in p.get('content') or [] if isinstance(c, dict)), '')
                if text.lstrip().startswith('<') or text.startswith('# AGENTS.md'):
                    continue                 # added by the tool, not by a person
                events.append((t, 'm', key('m', u)))
                if not (m and m['sub']):
                    events.append((t, 'typed', key('p', u)))
                    prompts += 1
                elif not started:
                    events.append((t, 'start', key('p', u)))
                    started = True
        except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
            skipped += 1
    m = m or dict(cwd='', sub='', id=None, root=None, path=None, own=0, mark=0)
    alias = [x for x in (m['id'], m['path'] and f"{m['root']}:{m['path']}") if x]
    state.update(pos, meta=m, prompts=prompts, started=started)
    return Batch(Session(ref, m['cwd'], None, m['sub'], prompts, alias), events, links, 'add' if more else None, state, skipped)
