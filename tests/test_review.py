"""More odd input, and what a shared page gives away besides names."""
import contextlib, io, json, os, random, re, sqlite3, subprocess, sys, tempfile, time, unittest
from datetime import datetime, timezone
from unittest import mock

from helpers import NOW, ROOT, SECRET, Case, call, item, iso, user
from tracemap import build, cli, serve, store
from tracemap.setup import Setup
from tracemap.share import Share, visible

SCRIPTS = os.path.join(ROOT, 'skills/trace-map/scripts')
ODD = [7, 0, -1, 2.5, 1e400, True, False, None, '', 'x' * 5000, '\ud800', 'a\0b', [], [1], ['a'], {}, {'a': 1}, [[{}]]]


def isolated(code, *args, timeout=15):
    """Run code that might never end."""
    return subprocess.run([sys.executable, '-c', 'import sys; sys.path[:0] = sys.argv[1:3]\n' + code, SCRIPTS, os.path.join(ROOT, 'tests'), *args], capture_output=True, text=True, timeout=timeout)


def places(d, at=()):
    """The way to each value in a record."""
    for k, v in d.items() if isinstance(d, dict) else enumerate(d) if isinstance(d, list) else ():
        yield (*at, k)
        yield from places(v, (*at, k))


def with_value(d, where, v):
    d = json.loads(json.dumps(d))
    at = d
    for k in where[:-1]:
        at = at[k]
    at[where[-1]] = v
    return d


class Odd(Case):
    def test_folders_that_start_with_two_slashes(self):
        r = isolated("from tracemap.setup import Setup\nfor p in ('//server/share/proj', '//', '/', '//tmp/x', '.', 'a'): print(Setup().place(p))")
        self.assertEqual(r.stdout.split('\n')[:2], ["('/server/share/proj', '')", "('/', '')"], r.stderr)

    def test_codex_ids_that_are_not_text(self):
        for i, v in enumerate(ODD):
            self.write(f'x/rollout-{i}.jsonl', [item(NOW - 900, 'session_meta', id=v, cwd=f'/w/p{i}'), item(NOW - 800, type='function_call', name='shell', arguments='{"command":"git push"}', call_id=f'k{i}')])
        r = self.update()
        self.assertEqual((r['read'], r['unread'], self.total('git')), (len(ODD), {}, len(ODD)))

    def test_every_field_with_odd_values(self):
        """Whatever a field holds, the run goes on and the good session next to it is counted."""
        claude = [user(1, NOW - 900, origin={'kind': 'peer', 'from': 'a'}), call(2, NOW - 800, 'SendMessage', {'to': 'b'}), call(3, NOW - 700)]
        codex = [item(NOW - 900, 'session_meta', id='i', session_id='r', cwd='/w/x', agent_path='/root/a', agent_role='r', parent_thread_id='q', source={'subagent': {'other': 'o'}}, subagent_history_start_ordinal=1),
                 item(NOW - 850, 'session_meta', id='i2', cwd='/w/y'),
                 dict(item(NOW - 800, type='function_call', name='send_message', arguments='{"target":"t"}', call_id='k'), ordinal=3),
                 item(NOW - 700, type='agent_message', id='g', author='/root/b'), item(NOW - 600, type='message', role='user', id='h', content=[{'type': 'input_text', 'text': 'x'}]),
                 item(NOW - 500, type='local_shell_call', action={'command': ['git', 'push']}, id='l')]
        n = 0
        for folder, name, records in (('c/p', 's', claude), ('x', 'rollout-', codex)):
            for i, d in enumerate(records):
                for where in places(d):
                    for v in ODD:
                        n += 1
                        self.write(f'{folder}/{name}{n}.jsonl', [*records[:i], with_value(d, where, v), *records[i + 1:]])
        self.write('c/p/good.jsonl', [call('good', NOW - 100, 'WebFetch', {'url': 'u'})])
        r = self.update()
        self.assertEqual((r['read'], r['unread'], self.total('web')), (n + 1, {}, 1))
        self.build(share=Share())

    def test_very_long_lines(self):
        from tracemap.readers import files
        self.write('c/p/s.jsonl', [call(1, NOW - 900), '{"type":"user",' + 'x' * 5000 + '\n', call(2, NOW - 800)])
        with mock.patch.object(files, 'LONGEST', 1000):
            r = self.update()
            self.assertEqual((self.total('git'), r['lines']), (2, 1))
            path = self.write('c/p/s.jsonl', ['{"type":"user",' + 'x' * 5000], 'a')      # still being written
            self.assertEqual(self.update()['lines'], 0)
            self.write('c/p/s.jsonl', ['\n', call(3, NOW - 700)], 'a')
            self.assertEqual((self.update()['lines'], self.total('git')), (1, 3), path)

    def test_a_copied_message_is_one_message(self):
        records = [call(1, NOW - 900, 'SendMessage', {'to': 'other'}), user(2, NOW - 800, origin={'kind': 'peer', 'from': 'other'})]
        for i in range(4):
            self.write(f'c/p/s{i}.jsonl', records)
        self.update()
        self.assertEqual(self.db.execute('select count(*) from link').fetchone()[0], 2)

    def test_a_worker_process_that_dies(self):
        self.write('c/p/s.jsonl', [call(1, NOW - 900)])
        code = '''if __name__ == '__main__':
    from tracemap import store
    from tracemap.setup import Setup
    store._begin, store.MANY = sys.exit, 0
    real, db = store.os.path.basename, store.open_store(':memory:')
    print(store.update(db, Setup(), {'claude': [sys.argv[3]]}, %r)['read'])''' % NOW
        self.assertEqual(isolated(code, self.dir + '/c').stdout.strip(), '1')


