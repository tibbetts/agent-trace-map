"""Turn the store plus live status into the JSON the page draws. Everything that leaves passes through here."""
import bisect, math, random, secrets
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from .kinds import KINDS
from .setup import PERSON
from .store import STEP, node_id

WINDOWS = {'15m': 900, '1h': 3600, '24h': 86400}
CX, CY, RX, RY = 700, 925, 650, 560
ACTIVE = 5 * 60      # a record this new, and nothing says the agent has stopped: working
RECENTLY = 60 * 60


def decide(statuses, last, now, machine_ok):
    """statuses: what a status source says about this agent; last: time of its newest record; machine_ok: False if its machine
    was asked and did not answer. -> (state, words). Never says working without fresh evidence."""
    age = now - last if last else float('inf')
    if 'working' in statuses:
        return 'working', 'Working'
    if 'blocked' in statuses:
        return 'recent', 'Waiting for an answer'
    if not statuses and not machine_ok:
        return ('unknown', 'Status not known') if age < 86400 else ('quiet', 'Quiet')
    if not statuses and age <= ACTIVE:
        return 'working', 'Working'
    if age <= RECENTLY:
        return 'recent', 'Finished recently' if 'done' in statuses else 'Active in the last hour'
    return 'quiet', 'Open but quiet' if statuses else 'Quiet'


class Picture:
    """One consistent reading of the store: who the agents are, and every message between them."""

    def __init__(self, db, setup, now):
        self.db, self.setup, self.now = db, setup, now
        self.fold = setup.subagents == 'fold'
        self.start = setup.start or db.execute('select min(step) from cnt join ses using(sid) where counted').fetchone()[0] or int(now)
        self.of, self.facts = {}, {}
        for sid, p, w, s, machine, last in db.execute('select sid,project,worker,sub,machine,last from ses where counted'):
            k = self.of[sid] = (p, w, '' if self.fold else s)
            d = self.facts.setdefault(k, dict(subs=0, last=0, machine=None))
            d['subs'] += bool(s)
            if (last or 0) >= d['last']:
                d['last'], d['machine'] = last or 0, setup.machine(machine)
        self.known = set(self.facts)
        self.lead = {k: setup.lead(k, self.known) for k in self.known}
        self.links = list(self._links())

    def _links(self):
        """(time, agent, agent) from messages in the traces and from the setup's own source."""
        alias = dict(self.db.execute('select a,sid from alias'))
        for sid, ts, other in self.db.execute('select sid,ts,other from link'):
            got = other.startswith('from:')
            to = alias.get(other[5:] if got else other)
            a, b = self.of.get(sid), self.of.get(to)
            if a and b and a != b and not (got and not b[2]):    # between two main agents, the sender's record is enough
                yield ts, a, b
        for ts, a, b in self.setup.links(self.db):
            if a != b and (a in self.known or a == PERSON) and (b in self.known or b == PERSON):
                yield ts, a, b

    def add(self, counts, edges, k, kind, n):
        """File one count under its agent; prompts also become lines."""
        counts[k][kind] += n
        lead = self.lead[k]
        if kind == 'typed' and not lead:
            counts[k]['rich'] += n
        elif lead and (kind in ('typed', 'peer') or kind == 'start' and not self.fold):
            edges[tuple(sorted((k, lead)))] += n

    def add_link(self, counts, edges, a, b):
        if PERSON in (a, b):
            counts[b if a == PERSON else a]['rich'] += 1
        else:
            edges[tuple(sorted((a, b)))] += 1

    def window(self, name):
        counts, edges = defaultdict(lambda: defaultdict(int)), defaultdict(int)
        since = self.now - WINDOWS[name] if name in WINDOWS else 0
        q = ('select sid,kind,count(*) from ev where ts>=? and ts<=? group by 1,2' if since
             else 'select sid,kind,sum(n) from cnt where step>=? and step<=? group by 1,2')
        for sid, kind, n in self.db.execute(q, (since, self.now + 60)):
            if sid in self.of:
                self.add(counts, edges, self.of[sid], kind, n)
        for ts, a, b in self.links:
            if ts >= since:
                self.add_link(counts, edges, a, b)
        if not since:
            for k, lead in self.lead.items():
                if lead and not edges.get(tuple(sorted((k, lead)))):
                    edges[tuple(sorted((k, lead)))] = 1
        return counts, edges


