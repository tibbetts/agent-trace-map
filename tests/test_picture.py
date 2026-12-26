import json, math, os, subprocess, sys, threading, unittest, urllib.error, urllib.request

from helpers import NOW, ROOT, SECRET, Case, call, user
from tracemap import build, serve, setup
from tracemap.kinds import KINDS, configure, kind
from tracemap.sample import write_sample
from tracemap.setup import PERSON, Setup

SCRIPT = os.path.join(ROOT, 'skills/trace-map/scripts/trace_map.py')


class Picture(Case):
    def project(self, name, times, n=1):
        base = abs(hash((name, n))) % 10 ** 9
        self.write(f'c/{name.replace("/", "-")}/{n}.jsonl', [user(f'{base}-0', times[0], cwd=name)] + [call(f'{base}-{i}', t, cwd=name) for i, t in enumerate(times[1:], 1)])

    def test_windows_and_time_lapses_add_up(self):
        self.project('/w/app', [NOW - 90000, NOW - 80000, NOW - 3000, NOW - 1000, NOW - 100])
        self.project('/w/lib', [NOW - 86400 * 30 + i * 3600 for i in range(700)])
        self.update()
        page, lapses = self.build()
        by = {n['t']: n for n in page['nodes']}
        self.assertEqual([by['app']['c'][w]['git'] for w in ('15m', '1h', '24h', 'all')], [1, 3, 4, 4])
        calls = lambda l: sum(sum(row[4::2]) for f in l['f'] for row in f)
        self.assertEqual(calls(lapses['all']), sum(n['c']['all']['git'] for n in page['nodes']))
        self.assertEqual(calls(lapses['24h']), 4 + by['lib']['c'].get('24h', {}).get('git', 0))
        self.assertEqual([len(lapses[k]['t']) for k in ('24h', '7d')], [96, 168])
        self.assertTrue(all(a < b for l in lapses.values() for a, b in zip(l['t'], l['t'][1:])))

    def test_step_counts_stay_watchable(self):
        for days in (.01, 1, 3, 9.9, 11, 200, 299, 301, 1500):
            t, size = build.steps('all', NOW - days * 86400, NOW)
            self.assertLessEqual(len(t), 305)
            self.assertLessEqual(t[0], NOW - days * 86400)
            self.assertLess(t[-1], NOW)

    def test_places_are_kept_and_do_not_overlap(self):
        write_sample(self.dir, 120, now=NOW)
        where = dict(claude=[self.dir + '/claude'], codex=[self.dir + '/codex'])
        self.update(**where)
        page, _ = self.build()
        ns = page['nodes']
        close = [(a['t'], b['t']) for i, a in enumerate(ns) for b in ns[i + 1:] if math.hypot(a['x'] - b['x'], a['y'] - b['y']) < a['r'] + b['r']]
        self.assertGreater(len(ns), 40)
        self.assertEqual(close, [])
        before = {n['i']: (n['x'], n['y']) for n in ns}
        self.project('/sample/work/brand-new', [NOW - 500, NOW - 400])
        self.update(**where, )
        self.update(claude=[self.dir + '/c'])
        after = {n['i']: (n['x'], n['y']) for n in self.build()[0]['nodes']}
        self.assertEqual(len(after), len(before) + 1)
        self.assertEqual({k: after[k] for k in before}, before)

    def test_decide(self):
        for st, age, ok, want in [(['working'], 9999, True, 'working'), (['idle', 'working'], 9999, True, 'working'), (['blocked'], 99999, True, 'recent'),
                                  (['done'], 60, True, 'recent'), (['done'], 7200, True, 'quiet'), (['idle'], 60, True, 'recent'), (['idle'], 7200, True, 'quiet'),
                                  ([], 60, True, 'working'), ([], 1200, True, 'recent'), ([], 7200, True, 'quiet'), ([], 60, False, 'unknown'), ([], 9e5, False, 'quiet')]:
            self.assertEqual(build.decide(st, NOW - age, NOW, ok)[0], want, (st, age, ok))
        self.assertEqual(build.decide([], None, NOW, True)[0], 'quiet')

    def test_adapter(self):
        self.project('/w/app', [NOW - 5000, NOW - 4000])
        self.project('/w/lib', [NOW - 5000, NOW - 4000])
        a, b = ('/w/app', '', ''), ('/w/lib', '', '')

        class Mine(Setup):
            person = 'Sam'
            machines = {'local': 'the desk', 'far': 'the attic'}

            def status(self):
                return {a: {'local': ['working']}, ('/w/unseen', '', ''): {'far': ['idle']}}, {'local': True, 'far': False}, set()

            def links(self, store):
                return [(NOW - 100, a, b), (NOW - 100, PERSON, b), (NOW - 100, a, ('/nowhere', '', ''))]

            def problems(self):
                return ['The mail list could not be read.']
        self.setup_ = Mine()
        self.update()
        page, lapses = self.build()
        by = {n['t']: n for n in page['nodes']}
        self.assertEqual((by['app']['s'], by['lib']['s'], by['unseen']['m']), ('working', 'quiet', 'far'))
        self.assertEqual((len(page['edges']), by['lib']['rich']['15m'], page['person'], page['machines']['far']['live']), (1, 1, 'Sam', False))
        self.assertEqual(sum(len(e) for e in lapses['24h']['e']), 1)