class Folders(Case):
    def shown(self, cwd):
        project = Setup().place(cwd)
        s = Setup()
        s.prepare({project[0]: 1, '/w/a': 1, '/w/b': 1, os.path.dirname(project[0]) + '/sibling': 1})
        return ' '.join([s.label((*project, ''))[0], s.label((project[0], '', ''))[0], *(g['name'] for g in s.groups())])

    def test_paths_from_windows(self):
        for cwd, name in ((r'C:\Users\Pat\work\secretclient', 'secretclient'), (r'\\wsl$\Ubuntu\home\pat\site', 'site'), (r'\\wsl.localhost\Debian\home\pat\site', 'site'),
                          ('d:/work/site', 'site'), (r'\\server\share\site', 'site')):
            text = self.shown(cwd)
            self.assertIn(name, text)
            for bad in ('\\', 'pat', ':'):
                self.assertNotIn(bad, text.lower(), cwd)
        self.assertNotIn('pat', self.shown(r'C:\Users\Pat').lower())

    def test_chat_folders_in_lower_case(self):
        self.assertNotIn('question', self.shown('/w/codex/2026-01-02-some-question'))

    def test_worktrees_with_relative_paths(self):
        for name, text in (('main/.git/worktrees/x/HEAD', ''), ('tree/.git', 'gitdir: ../main/.git/worktrees/x\n'), ('tree/src/a', '')):
            self.write(name, [text])
        main = os.path.normpath(self.dir + '/main')
        self.assertEqual(Setup().place(self.dir + '/tree/src'), (main, 'tree'))
        self.assertIsNone(Setup({'ignore': [main]}).place(self.dir + '/tree'))


