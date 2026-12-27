"""Logs are written by other programs. Whatever is in the folder, a run ends, counts the rest, and says what it left out."""
import itertools, json, os, random, sqlite3, subprocess, sys, time, unittest

from helpers import NOW, ROOT, SECRET, Case, call, item, iso, user
from agenttracemap.kinds import configure, kind


class Records(Case):
    def run_with(self, make, says):
        """A good session, plus whatever make() adds: the good one must be there, and the rest reported."""
        self.write('c/p/good.jsonl', [user(1, time.time() - 900, cwd='/w/good'), call(2, time.time() - 800, cwd='/w/good')])
        make()
        r = self.run_('html', '--claude', 'c', '--data', 'data', '-o', 'o.html', timeout=20)
        self.assertEqual(r.returncode, 0, r.stderr[-300:])
        self.assertIn('good', [n['t'] for n in self.page('o.html')['map.json']['nodes']])
        self.assertIn(says, r.stderr)
        self.assertIn('0 were new', self.run_('projects', '--claude', 'c', '--data', 'data', timeout=20).stderr)
        return self.page('o.html')['map.json']

    def test_odd_folders(self):
        t = time.time() - 700
        for i, cwd in enumerate((['/w/list'], 7, {'a': 1}, '/w/nul\0x', '/w/' + 'long' * 2000)):
            with self.subTest(i):
                self.run_with(lambda: self.write('c/p/odd.jsonl', [call(5, t, cwd=cwd), call(6, t, cwd='/w/fine')]), '1 records could not be read')

    def test_half_a_character(self):
        page = self.run_with(lambda: self.write('c/p/odd.jsonl', ['{"type":"user","uuid":"u\\ud800","timestamp":"%s","cwd":"/w/bad\\ud800name","message":{"role":"user","content":"x"}}\n' % iso(time.time() - 700)]), '')
        self.assertIn('bad?name', [n['t'] for n in page['nodes']])

    def test_impossible_times(self):
        for ts in ('0001-01-01T00:00:00Z', '9999-12-31T23:59:59Z', iso(time.time() + 86400), '2026-13-45T99:99:99Z'):
            with self.subTest(ts):
                page = self.run_with(lambda: self.write('c/p/odd.jsonl', [dict(call(5, 0, cwd='/w/odd'), timestamp=ts), call(6, time.time() - 90000, cwd='/w/odd')]), 'records could not be read')
                self.assertGreater(page['start'], time.time() - 100000)
                self.assertEqual([n['s'] for n in page['nodes'] if n['t'] == 'odd'], ['quiet'])

    def test_links_to_nothing(self):
        self.run_with(lambda: os.symlink('/nowhere/at/all', self.dir + '/c/p/gone.jsonl'), '1 sessions are not files')

    def test_deleted_between_listing_and_reading(self):
        from agenttracemap.readers import claude
        self.write('c/p/good.jsonl', [call(1, NOW - 900)])
        gone = self.write('c/p/gone.jsonl', [call(2, NOW - 900)])
        real = claude.find
        self.addCleanup(setattr, claude, 'find', real)
        claude.find = lambda folders: (real(folders), os.path.exists(gone) and os.remove(gone))[0]
        r = self.update()
        self.assertEqual((r['unread'], r['read'], self.total('git')), ({'FileNotFoundError': 1}, 1, 1))

    def test_a_record_the_store_refuses(self):
        from agenttracemap import store
        self.write('c/p/a.jsonl', [call(1, NOW - 900)])
        self.write('c/p/b.jsonl', [call(2, NOW - 800)])
        real, seen = store.digest, []
        self.addCleanup(setattr, store, 'digest', real)

        def once(db, name):
            seen.append(name)
            if len(seen) == 1:
                raise sqlite3.InterfaceError('made up')
            return real(db, name)
        store.digest = once
        r = self.update()
        self.assertEqual((r['unread'], self.total('git')), ({'InterfaceError': 1}, 1))
        self.assertEqual(self.update()['read'], 1)                                          # nothing of the first was kept, so it is read next time
        self.assertEqual(self.total('git'), 2)