class Finding(Case):
    def test_projects_and_worktrees(self):
        main, tree = self.dir + '/code/app', self.dir + '/code/app-fix'
        os.makedirs(main + '/.git/worktrees/app-fix')
        os.makedirs(main + '/src/deep')
        os.makedirs(tree + '/src')
        with open(tree + '/.git', 'w') as f:
            f.write(f'gitdir: {main}/.git/worktrees/app-fix\n')
        old, setup.TEMP = setup.TEMP, setup.re.compile('^/nowhere/')       # the test's own folder is a temporary one
        self.addCleanup(setattr, setup, 'TEMP', old)
        s = Setup({'ignore': ['scratch*']})
        for cwd, want in {main: (main, ''), main + '/src/deep': (main, ''), tree + '/src': (main, 'app-fix'), '/gone/app/.claude/worktrees/x/src': ('/gone/app', 'x'),
                          '/gone/app/.worktrees/y': ('/gone/app', 'y'), '/gone/app': ('/gone/app', ''), '/gone/scratch1': None, '': None, None: None}.items():
            self.assertEqual(s.place(cwd), want, cwd)

    def test_prompts_and_login_names_never_become_names(self):
        s = Setup()
        ps = [s.place(c)[0] for c in ('/home/pat/Documents/Codex/2030-01-02/why-does-my-knee-hurt', '/home/pat/Documents/Codex/2030-01-03/x/y', '/tmp/a/b', '/private/var/folders/q',
                                      '/home/pat', '/home/pat/app', '/home/pat/work/app', '/home/pat/other')]
        self.assertEqual(len(set(ps)), 6)
        s.prepare(dict.fromkeys(ps, 1))
        names = [s.label((p, '', ''))[0] for p in ps] + [g['name'] for g in s.groups()]
        self.assertEqual(names[:8], ['Codex chats', 'Codex chats', 'temporary folders', 'temporary folders', 'home folder', '~/app', 'work/app', 'other'])
        for word in ('pat', 'knee'):
            self.assertFalse([n for n in names if word in n])

    def test_groups(self):
        sizes = {'/h/work/a': 9, '/h/work/b': 5, '/h/play/c': 4, '/h/play/a': 3, '/h/x': 1}
        s = Setup()
        s.prepare(sizes)
        self.assertEqual([g['name'] for g in s.groups()], ['work', 'play', 'Other projects'])
        self.assertEqual(s.label(('/h/play/a', '', ''))[0], 'play/a')
        s = Setup({'groups': {'Paid': ['work/a', 'b'], 'Fun': {'projects': ['/h/play/*'], 'color': '#123456'}}, 'names': {'x': 'Attic'}})
        s.prepare(sizes)
        self.assertEqual([(g['name'], g['color']) for g in s.groups()][1], ('Fun', '#123456'))
        self.assertEqual([s.group(p) for p in sizes], ['g0', 'g0', 'g1', 'g1', 'g2'])
        self.assertEqual(s.label(('/h/x', '', ''))[0], 'Attic')
        s = Setup()
        s.prepare({'/a/src/x': 3, '/a/src/y': 2, '/b/src/z': 2, '/b/src/w': 1})      # two parent folders of the same name
        self.assertEqual([g['name'] for g in s.groups()], ['a/src', 'b/src'])
        s = Setup()
        s.prepare({'/h/one': 1})
        self.assertEqual(len(s.groups()), 1)