class Shared(Case):
    def fill(self, *folders, ago=900):
        for i, p in enumerate(folders):
            self.write(f'c/{i}/s.jsonl', [user(f'{i}u', NOW - ago - 500 * i, cwd=p), *(call(f'{i}c{j}', NOW - ago - 60 * i, cwd=p) for j in range(i + 1))])
        self.update()

    def test_notes_an_adapter_adds_to(self):
        self.fill('/w/a')
        before = list(Setup.notes)
        self.addCleanup(lambda: Setup.notes.__setitem__(slice(None), before))
        class Appends(Setup):
            def __init__(self):
                super().__init__()
                self.notes.append('Includes the Acme server.')
        class Adds(Setup):
            def __init__(self):
                super().__init__()
                self.notes += ['Includes the Acme server.']
        for kind in (Appends, Adds):
            self.setup_ = kind()
            page, lapses = self.build(share=Share())
            self.assertNotIn(b'Acme', serve.files(page, lapses)['map.json'])
            self.assertIn('Acme', serve.one_file(*self.build()))                 # in the normal page it belongs
        page['notes'] = ['Includes the Acme server.']
        self.assertEqual(visible(page), ['Includes the Acme server.'])

    def test_times_are_no_finer_than_the_time_lapse(self):
        for ago, size in ((1000, 900), (3 * 86400 + 1000, 3600), (40 * 86400 + 1234, 86400)):
            self.write(f'c/p/{ago}.jsonl', [call(ago, NOW - ago, cwd=f'/w/p{ago}')])
        self.update()
        page, _ = self.build(NOW + 7.5, Share())
        last = sorted((n['last'] for n in page['nodes']), reverse=True)
        self.assertEqual(last, [int((NOW - ago) // size * size) for ago, size in ((1000, 900), (3 * 86400 + 1000, 3600), (40 * 86400 + 1234, 86400))])
        self.assertEqual((page['collected'] % 60, page['start'] % 86400, page['utc']), (0, 0, 1))
        self.assertEqual([m['newest'] % 900 for m in page['machines'].values()], [0])
        self.assertNotIn(str(int(NOW - 1000)), serve.one_file(*self.build(NOW, Share())))

    def test_days_are_the_same_in_every_time_zone(self):
        self.fill('/w/a', ago=40 * 86400)
        out = []
        for zone in ('America/New_York', 'Asia/Kolkata'):
            with mock.patch.dict(os.environ, TZ=zone):
                time.tzset()
                try:
                    page, lapses = self.build(share=Share(rng=random.Random(1)))
                    out.append((json.dumps(lapses), page['start'], [t % 86400 for t in lapses['all']['t']]))
                    self.assertNotEqual(self.build()[1]['all']['t'][0] % 86400, 0)          # the normal page keeps local days
                finally:
                    os.environ.pop('TZ')
            time.tzset()
        self.assertEqual(out[0], out[1])
        self.assertEqual(set(out[0][2]), {0})

    def test_it_says_that_projects_can_be_recognised(self):
        self.write('c/p/s.jsonl', [call(1, time.time() - 900)])
        said = self.run_('html', '--share', '--claude', 'c', '--data', 'd').stdout
        with open(os.path.join(ROOT, 'README.md')) as f, open(os.path.join(ROOT, 'skills/trace-map/SKILL.md')) as g:
            for text in (said, f.read(), g.read()):
                self.assertRegex(text, r'recogni[sz]')

    def groups(self, *folders, **config):
        self.db = store.open_store(':memory:')
        self.setup_ = Setup(config)
        self.fill(*folders)
        page, _ = self.build(share=Share(rng=random.Random(2)))
        return page['groups'], [(n['g'], n['x'], n['y']) for n in sorted(page['nodes'], key=lambda n: sorted(n['c']['all'].items()))]

    def test_groups_with_the_same_name(self):
        same = self.groups('/w/x/src/a', '/w/x/src/b', '/v/x/src/c', '/v/x/src/d')
        self.assertEqual(same, self.groups('/w/x/src/a', '/w/x/src/b', '/v/y/lib/c', '/v/y/lib/d'))
        self.assertEqual(len(same[0]), 2)

    def test_a_hidden_group_called_other_projects(self):
        named = lambda n: self.groups('/w/x/a', '/w/x/b', '/v/x/c', **{'groups': {n: ['a'], 'Mine': ['b']}})
        self.assertEqual(named('Other projects'), named('Clients'))

    def test_groups_keep_their_number(self):
        self.fill('/w/one/a', '/w/one/b', '/w/two/c', '/w/two/d')
        share = Share()
        look = lambda: {n['i']: n['g'] for n in self.build(share=share)[0]['nodes']}
        before = look()
        self.write('c/new/s.jsonl', [call(f'n{i}', NOW - 60, cwd='/w/one/a') for i in range(500)])      # now the biggest group is another one
        self.write('c/more/s.jsonl', [call(f'm{i}', NOW - 60, cwd='/w/three/' + 'ef'[i % 2]) for i in range(900)])
        self.write('c/more2/s.jsonl', [call(f'l{i}', NOW - 60, cwd='/w/three/f') for i in range(900)])
        self.update()
        after = look()
        self.assertEqual({i: after[i] for i in before}, before)
        self.assertGreater(len(after), len(before))


class Stores(Case):
    def test_an_older_store_forgets_task_names(self):
        path = self.dir + '/old.db'
        db = sqlite3.connect(path)
        db.executescript(store.SCHEMA)
        db.execute("insert into ses(id,reader,stamp,state) values('codex:a','codex','1:1',?)", (json.dumps({'meta': {'path': '/root/' + SECRET}}),))
        db.execute("insert into ses(id,reader,stamp,state) values('claude:b','claude','1:1',?)", ('5:' + SECRET.encode().hex(),))
        db.execute('insert into cnt values(1,5,?,7)', ('m',))
        db.execute('insert into alias values(?,1)', (SECRET * 9,))
        db.commit()
        db.close()
        store.open_store(path).close()
        with open(path, 'rb') as f:
            raw = f.read()
        self.assertNotIn(SECRET.encode(), raw)
        self.assertNotIn(SECRET.encode().hex().encode(), raw)
        db = store.open_store(path)
        self.assertEqual(db.execute('select count(*),sum(n) from ses left join cnt using(sid)').fetchone(), (2, 7))
        db.close()

    def test_several_runs_at_once(self):
        self.write('c/p/s.jsonl', [call(1, time.time() - 900)])
        a = [sys.executable, os.path.join(SCRIPTS, 'trace_map.py'), 'html', '--claude', 'c', '--data', 'd']
        running = [subprocess.Popen(a, cwd=self.dir, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True) for _ in range(6)]
        for p in running:
            err = p.communicate(timeout=60)[1]
            self.assertEqual(p.returncode, 0, err[-300:])

    @unittest.skipIf(os.geteuid() == 0, 'root may write anywhere')
    def test_mistakes_are_said_in_a_sentence(self):
        self.write('c/p/s.jsonl', [call(1, time.time() - 900)])
        self.write('bad.json', [{'kinds': {'wrappers': ['(']}}])
        os.mkdir(self.dir + '/shut', 0o500)
        full = ['projects', '--claude', 'c', '--data']
        for a in ([*full, 'd', '--config', 'bad.json'], [*full, 'shut'], [*full, 'shut/d']):
            r = self.run_(*a)
            self.assertNotIn('Traceback', r.stderr)
            self.assertTrue(r.returncode == 1 and r.stderr.strip(), a)

    def test_a_failed_refresh_does_not_stop_the_next(self):
        self.write('c/p/s.jsonl', [call(1, time.time() - 900)])
        fail = []

        class Mine(Setup):
            def problems(self):                  # called after new places are stored
                if fail:
                    raise RuntimeError(fail.pop())
                return []
        args = mock.Mock(data=self.dir + '/d', claude=[self.dir + '/c'], codex=None, agentsview=None, fresh=False)
        pages, setup = {}, Mine()
        with contextlib.redirect_stderr(io.StringIO()), mock.patch.object(store.sqlite3, 'connect', lambda p, timeout, real=sqlite3.connect: real(p, timeout=1)):
            cli.refresh(args, setup, pages, None)
            self.assertTrue(json.loads(pages['status.json'])['ok'])
            self.write('c/q/s.jsonl', [call(2, time.time() - 900, cwd='/w/new')])
            fail.append('once')
            cli.refresh(args, setup, pages, None)
            self.assertFalse(json.loads(pages['status.json'])['ok'])
            cli.refresh(args, setup, pages, None)
            self.assertTrue(json.loads(pages['status.json'])['ok'])
        self.assertEqual(len(json.loads(pages['map.json'])['nodes']), 2)


class Many(Case):
    def test_many_projects(self):
        n = 1500
        keys = [str(i) for i in range(n)]
        rng, pos = random.Random(1), {}
        scale = build.scale_for({k: 1 + int(k) % 50 for k in keys})
        R = {k: build.radius(1 + int(k) % 50, scale) for k in keys}
        start = time.process_time()
        build.arrange(keys, dict.fromkeys(keys), R, lambda k: (0, 0), pos, rng)
        self.assertLess(time.process_time() - start, 8)
        close = sum((pos[a][0] - pos[b][0]) ** 2 + (pos[a][1] - pos[b][1]) ** 2 < (R[a] + R[b]) ** 2 for i, a in enumerate(keys) for b in keys[:i])
        self.assertEqual(close, 0)


if __name__ == '__main__':
    unittest.main()
