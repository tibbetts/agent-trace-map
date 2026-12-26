"""A small local store of counts, so that a refresh reads only what is new. It holds folders and counts, never content."""
import json, os, sqlite3, sys, time

from . import kinds
from .readers import agentsview, claude, codex

READERS = {'claude': claude, 'codex': codex, 'agentsview': agentsview}
STEP = 900           # seconds per stored time step
RECENT = 25 * 3600   # exact times are kept this long, for the 15-minute to 24-hour views
SCHEMA = '''
create table if not exists ses(sid integer primary key, id text unique, reader text, stamp text, state text, cwd text, machine text,
  project text, worker text, sub text, prompts int, live int default 0, counted int default 1, last real);
create table if not exists alias(a text primary key, sid int) without rowid;
create table if not exists cnt(sid int, step int, kind text, n int, primary key(sid,step,kind)) without rowid;
create table if not exists ev(sid int, ts real, kind text);
create index if not exists ev_sid on ev(sid);
create table if not exists seen(k integer primary key, sid int);
create index if not exists seen_sid on seen(sid);
create table if not exists link(sid int, ts real, other text);
create index if not exists link_sid on link(sid);
create table if not exists node(id text primary key, pub text unique, x real, y real);
create table if not exists meta(k text primary key, v);
'''


def open_store(path):
    if path != ':memory:':
        os.makedirs(os.path.dirname(os.path.abspath(path)), mode=0o700, exist_ok=True)
        if not os.path.exists(path):
            os.close(os.open(path, os.O_CREAT, 0o600))
    db = sqlite3.connect(path)
    db.executescript(SCHEMA)
    return db


def _read(job):
    reader, ref, path, state = job
    try:
        return READERS[reader].read(ref, path, state)
    except Exception as e:          # one bad file must not stop the rest; only the kind of error is kept
        return type(e).__name__


def _begin(settings):
    kinds.configure(**settings)


def update(db, setup, folders, now, say=lambda text: None):
    """Bring the store up to date. folders: {reader name: [folder or database]}. -> {'sessions', 'read', 'unread': {reason: n}, 'lines'}"""
    settings = setup.config.get('kinds', {})
    kinds.configure(**settings)
    known = {r[0]: r[1:] for r in db.execute('select id,sid,stamp,state from ses')}
    jobs, sizes, found = [], [], set()
    for name, where in folders.items():
        refs = READERS[name].find(where)
        found.update(r[0] for r in refs)
        for ref, stamp, path in refs:
            old = known.get(ref)
            if not old or old[1] != stamp:
                size = int(stamp.split(':')[0]) if name != 'agentsview' else 0
                jobs.append((name, ref, path, json.loads(old[2]) if old and old[2] else None, stamp))
                sizes.append((float(stamp.split(':')[1]) if name != 'agentsview' else 0, size))
        if name == 'agentsview':        # the database is the record: what it dropped is dropped here
            gone = [(known[i][0],) for i, in db.execute('select id from ses where reader=?', (name,)) if i not in found]
            if len(gone) > 200 and len(gone) > len(refs) * .25:
                raise RuntimeError('the database lost many sessions; keeping the counts as they were')
            for t in ('ses', 'cnt', 'ev', 'seen', 'link', 'alias'):
                db.executemany(f'delete from {t} where sid=?', gone)
    order = sorted(range(len(jobs)), key=lambda i: sizes[i][0])      # oldest first, so a copied record counts where it was first written
    jobs, total = [jobs[i] for i in order], sum(s for _, s in sizes)
    pool, args = None, [j[:4] for j in jobs]
    if total > 200e6 and (os.cpu_count() or 1) > 2:
        import multiprocessing
        pool = multiprocessing.get_context('spawn').Pool(min(4, os.cpu_count() // 2), _begin, (settings,))
        results = pool.imap(_read, args, chunksize=4)
    else:
        results = map(_read, args)
    unread, skipped, told = {}, 0, time.time()
    try:
        for i, (job, batch) in enumerate(zip(jobs, results)):
            if isinstance(batch, str):
                unread[batch] = unread.get(batch, 0) + 1
                continue
            skipped += batch.skipped
            _save(db, job[0], job[4], batch, now)
            if time.time() - told > 5:
                told = time.time()
                say(f'  read {i + 1:,} of {len(jobs):,} sessions')
    finally:
        if pool:
            pool.terminate()
    db.execute('delete from ev where ts<?', (now - RECENT,))
    place(db, setup)
    return dict(sessions=len(found), read=len(jobs) - sum(unread.values()), unread=unread, lines=skipped)


def _save(db, reader, stamp, b, now):
    s = b.session
    db.execute('insert into ses(id,reader) values(?,?) on conflict(id) do nothing', (s.id, reader))
    sid = db.execute('select sid from ses where id=?', (s.id,)).fetchone()[0]
    if b.since is None:
        for t in ('cnt', 'ev', 'seen', 'link', 'alias'):
            db.execute(f'delete from {t} where sid=?', (sid,))
    elif b.since != 'add':
        db.execute('delete from cnt where sid=? and step>=?', (sid, b.since))
        db.execute('delete from ev where sid=? and ts>=?', (sid, b.since))
    agg, recent, last = {}, [], None
    for t, k, key in b.events:
        if key is not None and not db.execute('insert or ignore into seen values(?,?)', (key, sid)).rowcount:
            continue                    # a copy: resumed and forked sessions repeat earlier records
        step = (sid, int(t // STEP * STEP), k)
        agg[step] = agg.get(step, 0) + 1
        last = max(t, last or t)
        if now - RECENT <= t:
            recent.append((sid, t, k))
    db.executemany('insert into cnt values(?,?,?,?) on conflict(sid,step,kind) do update set n=n+excluded.n', [(*k, n) for k, n in agg.items()])
    db.executemany('insert into ev values(?,?,?)', recent)
    db.executemany('insert into link values(?,?,?)', [(sid, t, o) for t, o in b.links])
    db.executemany('insert or ignore into alias values(?,?)', [(a, sid) for a in s.alias])
    db.execute('''update ses set stamp=?,state=?,cwd=?,machine=?,sub=?,prompts=?,
                  last=case when ? then max(coalesce(last,0),coalesce(?,0)) else ? end where sid=?''',
               (stamp, json.dumps(b.state), s.cwd, s.machine, s.sub, s.prompts, b.since is not None, last, last, sid))


def place(db, setup):
    """Work out which agent each session belongs to. Done every time, so a changed setting needs no re-reading."""
    out = []
    for sid, cwd, sub, prompts, live, *was in db.execute('select sid,cwd,sub,prompts,live,project,worker,counted from ses'):
        p = setup.place(cwd)
        new = [p[0], p[1], int(setup.counted(dict(project=p[0], worker=p[1], sub=sub, prompts=prompts or 0, live=live)))] if p else [None, None, 0]
        if new != was:
            out.append((*new, sid))
    db.executemany('update ses set project=?,worker=?,counted=? where sid=?', out)


def mark_live(db, setup, ids):
    """Sessions that a status source says are open."""
    db.executemany('update ses set live=1 where live=0 and (id=? or sid=(select sid from alias where a=?))', [(i, i) for i in ids])
    if ids:
        place(db, setup)


def node_id(key):
    project, worker, sub = key
    return project + (f'\tw:{worker}' if worker else '') + (f'\ts:{sub}' if sub else '')


def progress(text):
    print(text, file=sys.stderr, flush=True)
