"""A small local store of counts, so that a refresh reads only what is new. It holds folders and counts, never content."""
import hashlib, json, os, secrets, sqlite3, sys, time
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool

from . import kinds
from .readers import agentsview, claude, codex

READERS = {'claude': claude, 'codex': codex, 'agentsview': agentsview}
STEP = 900           # seconds per stored time step
AHEAD = 600          # a clock may be this much ahead; a record from later than that is wrong
RECENT = 25 * 3600   # exact times are kept this long, for the 15-minute to 24-hour views
MANY = 200e6         # bytes of new logs that are worth several processes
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
        os.close(os.open(path, os.O_CREAT, 0o600))
        for p in (path, path + '-journal', path + '-wal', path + '-shm'):      # also one that was made before, by something else
            if os.path.exists(p):
                os.chmod(p, 0o600)
    db = sqlite3.connect(path, timeout=60)
    db.executescript('begin immediate;' + SCHEMA)           # one at a time, if several runs start together
    old = db.execute('pragma user_version').fetchone()[0] < 1 and db.execute('select 1 from ses limit 1').fetchone()
    if old:                         # it may hold the ends of logs and agents' task names. Without a state, a log that changes is read again whole
        db.execute('update ses set state=null')
    if not db.execute("select 1 from meta where k='salt'").fetchone():
        db.execute("insert into meta values('salt',?)", (secrets.token_hex(16),))
        for a, sid in db.execute('select a,sid from alias').fetchall():         # a store from before ids were digested
            db.execute('update alias set a=? where a=?', (digest(db, a), a))
        for i, o in db.execute('select rowid,other from link').fetchall():
            way = 'from:' if o.startswith('from:') else ''
            db.execute('update link set other=? where rowid=?', (way + digest(db, o[len(way):]), i))
    db.commit()
    if old:
        db.execute('vacuum')        # what was replaced is still in the file until then
        db.execute('pragma user_version=1')
    elif not db.execute('pragma user_version').fetchone()[0]:
        db.execute('pragma user_version=1')
    return db


def digest(db, name):
    """What the store keeps of an agent's id or address: enough to match two of them, not to read one."""
    salt = db.execute("select v from meta where k='salt'").fetchone()[0]
    return hashlib.blake2b(name.encode('utf-8', 'replace'), key=salt.encode(), digest_size=12).hexdigest()


def forget(db):
    for t in ('ses', 'alias', 'cnt', 'ev', 'seen', 'link', 'node'):
        db.execute(f'delete from {t}')
    db.execute("delete from meta where k!='salt'")


def _read(job):
    reader, ref, path, state = job
    try:
        return READERS[reader].read(ref, path, state)
    except Exception as e:          # one bad file must not stop the rest; only the kind of error is kept
        return type(e).__name__


def _begin(settings):
    kinds.configure(**settings)