class Privacy(Case):
    KEYS = {'i', 't', 'g', 'x', 'y', 'r', 's', 'sw', 'm', 'last', 'subs', 'c', 'rich', 'named', 'lead', 'sub'}

    def fill(self):
        for i, p in enumerate(('/home/pat/clientx/dealname', '/home/pat/clientx/zebraproj', '/home/pat/quietfolder/kite', '/home/pat/quietfolder/oak/.worktrees/leafname')):
            self.write(f'c/p{i}/s.jsonl', [user(f'{i}u', NOW - 900, cwd=p), call(f'{i}c', NOW - 60, cwd=p)])
        self.write('c/p0/s/subagents/agent-q.jsonl', [user('qu', NOW - 900, cwd='/home/pat/clientx/dealname'), call('qc', NOW - 60)])
        with open(self.dir + '/c/p0/s/subagents/agent-q.meta.json', 'w') as f:
            f.write('{"agentType":"legal-helper","description":"%s"}' % SECRET)
        self.update()

    def check_shape(self, page, lapses):
        for n in page['nodes']:
            self.assertLessEqual(set(n), self.KEYS)
            for c in n['c'].values():
                self.assertLessEqual(set(c), set(KINDS))
        for l in lapses.values():
            self.assertEqual(set(l), {'v', 'collected', 'size', 't', 'ids', 'kinds', 'born', 'f', 'e'})
            for x in [*l['t'], *l['born'], *(x for k in 'fe' for step in l[k] for row in step for x in row)]:
                self.assertIs(type(x), int)

    def test_no_content_or_paths(self):
        self.fill()
        page, lapses = self.build()
        self.check_shape(page, lapses)
        html = serve.one_file(page, lapses)
        self.assertIn('dealname', html)
        for word in (SECRET, 'git push', '/home/pat', 'pat/'):
            self.assertNotIn(word, html)

    def test_share_hides_every_name_but_those_allowed(self):
        self.fill()
        ids = {n['i'] for n in self.build()[0]['nodes']}
        self.setup_.person, self.setup_.title, self.setup_.machines = 'Patricia', 'Agents at Acme', {'local': 'pats-laptop'}
        self.setup_.share_safe(['kite'])
        page, lapses = self.build()
        self.check_shape(page, lapses)
        html = serve.one_file(page, lapses)
        for word in ('Patricia', 'Acme', 'pats-laptop', 'clientx', 'dealname', 'zebraproj', 'oak', 'leafname', 'legal-helper', 'quietfolder', '/home/pat', SECRET):
            self.assertNotIn(word, html)
        self.assertEqual({n['t'] for n in page['nodes']}, {'kite', 'Project', 'Worktree', 'Subagent'})
        self.assertEqual([n['t'] for n in page['nodes'] if 'named' in n], ['kite'])
        for show, seen in ((['oak'], set()), (['dealname'], {'dealname'}), (['leafname'], {'leafname'})):      # each name is allowed by itself
            self.setup_.share_safe(show)
            self.assertEqual({n['t'] for n in self.build()[0]['nodes'] if 'named' in n}, seen)
        self.assertFalse(ids & {n['i'] for n in page['nodes']})

    def test_names_cannot_break_out_of_the_page(self):
        self.write('c/p/s.jsonl', [call(1, NOW - 60, cwd='/w/<script>alert(1)</script>')])
        self.update()
        self.assertNotIn('<script>alert', serve.one_file(*self.build()))

    def test_one_file_asks_the_network_for_nothing(self):
        self.fill()
        html = serve.one_file(*self.build())
        import re
        self.assertEqual(re.findall(r'(?:src|href)="(?!data:)[^"]+"|@import|url\((?!data:)', html), [])
        self.assertEqual({u for u in re.findall(r'https?://[^\s"\'<>)]+', html)}, {'http://www.w3.org/2000/svg'})

    def test_server_gives_only_its_files(self):
        self.fill()
        serve.publish(self.dir, *self.build())
        with open(self.dir + '/store.db', 'w') as f:
            f.write(SECRET)
        web = serve.server(self.dir, 0)
        self.addCleanup(web.server_close)
        self.addCleanup(web.shutdown)
        threading.Thread(target=web.serve_forever, daemon=True).start()
        self.assertEqual(web.server_address[0], '127.0.0.1')

        def get(path, **headers):
            try:
                with urllib.request.urlopen(urllib.request.Request(f'http://127.0.0.1:{web.server_address[1]}{path}', headers=headers)) as r:
                    return r.status
            except urllib.error.HTTPError as e:
                return e.code
        self.assertEqual([get(p) for p in ('/', '/map.json', '/lapse-all.json', '/app.js')], [200] * 4)
        self.assertEqual([get(p) for p in ('/store.db', '/../store.db', '/config.json', '/%2e%2e/store.db')], [404] * 4)
        self.assertEqual(get('/map.json', Host='evil.example'), 403)


