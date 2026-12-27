"""Share-safe mode: a hidden name must not be readable, and must not show in anything else either."""
import json, math, os, random, re, subprocess, sys, time, unittest, urllib.request

from helpers import NOW, SCRIPT, SECRET, Case, call, user
from agenttracemap import build, serve
from agenttracemap.sample import PROJECTS, TYPES, WORKTREES, write_sample
from agenttracemap.setup import Setup
from agenttracemap.share import Share, visible

AREAS = sorted({p[0] for p in PROJECTS})
HIDDEN = sorted({p[1] for p in PROJECTS} - {'orchard-api'}) + AREAS + sorted(w for ws in WORKTREES.values() for w in ws) + TYPES


def renamed(src, dst, new):
    """The same archive with other names. new: {folder or type name: its new one}. Everything else stays, file times included."""
    path = lambda cwd: '/'.join(new.get(x, x) for x in cwd.split('/'))
    slug = {}
    for folder, _, files in sorted(os.walk(src)):
        for name in files:
            if name.endswith('.jsonl'):
                with open(os.path.join(folder, name)) as f:
                    d = json.loads(f.readline())
                cwd = d.get('cwd') or d.get('payload', {}).get('cwd')
                slug[cwd.replace('/', '-').replace('.', '-')] = path(cwd).replace('/', '-').replace('.', '-')
    for folder, _, files in os.walk(src):
        for name in files:
            old = os.path.join(folder, name)
            to = os.path.join(dst, *(slug.get(x, x) for x in os.path.relpath(old, src).split(os.sep)))
            os.makedirs(os.path.dirname(to), exist_ok=True)
            with open(old) as f, open(to, 'w') as g:
                for line in f:
                    d = json.loads(line)
                    for o in (d, d.get('payload', {})):
                        if 'cwd' in o:
                            o['cwd'] = path(o['cwd'])
                    if 'agentType' in d:
                        d['agentType'] = new.get(d['agentType'], d['agentType'])
                    g.write(json.dumps(d) + '\n')
            st = os.stat(old)
            os.utime(to, ns=(st.st_atime_ns, st.st_mtime_ns))


class Property(Case):
    """Only the hidden names differ, and chance is held fixed: then the shared file must be the same, byte for byte."""

    def shared(self, where, setup):
        from agenttracemap import store
        db = store.open_store(':memory:')
        self.addCleanup(db.close)
        store.update(db, setup, {'claude': [where + '/claude'], 'codex': [where + '/codex']}, NOW)
        share = Share(['orchard-api'], random.Random(5))
        first = serve.one_file(*build.build(db, setup, NOW, share))
        again = build.build(db, setup, NOW, share)[0]
        self.assertEqual(json.dumps(again, separators=(',', ':'))[:-1].replace('<', '\\u003c').split('"nodes":')[1].split('"machines"')[0],
                         first.split('"nodes":')[1].split('"machines"')[0])         # a refresh moves nothing
        return first

    def check(self, make):
        """make({old name: new}) -> a Setup"""
        a = self.dir + '/a'
        write_sample(a, 130, now=NOW)
        pages = [self.shared(a, make({n: n for n in HIDDEN}))]
        backwards = {n: f'{chr(122 - i // 26)}{chr(122 - i % 26)}-{"x" * (i % 7)}' for i, n in enumerate(sorted(HIDDEN))}     # sorts the other way round
        shuffled = dict(zip(HIDDEN, random.Random(3).sample(HIDDEN, len(HIDDEN))))
        for i, new in enumerate((backwards, shuffled)):
            renamed(a, f'{self.dir}/b{i}', new)
            pages.append(self.shared(f'{self.dir}/b{i}', make(new)))
        self.assertIn('"t":"orchard-api"', pages[0])
        for p in pages[1:]:
            self.assertTrue(p == pages[0], next((p[max(0, i - 80):i + 80], pages[0][max(0, i - 80):i + 80]) for i, (x, y) in enumerate(zip(p, pages[0])) if x != y) if p != pages[0] else '')

    def test_automatic_groups(self):
        self.check(lambda new: Setup())

    def test_folded(self):
        self.check(lambda new: Setup({'subagents': 'fold'}))

    def test_settings(self):
        self.check(lambda new: Setup({'title': 'Of ' + new['home'], 'person': new['games'], 'names': {new['tidepool']: 'The ' + new['tidepool']},
                                      'groups': {new['work']: [f'/sample/{new["work"]}/*'], new['Plan']: {'projects': [new['tidepool'], new['recipe-box']], 'color': '#123456'}}}))

    def test_adapter(self):
        def make(new):
            class Mine(Setup):
                title, person, notes = new['work'], new['home'], [new['games']]
                machines = dict(sorted({new['docs']: new['Plan'], new['coupons']: 'at ' + new['Explore']}.items()))

                def machine(self, name):
                    return new['docs']

                def label(self, key):
                    return ' '.join(key).upper() if 'orchard-api' not in key[0] else super().label(key)[0], True

                def groups(self):
                    return sorted((dict(g, name=g['name'] + '!', color='#0000%02x' % len(g['name'])) for g in super().groups()), key=lambda g: g['name'])

                def home(self, group):
                    return len(self.groups()[0]['name']) * 9, 5

                def status(self):
                    return {}, {new['docs']: False}, set()

                def problems(self):
                    return ['Could not read ' + new['tidepool']]
            return Mine()
        self.check(make)