def _batches(jobs, settings, many):
    """The result of _read for each job, in order. With many, in several processes; if one of those dies, the rest is read here."""
    done = 0
    if many and (os.cpu_count() or 1) > 2:
        import multiprocessing
        pool = ProcessPoolExecutor(min(4, os.cpu_count() // 2), multiprocessing.get_context('spawn'), _begin, (settings,))
        try:
            for r in pool.map(_read, jobs, chunksize=4):
                yield r
                done += 1
            return
        except BrokenProcessPool:
            pass
        finally:
            pool.shutdown(wait=False, cancel_futures=True)
    yield from map(_read, jobs[done:])


def update(db, setup, folders, now, say=lambda text: None):
    """Bring the store up to date. folders: {reader name: [folder or database]}. -> {'sessions', 'read', 'unread': {reason: n}, 'lines'}"""
    settings = setup.config.get('kinds', {})
    kinds.configure(**settings)
    known = {r[0]: r[1:] for r in db.execute('select id,sid,stamp,state from ses')}
    jobs, sizes, found, unread = [], [], set(), {}
    for name, where in folders.items():
        refs = READERS[name].find(where)
        found.update(r[0] for r in refs)
        for ref, stamp, path in refs:
            old = known.get(ref)
            if name != 'agentsview' and stamp.startswith('!'):
                unread[stamp[1:]] = unread.get(stamp[1:], 0) + 1
            elif not old or old[1] != stamp:
                size, when = map(int, stamp.split(':')) if name != 'agentsview' else (0, 0)
                jobs.append((name, ref, path, json.loads(old[2]) if old and old[2] else None, stamp))
                sizes.append((when, os.path.basename(path) if name != 'agentsview' else '', size))
        if name == 'agentsview':        # the database is the record: what it dropped is dropped here
            gone = [(known[i][0],) for i, in db.execute('select id from ses where reader=?', (name,)) if i not in found]
            if len(gone) > 200 and len(gone) > len(refs) * .25:
                raise RuntimeError('the database lost many sessions; keeping the counts as they were')
            for t in ('ses', 'cnt', 'ev', 'seen', 'link', 'alias'):
                db.executemany(f'delete from {t} where sid=?', gone)
    order = sorted(range(len(jobs)), key=sizes.__getitem__)     # oldest first, so a copied record counts where it was first written
    jobs, total = [jobs[i] for i in order], sum(s[2] for s in sizes)
    results = _batches([j[:4] for j in jobs], settings, total > MANY)
    skipped, told, failed = 0, time.time(), 0
    try:
        for i, (job, batch) in enumerate(zip(jobs, results)):
            if not isinstance(batch, str):
                db.execute('savepoint one')
                try:
                    skipped += batch.skipped + _save(db, job[0], job[4], batch, now)
                except (sqlite3.IntegrityError, sqlite3.InterfaceError, sqlite3.ProgrammingError, ValueError, TypeError, AttributeError, LookupError, OverflowError) as e:
                    db.execute('rollback to one')
                    batch = type(e).__name__
                db.execute('release one')
            if isinstance(batch, str):
                unread[batch] = unread.get(batch, 0) + 1
                failed += 1
            if time.time() - told > 5:
                told = time.time()
                say(f'  read {i + 1:,} of {len(jobs):,} sessions')
    finally:
        results.close()
    db.execute('delete from ev where ts<?', (now - RECENT,))
    place(db, setup)
    return dict(sessions=len(found), read=len(jobs) - failed, unread=unread, lines=skipped)


def _save(db, reader, stamp, b, now):
    """-> how many events were left out because they claim to be from the future"""
    s, events = b.session, [e for e in b.events if e[0] <= now + AHEAD]
    db.execute('insert into ses(id,reader) values(?,?) on conflict(id) do nothing', (s.id, reader))
    sid = db.execute('select sid from ses where id=?', (s.id,)).fetchone()[0]
    if b.since is None:
        for t in ('cnt', 'ev', 'seen', 'link', 'alias'):
            db.execute(f'delete from {t} where sid=?', (sid,))
    elif b.since != 'add':
        db.execute('delete from cnt where sid=? and step>=?', (sid, b.since))
        db.execute('delete from ev where sid=? and ts>=?', (sid, b.since))
    agg, recent, last, fresh, links = {}, [], None, set(), []
    for t, k, key in events:
        if key is not None and not db.execute('insert or ignore into seen values(?,?)', (key, sid)).rowcount:
            continue                    # a copy: resumed and forked sessions repeat earlier records
        fresh.add(key)
        step = (sid, int(t // STEP * STEP), k)
        agg[step] = agg.get(step, 0) + 1
        last = max(t, last or t)
        if now - RECENT <= t:
            recent.append((sid, t, k))
    db.executemany('insert into cnt values(?,?,?,?) on conflict(sid,step,kind) do update set n=n+excluded.n', [(*k, n) for k, n in agg.items()])
    db.executemany('insert into ev values(?,?,?)', recent)
    for t, way, other, key in b.links:
        if key is None or key in fresh:         # once for each message, like the counts
            fresh.discard(key)
            links.append((sid, t, way + digest(db, other)))
    db.executemany('insert into link values(?,?,?)', links)
    db.executemany('insert or ignore into alias values(?,?)', [(digest(db, a), sid) for a in s.alias])
    db.execute('''update ses set stamp=?,state=?,cwd=?,machine=?,sub=?,prompts=?,
                  last=case when ? then max(coalesce(last,0),coalesce(?,0)) else ? end where sid=?''',
               (stamp, json.dumps(b.state), s.cwd, s.machine, s.sub, s.prompts, b.since is not None, last, last, sid))
    return len(b.events) - len(events)


def place(db, setup):
    """Work out which agent each session belongs to. Done every time, so a changed setting needs no re-reading."""
    out = []
    for sid, cwd, sub, prompts, live, *was in db.execute('select sid,cwd,sub,prompts,live,project,worker,counted from ses'):
        try:
            p = setup.place(cwd)
        except (OSError, ValueError):       # not a folder that this system can have
            p = None
        new = [p[0], p[1], int(setup.counted(dict(project=p[0], worker=p[1], sub=sub, prompts=prompts or 0, live=live)))] if p else [None, None, 0]
        if new != was:
            out.append((*new, sid))
    db.executemany('update ses set project=?,worker=?,counted=? where sid=?', out)


def mark_live(db, setup, ids):
    """Sessions that a status source says are open."""
    db.executemany('update ses set live=1 where live=0 and (id=? or sid=(select sid from alias where a=?))', [(i, digest(db, i)) for i in ids])
    if ids:
        place(db, setup)


def node_id(key):
    project, worker, sub = key
    return project + (f'\tw:{worker}' if worker else '') + (f'\ts:{sub}' if sub else '')


def progress(text):
    print(text, file=sys.stderr, flush=True)