class Kinds(unittest.TestCase):
    def test_commands(self):
        for cmd, want in {'git status': 'git', 'cd /x && git commit -m "a"': 'git', 'cat a.txt | head': 'read', 'uv run pytest -q': 'tests', 'npm run build': 'tests',
                          'python3 x.py': 'scripts', 'ssh host ls': 'data', 'sqlite3 a.db .schema': 'data', 'curl -s http://x': 'web', "cat > f <<'E'\nhi\nE": 'edit',
                          'claude -p hi': 'agents', 'FOO=1 timeout 5 gh pr list': 'git', 'digit-thing': 'other', 'echo git': 'read'}.items():
            self.assertEqual(kind('Bash', json.dumps({'command': cmd, 'description': 'run git'})), want, cmd)
            self.assertEqual(kind('Bash', {'command': cmd}), want, cmd)

    def test_tools_and_settings(self):
        for name, want in {'Read': 'read', 'Edit': 'edit', 'Agent': 'agents', 'WebSearch': 'web', 'mcp__mail__x': 'apps', 'mcp__chrome__go': 'web', 'ToolSearch': 'other', '': 'other'}.items():
            self.assertEqual(kind(name, '{}'), want, name)
        self.assertEqual([kind('Bash', x) for x in ('not json', None, [], 5)], ['other'] * 4)
        self.addCleanup(configure)
        configure(commands=['pigeon'], wrappers=[r'careful\s+\d+'], tools=['pigeon'])
        self.assertEqual([kind('Bash', {'command': 'careful 5 pigeon send'}), kind('mcp__pigeon__send', {}), kind('Bash', {'command': 'careful 5 git log'})], ['agents', 'agents', 'git'])