class Hidden(Case):
    def fill(self):
        for i, p in enumerate(('/home/pat/clientx/dealname', '/home/pat/clientx/zebraproj', '/home/pat/quietfolder/kite', '/home/pat/quietfolder/oak/.worktrees/leafname')):
            self.write(f'c/p{i}/s.jsonl', [user(f'{i}u', NOW - 900, cwd=p), call(f'{i}c', NOW - 60, cwd=p)])
        self.write('c/p0/s/subagents/agent-q.jsonl', [user('qu', NOW - 900, cwd='/home/pat/clientx/dealname'), call('qc', NOW - 60)])
        with open(self.dir + '/c/p0/s/subagents/agent-q.meta.json', 'w') as f:
            f.write('{"agentType":"legal-helper","description":"%s"}' % SECRET)
        self.update()

    def test_only_allowed_names_are_seen(self):
        self.fill()
        ids = {n['i'] for n in self.build()[0]['nodes']}
        for show, seen in {(): [], ('kite',): ['kite'], ('oak',): [], ('leafname',): [], ('oak / leafname',): ['leafname'], ('dealname', 'dealname / legal-helper'): ['dealname', 'dealname / legal-helper'], ('legal-helper',): [], ('dealname',): ['dealname'],
                           ('dealname / legal-helper',): ['legal-helper'], ('clientx',): ['clientx'], ('kite', 'nosuch'): ['kite']}.items():
            page, lapses = self.build(share=Share(show))
            self.assertEqual(visible(page), seen, show)
            html = serve.one_file(page, lapses)
            for word in ('clientx', 'dealname', 'zebraproj', 'oak', 'leafname', 'legal-helper', 'quietfolder', '/home/pat', SECRET):
                (self.assertIn if word in ' / '.join(seen).split(' / ') else self.assertNotIn)(word, html)
            self.assertFalse(ids & {n['i'] for n in page['nodes']})
        for share in (None, Share(['kite'])):
            page = self.build(share=share)[0]
            page['nodes'][0]['t'], page['groups'][0]['name'], page['problems'] = 'Leaky', 'Drip', ['Pat is out']
            self.assertLessEqual({'Leaky', 'Drip', 'Pat is out'}, {x for name in visible(page) for x in name.split(' / ')})              # the list is read from the page itself

    def test_adapter_from_the_command_line(self):
        self.run_('sample', 'arch', '--sessions', '20')
        with open(self.dir + '/mine.py', 'w') as f:
            f.write('''from agenttracemap.setup import Setup
class Mine(Setup):
    title, person, notes, machines = 'Acme agents', 'Patricia', ['Acme only'], {'pats-laptop': 'the laptop of Pat', 'acme-server': 'Acme'}
    def machine(self, name): return 'pats-laptop'
    def label(self, key): return 'Acme ' + ' '.join(key), True
    def groups(self): return [dict(g, name='Acme ' + g['name']) for g in super().groups()]
    def problems(self): return ['The Acme server is down.']
''')
        r = self.run_('html', '--share', '--claude', 'arch/claude', '--data', 'data', '--adapter', 'mine.py', '-o', 'o.html')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('can be seen: none', r.stdout)
        for word in ('cme', 'atricia', 'pats-', 'of Pat', 'orchard', '/sample'):
            self.assertNotIn(word, self.read('o.html'))

    def test_places_do_not_answer_guesses(self):
        """The angle of a circle around its project must not be one that can be worked out from its name."""
        self.run_('sample', 'arch', '--sessions', '60')
        self.run_('html', '--claude', 'arch/claude', '--codex', 'arch/codex', '--data', 'data', '-o', 'plain.html')          # a store with places already
        self.run_('html', '--share', '--claude', 'arch/claude', '--codex', 'arch/codex', '--data', 'data', '-o', 'share.html')
        names = [f'/sample/{a}/{p}' for a, p, _ in PROJECTS]
        names += [f'{n}\tw:{w}' for n in names for w in WORKTREES.get(n.split('/')[-1], [])]
        names += [f'{n}\ts:{t}' for n in names for t in TYPES]
        turns = [random.Random(n).random() * 6.3 for n in names]
        for file in ('plain.html', 'share.html'):
            nodes = {n['i']: n for n in self.page(file)['map.json']['nodes']}
            out = [n for n in nodes.values() if 'lead' in n]
            angle = lambda n: math.atan2(n['y'] - nodes[n['lead']]['y'], n['x'] - nodes[n['lead']]['x'])
            hits = sum(any(abs(math.remainder(angle(n) - t, math.tau)) < .002 for t in turns) for n in out)
            self.assertGreater(len(out), 20)
            self.assertLess(hits, len(out) * .5)
        plain, share = ({(n['x'], n['y']) for n in self.page(f)['map.json']['nodes'] if 'lead' in n} for f in ('plain.html', 'share.html'))
        self.assertFalse(plain & share)

    def test_two_pages_on_one_data_folder(self):
        self.run_('sample', 'arch', '--sessions', '20')
        where = ['--claude', 'arch/claude', '--data', 'data']
        self.run_('html', *where)                                                          # so that both start at once
        running = [subprocess.Popen([sys.executable, SCRIPT, 'serve', *more, *where], cwd=self.dir, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True) for more in (['--share'], [])]
        try:
            urls = []
            for p in running:
                line = ''
                while 'http://' not in line:
                    line = p.stdout.readline()
                    self.assertTrue(line, 'the server stopped')
                urls.append(re.search(r'http://\S+', line)[0])
            get = lambda url: urllib.request.urlopen(url, timeout=10).read().decode()
            for name in ('map.json', 'lapse-all.json'):
                shared, plain = get(urls[0] + name), get(urls[1] + name)
                self.assertNotEqual(shared, plain)
                self.assertNotIn('orchard-api', shared)
            self.assertIn('orchard-api', get(urls[1] + 'map.json'))
        finally:
            for p in running:
                p.terminate()
                p.wait(10)
                p.stdout.close()

    def test_html_never_writes_over_the_shared_file(self):
        self.run_('sample', 'arch', '--sessions', '60')
        where = ['--claude', 'arch/claude', '--data', 'data']
        self.run_('html', '--share', *where)
        self.run_('html', *where)
        self.assertNotIn('orchard', self.read('agent-trace-map-share.html'))
        self.assertIn('orchard', self.read('agent-trace-map.html'))


if __name__ == '__main__':
    unittest.main()
