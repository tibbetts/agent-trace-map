"""Share-safe mode: the last step before a picture leaves. It gets the finished page, whatever a setup or adapter put in it, and
makes a new one from counts, times and the names that are allowed.

A hidden name must not show in anything else either. So ids, places, colors and every order come from the numbers and from
chance, never from a name: with other hidden names, the same archive gives the same picture.

Times are rounded to the steps of the time lapses, and days are UTC days, so the times say nothing more than the time lapses do."""
import hashlib, itertools, json, random, re
from collections import Counter

from .build import arrange, radius, scale_for
from .setup import COLORS, HOMES, LIGHT, NOTES

TITLE, PERSON, OTHER = "What one person's coding agents are doing", 'The person', 'Other projects'
PROBLEM = 'Some sources could not be read, so something may be missing.'
OURS = re.compile(r'(?:Project|Worktree|Subagent|Other projects|Group \d+|computer \d+|this computer)$')


def _digest(*parts):
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()


def _coarse(t, now):
    """A time, no finer than the time lapse that shows it."""
    size = 900 if now - t < 86400 else 3600 if now - t < 7 * 86400 else 86400
    return int(t // size * size)


class Share:
    """show: names that may be seen: a project or group by its name, a worktree or subagent type as 'project / worktree / type'.
    Keeps ids, places and group numbers while the program runs, so that a page that refreshes itself holds still."""

    def __init__(self, show=(), rng=None):
        self.show, self.rng = set(show), rng or random.SystemRandom()
        self.ids, self.pos, self.groups, self.scale = {}, {}, {}, None

    def __call__(self, page, lapses, names):
        """names: {page id: (kind of agent, full name)}"""
        nodes = {n['i']: n for n in page['nodes']}
        text = {i: nodes[i]['t'] if names[i][1] in self.show else None for i in nodes}
        near = {i: [] for i in nodes}
        for a, b, n in page['edges']:
            near[a].append((b, n))
            near[b].append((a, n))
        sig, group = self._signatures(nodes, lapses, names, text, near)
        order = sorted(nodes, key=lambda i: sig[i])          # agents that are alike in everything can change places unnoticed
        for i in order:
            while i not in self.ids:
                new = f'{self.rng.getrandbits(32):08x}'
                if new not in self.ids.values():
                    self.ids[i] = new

        given = {g['k']: g for g in page['groups'] if g['k'] in group}
        number = {}                      # a group keeps the number that most of its agents had before
        for (k, i), _ in Counter((n['g'], self.groups[i]) for i, n in nodes.items() if i in self.groups).most_common():
            if k not in number and i not in number.values():
                number[k] = i
        for k in sorted(given, key=lambda k: ('rest' in given[k], group[k])):
            if k not in number:
                number[k] = next(i for i in itertools.count() if i not in {*number.values(), *self.groups.values()})
        self.groups.update({i: number[n['g']] for i, n in nodes.items()})
        groups = []
        for k in sorted(given, key=number.get):
            name, i, rest = given[k]['name'], number[k], 'rest' in given[k]
            color = COLORS[-1] if rest else COLORS[i % 5]
            groups.append(dict(k=f'g{i}', name=name if name in self.show else OTHER if rest else f'Group {i + 1}', color=color, light=color in LIGHT))

        deg = {i: nodes[i]['rich'].get('all', 0) + sum(n.get('all', 0) for _, n in near[i]) for i in order}
        self.scale = self.scale or scale_for(deg)
        R = {i: radius(deg[i], self.scale) for i in order}
        home = lambda i: HOMES[number[nodes[i]['g']] % len(HOMES)]
        arrange(order, {i: nodes[i].get('lead') for i in order}, R, home, self.pos, self.rng)

        machines = sorted(page['machines'], key=lambda m: (_digest(sorted(sig[i] for i in order if nodes[i]['m'] == m)), page['machines'][m]['newest'], str(page['machines'][m]['live'])))
        computer = {m: f'm{j}' for j, m in enumerate(machines)}
        now, out = page['collected'], []
        for i in order:
            n = nodes[i]
            o = dict(i=self.ids[i], t=text[i] or names[i][0], g=f"g{number[n['g']]}", x=round(self.pos[i][0], 1), y=round(self.pos[i][1], 1), r=round(R[i], 1),
                     s=n['s'], sw=n['sw'], m=computer.get(n['m'], 'm?'), last=_coarse(n['last'], now), subs=n['subs'], c=n['c'], rich=n['rich'])
            if text[i]:
                o['named'] = 1
            if names[i][0] == 'Subagent':
                o['sub'] = 1
            if n.get('lead'):
                o['lead'] = self.ids[n['lead']]
            out.append(o)
        new = self.ids.get
        # The end of the last quarter of an hour, not its start, or records would seem to be behind.
        newest = {m: min(now // 60 * 60, _coarse(v['newest'], now) + 900) if v['newest'] else 0 for m, v in page['machines'].items()}
        return dict(v=page['v'], utc=1, collected=now // 60 * 60, start=page['start'] // 86400 * 86400, title=TITLE, person=PERSON, notes=list(NOTES), groups=groups,
                    nodes=sorted(out, key=lambda o: o['i']), edges=sorted(([*sorted((new(a), new(b))), n] for a, b, n in page['edges']), key=lambda e: e[:2]),
                    machines={computer[m]: dict(name='this computer' if len(machines) == 1 else f'computer {j + 1}', live={True: True, False: False}.get(page['machines'][m]['live']),
                                                newest=newest[m]) for j, m in enumerate(machines)},
                    problems=[PROBLEM] if page['problems'] else []), {w: self._lapse(l) for w, l in lapses.items()}

    def _signatures(self, nodes, lapses, names, text, near):
        """What tells each agent, and each group, apart without its name: its own numbers, then its neighbors', and so on."""
        track = {i: [] for i in nodes}
        for w in sorted(lapses):
            l = lapses[w]
            for s, rows in enumerate(l['f']):
                for a, *rest in rows:
                    track[l['ids'][a]].append((w, s, rest))
        sig = {i: _digest(names[i][0], text[i], n['s'], n['sw'], n['last'], n['subs'], n['c'], n['rich'], track[i]) for i, n in nodes.items()}
        while True:
            members = {}
            for i, n in nodes.items():
                members.setdefault(n['g'], []).append(sig[i])
            group = {k: _digest(sorted(v)) for k, v in members.items()}
            new = {i: _digest(sig[i], group[n['g']], sig.get(n.get('lead')), sorted((sig[j], sorted(e.items())) for j, e in near[i])) for i, n in nodes.items()}
            if len(set(new.values())) == len(set(sig.values())):
                return new, group
            sig = new

    def _lapse(self, l):
        ids = [self.ids[i] for i in l['ids']]
        order = sorted(range(len(ids)), key=ids.__getitem__)
        at = {old: new for new, old in enumerate(order)}
        return dict(v=l['v'], collected=l['collected'] // 60 * 60, size=l['size'], t=l['t'], ids=[ids[j] for j in order], kinds=l['kinds'], born=[l['born'][j] for j in order],
                    f=[sorted([at[a], *rest] for a, *rest in rows) for rows in l['f']],
                    e=[sorted([*sorted((at[a], at[b])), n] for a, b, n in rows) for rows in l['e']])


def visible(page):
    """Every name that can be read in a finished share-safe page. A worktree or subagent type comes after the visible names it belongs to."""
    nodes = {n['i']: n for n in page['nodes']}

    def full(n):
        up = nodes.get(n.get('lead'))
        return (full(up) + ' / ' if up and not OURS.match(up['t']) else '') + n['t']
    names = [full(n) for n in nodes.values() if not OURS.match(n['t'])]
    names += [t for t in [*(g['name'] for g in page['groups']), *(m['name'] for m in page['machines'].values())] if not OURS.match(t)]
    names += [t for t, ours in ((page['title'], TITLE), (page['person'], PERSON)) if t != ours] + [t for t in page['problems'] if t != PROBLEM] + [t for t in page['notes'] if t not in NOTES]
    return sorted(set(names))