class CommandLine(Case):
    def run_(self, *a):
        return subprocess.run([sys.executable, SCRIPT, *a], capture_output=True, text=True, cwd=self.dir)

    def test_whole_run(self):
        self.assertEqual(self.run_('sample', 'arch', '--sessions', '40').returncode, 0)
        where = ['--claude', 'arch/claude', '--codex', 'arch/codex', '--data', 'data']
        r = self.run_('html', *where, '-o', 'out.html')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('use --share', r.stdout)
        self.assertIn('0 were new', self.run_('projects', *where).stderr)
        r = self.run_('html', '--share', *where, '-o', 'share.html')
        self.assertIn('Names that can be seen: none', r.stdout)
        self.assertNotIn('orchard', open(self.dir + '/share.html').read())
        self.assertEqual(os.stat(self.dir + '/data/store.db').st_mode & 0o77, 0)

    def test_adapter_file(self):
        self.run_('sample', 'arch', '--sessions', '10')
        with open(self.dir + '/mine.py', 'w') as f:
            f.write("from tracemap.setup import Setup\nclass Mine(Setup):\n    title = 'Seen by my adapter'\n")
        r = self.run_('html', '--claude', 'arch/claude', '--data', 'data', '--adapter', 'mine.py', '-o', 'o.html')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('Seen by my adapter', open(self.dir + '/o.html').read())

    def test_a_wrong_folder_does_not_lose_history(self):
        self.run_('sample', 'arch', '--sessions', '10')
        both = ['--claude', 'arch/claude', '--codex', 'arch/codex', '--data', 'data']
        n = self.run_('projects', *both).stdout
        for bad in (['--claude', 'arch/codex', '--data', 'data'], ['--claude', 'arch/claude', '--data', 'data'], ['--claude', 'nowhere', '--data', 'data']):
            r = self.run_('projects', *bad)
            self.assertNotEqual(r.returncode, 0)
            self.assertNotIn('Traceback', r.stderr)
        os.rename(self.dir + '/arch/codex', self.dir + '/moved')
        os.mkdir(self.dir + '/arch/codex')
        self.assertEqual(self.run_('projects', *both).stdout, n)

    def test_the_store_holds_no_text(self):
        self.run_('sample', 'arch', '--sessions', '10')
        self.run_('html', '--claude', 'arch/claude', '--codex', 'arch/codex', '--data', 'data')
        import sqlite3
        db = sqlite3.connect(self.dir + '/data/store.db')
        self.addCleanup(db.close)
        dump = '\n'.join(db.iterdump())
        self.assertGreater(len(dump), 5000)
        for word in ('ade-up output', 'Made up', 'made-up prompt', 'pytest', 'git status'):
            self.assertNotIn(word, dump)
            self.assertNotIn(word.encode()[:12].hex(), dump)

    def test_mistakes_get_a_sentence(self):
        self.run_('sample', 'arch', '--sessions', '10')
        where = ['--claude', 'arch/claude', '--data', 'data']
        for text in ('{"groups":["x"]}', '{"names":["x"]}', '{"groups":{"Work":{"project":[]}}}', '[]', '{"nmaes":{}}', '{"subagents":"folded"}', '{"groups":{"A":[1]}}', 'nope'):
            with open(self.dir + '/c.json', 'w') as f:
                f.write(text)
            r = self.run_('projects', *where, '--config', 'c.json')
            self.assertTrue(r.returncode and r.stderr.startswith('The settings file'), (text, r.stderr))
        with open(self.dir + '/c.json', 'w') as f:
            f.write('{"groups":{"Mine":"orchard-api"},"ignore":"tide*"}')
        out = self.run_('projects', *where, '--config', 'c.json').stdout
        self.assertRegex(out, 'orchard-api +Mine')
        self.assertNotIn('tidepool', out)
        for more in (['html', '-o', 'no/x.html'], ['html', '--adapter', 'none.py'], ['serve', '--port', '1']):
            r = self.run_(more[0], *where, *more[1:])
            self.assertTrue(r.returncode and 'Traceback' not in r.stderr, r.stderr)

    def test_nothing_found(self):
        r = self.run_('html', '--claude', 'nowhere', '--data', 'data')
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('There is no nowhere', r.stderr)


if __name__ == '__main__':
    unittest.main()