def radius(deg, scale):
    return max(3.2, min(90, scale * math.sqrt(deg)))


def scale_for(deg):
    s = 72 / math.sqrt(max(deg.values(), default=0) or 1)
    if len(deg) < 4:
        s *= .6
    while sum((radius(d, s) + 9) ** 2 for d in sorted(deg.values())) > .3 * RX * RY and s > .01:
        s *= .93                    # many agents: smaller circles, so they fit
    return s


def scale_of(db, deg):
    row = db.execute("select v from meta where k='scale'").fetchone()
    if row:
        return float(row[0])
    s = scale_for(deg)
    db.execute("insert into meta values('scale',?)", (s,))
    return s


def arrange(keys, lead, R, home, pos, rng):
    """Give each agent in keys that has no place in pos a free one near its project. Those that have one never move.
    keys: in an order that says nothing about names, because it decides places. rng: chance, for the same reason."""
    first = not pos
    team = defaultdict(float)       # room that an agent's workers and subagents will need around it
    for k in keys:
        if lead[k]:
            team[lead.get(lead[k]) or lead[k]] += (2 * R[k] + 9) ** 2
    grid, cell, all_ = defaultdict(list), 60, []

    def put(k, x, y, r):
        all_.append((x, y, r, k))
        for i in range(int((x - r - 90) // cell), int((x + r + 90) // cell) + 1):
            for j in range(int((y - r - 90) // cell), int((y + r + 90) // cell) + 1):
                grid[i, j].append((x, y, r, k))
    reserve = {}
    for k in keys:
        if first and not lead[k]:
            reserve[k] = R[k] + (math.sqrt(R[k] ** 2 + team[k] * .42) - R[k])
        if k in pos:
            put(k, *pos[k], R[k])
    many = sum(not lead[k] for k in keys)       # hundreds of projects: less space between them, and no second look at the full middle
    space, full = min(20, math.sqrt(1.2 * RX * RY / max(many, 1)) - 6), defaultdict(int)
    depth = lambda k: 0 if not lead[k] else 1 + depth(lead[k])
    for k in sorted((k for k in keys if k not in pos), key=lambda k: (depth(k), -reserve.get(k, R[k]))):
        r, l = reserve.get(k, R[k]), lead[k]
        if l:
            ox, oy = pos[l]
            r0, pad = R[l] + R[k] + 8, 5
        else:
            hx, hy = home(k)
            ox, oy, r0, pad = CX + hx, CY + hy, 0, space
        turn = rng.random() * math.tau
        x, y, kin = ox, oy, {k, l, lead.get(l)}
        # With its team's room first; if the picture is too full for that, just the circle itself.
        for r, gap, tries in ((r, 2.4 if l else 6, 20000), (R[k], 6, 30000)):
            near = (lambda x, y: all_) if r > 60 else (lambda x, y: grid[int(x // cell), int(y // cell)])   # the grid reaches 90 past each circle
            for i in range(0 if l or many < 300 else full[ox, oy, gap] * 9 // 10, tries):
                d, a = r0 + gap * math.sqrt(i), turn + i * 2.39996
                x, y = ox + d * math.cos(a), oy + d * math.sin(a)
                if math.hypot((x - CX) / max(60, RX - r), (y - CY) / max(60, RY - r)) > 1:
                    continue
                if all(math.hypot(x - qx, y - qy) >= r + (R[q] if q in kin or r == R[k] and not l else qr) + pad for qx, qy, qr, q in near(x, y)):
                    full[ox, oy, gap] = i
                    break
            else:
                continue
            break
        pos[k] = (x, y)
        put(k, x, y, r)


def settle(db, setup, lead, R):
    """-> {agent: (page id, x, y)}. Ids and places are kept in the store, so nothing moves between runs."""
    stored = {i: (pub, x, y) for i, pub, x, y in db.execute('select id,pub,x,y from node')}
    ids = {k: node_id(k) for k in R}
    pos = {k: stored[i][1:] for k, i in ids.items() if i in stored}
    keys = sorted(R, key=ids.get)
    random.SystemRandom().shuffle(keys)
    arrange(keys, lead, R, lambda k: setup.home(setup.group(k[0])), pos, random.SystemRandom())
    for k in keys:
        if ids[k] not in stored:    # a random id, not a hash of the name: a hash could be matched against guessed names
            stored[ids[k]] = (secrets.token_hex(4), *pos[k])
            db.execute('insert into node values(?,?,?,?)', (ids[k], *stored[ids[k]]))
    return {k: stored[i] for k, i in ids.items()}


def tools_only(c):
    return {k: c[k] for k in KINDS if c.get(k)}


def _numbers(pic, counts, project):
    return sorted((pic.facts[k]['last'], sorted(counts[k].items())) for k in pic.facts if k[0] == project)


def build(db, setup, now, share=None):
    """-> (what the page draws, {name: time lapse}). share: a share.Share, to hide names in the finished result."""
    status, answered, _ = setup.status()
    if not db.in_transaction:
        db.execute('begin immediate')      # two runs at once must not both choose the first places
    pic = Picture(db, setup, now)
    for k, st in status.items():        # open, but nothing recorded yet
        if k not in pic.known:
            pic.facts[k] = dict(subs=0, last=0, machine=next(iter(st)))
            pic.known.add(k)
            pic.lead[k] = setup.lead(k, pic.known)
    wins = {w: pic.window(w) for w in (*WINDOWS, 'all')}
    counts, edges = wins['all']
    size = defaultdict(int)
    for k in pic.known:
        size[k[0]] += counts[k]['m']
    setup.prepare(dict(sorted(size.items(), key=lambda p: (_numbers(pic, counts, p[0]), p[0]))))      # equal sizes: ordered by other numbers, the name last
    deg = {k: counts[k]['rich'] for k in pic.known}
    for (a, b), n in edges.items():
        deg[a] += n
        deg[b] += n
    sc = scale_of(db, deg)
    R = {k: radius(d, sc) for k, d in deg.items()}
    pos = settle(db, setup, pic.lead, R)
    pub = {k: p[0] for k, p in pos.items()}
    nodes, newest = [], defaultdict(int)
    for k, d in pic.facts.items():
        text, named = setup.label(k)
        st = status.get(k, {})
        m = next((m for m in st if 'working' in st[m]), None) or next(iter(st), None) or d['machine']
        state, words = decide([s for v in st.values() for s in v], d['last'], now, answered.get(m, True))
        newest[d['machine']] = max(newest[d['machine']], int(d['last']))
        o = dict(i=pub[k], t=text, g=setup.group(k[0]), x=round(pos[k][1], 1), y=round(pos[k][2], 1), r=round(R[k], 1), s=state, sw=words,
                 m=m, last=int(d['last']), subs=d['subs'], c={}, rich={})
        for w, (c, _) in wins.items():
            if tools_only(c[k]):
                o['c'][w] = tools_only(c[k])
            if c[k]['rich']:
                o['rich'][w] = c[k]['rich']
        if named:
            o['named'] = 1
        if k[2]:
            o['sub'] = 1
        if pic.lead[k]:
            o['lead'] = pub[pic.lead[k]]
        nodes.append(o)
    nodes.sort(key=lambda o: o['i'])
    lines = defaultdict(dict)
    for w, (_, e) in wins.items():
        for (a, b), n in e.items():
            lines[a, b][w] = n
    out = dict(v=2, collected=int(now), start=int(pic.start), title=setup.title, person=setup.person, notes=setup.notes, groups=setup.groups(), nodes=nodes,
               edges=sorted(([*sorted((pub[a], pub[b])), c] for (a, b), c in lines.items()), key=lambda e: e[:2]),
               machines={m: dict(name=n, live=answered.get(m), newest=newest[m]) for m, n in setup.machines.items()}, problems=list(setup.problems()))
    films = lapses(pic, pub, timezone.utc if share else None)
    if not share:
        return out, films
    full = lambda k: ' / '.join(setup.label(q)[0] for q in dict.fromkeys([(k[0], '', ''), (k[0], k[1], ''), k]))
    return share(out, films, {pub[k]: ('Subagent' if k[2] else 'Worktree' if k[1] else 'Project', full(k)) for k in pic.facts})


def steps(name, start, now, zone=None):
    """-> (start times, name of a step). Few enough steps to watch in under a minute, whatever the length."""
    if name == 'all':
        days = (now - start) / 86400
        if days > 10:
            d, week = datetime.fromtimestamp(start, zone).replace(hour=0, minute=0, second=0, microsecond=0), days > 300
            out = []
            while d.timestamp() < now:      # midnights, local ones without a zone, so a clock change does not shift the days
                out.append(int(d.timestamp()))
                d = (d + timedelta(days=7 if week else 1)).replace(hour=0)
            return out, 'week' if week else 'day'
        size, count = (3600, math.ceil(days * 24) + 1) if days > 2 else (STEP, math.ceil(days * 96) + 1)
    else:
        size, count = {'24h': (STEP, 96), '7d': (3600, 168)}[name]
    last = int((now - 1) // size * size)
    return [last - size * i for i in range(count - 1, -1, -1)], 'hour' if size == 3600 else 'quarter'


def lapses(pic, pub, zone=None):
    """The three time lapses, as counts per agent and step. Agents are given only by their page id.
    f: per step, [agent, messages, messages with you, kind, calls, kind, calls, ...]; e: per step, [agent, agent, messages]
    born: the step in which each agent first did something (0 if before the time lapse starts)."""
    rows = [(pic.of[sid], st, k, n) for sid, st, k, n in pic.db.execute('select sid,step,kind,n from cnt where step<=?', (pic.now,)) if sid in pic.of]
    first = {}
    for k, st, _, _ in rows:
        first[k] = min(st, first.get(k, st))
    ids = sorted(first, key=pub.get)
    at = {k: i for i, k in enumerate(ids)}
    out = {}
    for name in ('24h', '7d', 'all'):
        t, size = steps(name, pic.start, pic.now, zone)
        F, E = [defaultdict(lambda: defaultdict(int)) for _ in t], [defaultdict(int) for _ in t]
        for k, st, kind, n in rows:
            i = bisect.bisect_right(t, st) - 1
            if i >= 0:
                pic.add(F[i], E[i], k, kind, n)
        for ts, a, b in pic.links:
            i = bisect.bisect_right(t, ts) - 1
            if i >= 0 and ts <= pic.now:
                pic.add_link(F[i], E[i], a, b)
        flat = lambda c: [x for j, k in enumerate(KINDS) if c.get(k) for x in (j, c[k])]
        out[name] = dict(v=2, collected=int(pic.now), size=size, t=t, ids=[pub[k] for k in ids], kinds=list(KINDS),
                         born=[max(0, bisect.bisect_right(t, first[k]) - 1) for k in ids],
                         f=[sorted([at[k], c['m'], c['rich'], *flat(c)] for k, c in f.items() if k in at) for f in F],
                         e=[sorted([*sorted((at[a], at[b])), n] for (a, b), n in e.items() if a in at and b in at) for e in E])
    return out
