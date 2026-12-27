"""Optional: agentsview's database, which gathers sessions from several tools and machines. Opened read-only.

It deletes and re-inserts a session's rows when it parses the session again, so row ids do not show what is new.
A changed session is recounted from half an hour before its last known message, and recounted whole if the totals disagree."""
import os, pathlib, sqlite3

from ..kinds import kind
from . import Batch, Session, epoch, text

NAME = 'agentsview'
OLDEST = '2000'      # started_at of the oldest session to read
_open = {}


def _db(path):
    path = os.path.expanduser(path)
    if path not in _open:
        _open[path] = sqlite3.connect(pathlib.Path(path).absolute().as_uri() + '?mode=ro', uri=True, timeout=20)
        _open[path].text_factory = lambda b: b.decode('utf-8', 'replace')
        _open[path].execute('pragma cache_size=-20000')
    return _open[path]


def close():
    while _open:
        _open.popitem()[1].close()


def find(paths):
    return [(aid, f'{lm}|{n}|{cwd}', path) for path in paths for aid, lm, n, cwd in _db(path).execute(
        "select id,coalesce(local_modified_at,''),message_count,cwd from sessions where started_at>=?", (OLDEST,)).fetchall()]


def _who(sub, source, subtype, head):
    if subtype == 'peer_message' or head.startswith('<agent-message'):
        return 'peer'
    if sub or source == 'system' or (head.startswith('<') and not head.startswith('<pasted')):
        return None
    return 'typed'


def _events(db, aid, sub, since):
    rows = [(mid, role, epoch(ts), sysmsg, st) for mid, role, ts, sysmsg, st in db.execute(
        'select id,role,timestamp,is_system,source_subtype from messages where session_id=?', (aid,))]
    n = sum(r[2] is not None for r in rows)
    rows = [r for r in rows if r[2] is not None and r[2] >= since]
    out = []
    for mid, role, t, sysmsg, st in rows:
        out.append((t, 'm', None))
        if role == 'user' and (not sysmsg or st == 'peer_message'):
            r = db.execute('select prompt_source,substr(content,1,16) from messages where id=?', (mid,)).fetchone()
            k = r and _who(sub, r[0], st, r[1])
            if k:
                out.append((t, k, None))
    if since:
        for mid, role, t, *_ in rows:
            if role == 'assistant':
                out += [(t, kind(a, b), None) for a, b in db.execute('select tool_name,input_json from tool_calls where message_id=?', (mid,))]
    else:
        times = {r[0]: r[2] for r in rows}
        out += [(times[m], kind(a, b), None) for m, a, b in db.execute(
            'select message_id,tool_name,input_json from tool_calls where session_id=?', (aid,)) if m in times]
    return out, n


def read(ref, path, state):
    db, state = _db(path), state or {}
    cwd, machine, rel, umc = db.execute('select cwd,machine,relationship_type,user_message_count from sessions where id=?', (ref,)).fetchone()
    sub = 'subagent' if rel == 'subagent' else ''
    since = state.get('cut', 0)              # nothing before this is read again, if the message totals still agree
    events, total = _events(db, ref, sub, since)
    if since and total != state['before'] + sum(e[1] == 'm' for e in events):
        since = 0
        events, total = _events(db, ref, sub, 0)
    times = [e[0] for e in events if e[1] == 'm']
    cut = max(since, (max(times) - 1800) // 900 * 900) if times else since
    state = dict(cut=cut, before=total - sum(t >= cut for t in times))
    return Batch(Session(ref, text(cwd), machine, sub, umc, [ref]), events, [], since or None, state, 0)