class Files(Case):
    def ends(self, sessions):
        r = self.run_('projects', '--claude', 'c', '--data', 'data', timeout=20)
        self.assertEqual(r.returncode, 0, r.stderr[-300:])
        self.assertIn(f'{sessions} sessions found', r.stderr)
        return r.stderr

    def test_links_in_circles_and_twice(self):
        for i in range(3):
            self.write(f'c/p/{i}.jsonl', [user(i, NOW - 900), call(i, NOW - 800)])
        os.symlink('.', self.dir + '/c/p/loop')
        os.symlink('..', self.dir + '/c/p/up')
        os.symlink('p', self.dir + '/c/a-link')
        os.symlink('0.jsonl', self.dir + '/c/p/00.jsonl')
        os.link(self.dir + '/c/p/1.jsonl', self.dir + '/c/p/11.jsonl')
        self.ends(3)

    def test_a_linked_folder_elsewhere_is_read(self):
        self.write('c/p/0.jsonl', [call(1, NOW - 800)])
        self.write('other/1.jsonl', [call(2, NOW - 800)])
        os.symlink('../other', self.dir + '/c/linked')
        self.ends(2)

    def test_named_pipes(self):
        self.write('c/p/0.jsonl', [call(1, NOW - 800)])
        self.write('c/p/0/subagents/agent-x.jsonl', [call(2, NOW - 800)])
        os.mkfifo(self.dir + '/c/p/pipe.jsonl')
        os.mkfifo(self.dir + '/c/p/0/subagents/agent-x.meta.json')
        self.assertIn('1 sessions are not files', self.ends(3))

    def test_agentsview_path_with_signs(self):
        for name in ('a#b.db', 'a?b.db', 'a%23b.db'):
            db = sqlite3.connect(self.dir + '/' + name)
            db.execute('create table sessions(id,machine,cwd,relationship_type,user_message_count,local_modified_at,message_count,started_at)')
            db.close()
            before = sorted(os.listdir(self.dir))
            self.assertIn('No sessions were found', self.run_('projects', '--agentsview', name, '--data', 'data' + name[1:3].replace('#', 'h').replace('?', 'q').replace('%', 'p')).stderr)
            self.assertEqual([f for f in os.listdir(self.dir) if f not in before and not f.startswith('data')], [])

    def test_private_files(self):
        self.write('c/p/0.jsonl', [call(1, NOW - 800)])
        os.mkdir(self.dir + '/data', 0o755)
        with open(self.dir + '/data/store.db', 'w'):
            pass
        os.chmod(self.dir + '/data/store.db', 0o644)
        with open(self.dir + '/data/config.json', 'w') as f:
            f.write('{}')
        os.chmod(self.dir + '/data/config.json', 0o644)
        self.ends(1)
        for name in ('store.db', 'config.json'):
            self.assertEqual(os.stat(self.dir + '/data/' + name).st_mode & 0o77, 0, name)

    def test_writing_does_not_follow_a_link(self):
        from agenttracemap import serve
        victim = self.write('victim', ['keep me'])
        for name in ('map.json.tmp', 'map.json'):
            os.symlink(victim, self.dir + '/' + name)
        serve.publish(self.dir, {'a': 1}, {})
        self.assertEqual(self.read('victim'), 'keep me')
        self.assertEqual(os.stat(self.dir + '/map.json').st_mode & 0o77, 0)

    def test_control_codes_are_not_printed(self):
        self.write('c/p/0.jsonl', [call(1, NOW - 800, cwd='/w/red\x1b[31m\x07')])
        r = self.run_('projects', '--claude', 'c', '--data', 'data')
        self.assertIn('red?[31m?', r.stdout)
        r = self.run_('html', '--share', '--show', 'red\x1b[31m\x07', '--claude', 'c', '--data', 'data')
        self.assertIn('red?[31m?', r.stdout)
        self.assertNotIn('\x1b', r.stdout + r.stderr)

    def test_the_store_keeps_no_addresses(self):
        self.write('c/p/0.jsonl', [call(1, NOW - 800, 'SendMessage', {'to': SECRET}), user(2, NOW - 700, origin={'kind': 'peer', 'from': SECRET})])
        self.write('x/rollout-1.jsonl', [item(NOW - 900, 'session_meta', id='aaa', session_id='aaa', cwd='/w/app', agent_path='/root/' + SECRET),
                                         item(NOW - 800, type='function_call', name='send_message', arguments=json.dumps({'target': SECRET}), call_id='k')])
        self.update()
        self.assertEqual(self.db.execute('select count(*) from link').fetchone()[0], 3)
        self.assertNotIn(SECRET, '\n'.join(self.db.iterdump()))

    def test_an_older_store_is_cleaned(self):
        from agenttracemap import store
        path = self.dir + '/old.db'
        db = sqlite3.connect(path)
        db.executescript(store.SCHEMA)
        db.execute("insert into alias values(?,1)", (SECRET,))
        db.executemany("insert into link values(1,5,?)", [(SECRET,), ('from:' + SECRET,)])
        db.commit()
        db.close()
        for _ in range(2):              # and only once
            db = store.open_store(path)
            a = db.execute('select a from alias').fetchone()[0]
            self.assertEqual([o for o, in db.execute('select other from link order by rowid')], [a, 'from:' + a])
            self.assertEqual(a, store.digest(db, SECRET))
            db.close()


class Slow(unittest.TestCase):
    """No command may take long to sort, however it is written."""

    def test_many_flags(self):
        code = "import sys; sys.path.insert(0, sys.argv[1]); from agenttracemap.kinds import kind; print(kind('Bash', {'command': 'uv run' + ' --flag' * 60 + ' '}))"
        r = subprocess.run([sys.executable, '-c', code, os.path.join(ROOT, 'skills/agent-trace-map/scripts')], capture_output=True, text=True, timeout=10)
        self.assertEqual(r.stdout.strip(), 'scripts')

    def test_every_pattern_on_repeated_pieces(self):
        self.addCleanup(configure)
        configure(commands=['pigeon'], wrappers=[r'careful\s+\d+'])
        bits = [' ', '\n', ';', ';A=', '/', '--a ', 'uv run ', 'uv run --a time ', 'uv run --a uv run ', 'A= ', 'A=b', 'timeout ', 'timeout 5 ', 'env ', 'cat >', 'cat > a ',
                '<<a', '<<a\'', 'python ', 'docker exec ', 'npm ', 'a/', 'cmd:', 'cmd" : "', '"', '\\n', '$(', 'careful 5 ', 'do ', 'perl -', '_']
        worst = (0, '')
        for a, b in itertools.product(bits, ['', *random.Random(1).sample(bits, 12)]):
            t = ((a + b) * 6000)[:5990] + '!'
            start = time.perf_counter()
            kind('Bash', {'command': t})
            worst = max(worst, (time.perf_counter() - start, a + b))
        self.assertLess(worst[0], 1, worst)


if __name__ == '__main__':
    unittest.main()
