import json, os, shutil, sqlite3, subprocess, sys, unittest

from helpers import NOW, SECRET, Case, call, item, iso, result, user

A = NOW - 7200


class Claude(Case):
    def links(self):
        return self.db.execute('select count(*) from link').fetchone()[0]

    def test_counts(self):
        self.write('c/p/s1.jsonl', [user(1, A), call(1, A + 5), result(1, A + 6), call(2, A + 9, 'Read', {'file_path': '/x'}), user(2, A + 20, isMeta=True),
                                    user(3, A + 21, text='<system-reminder>x'), user(4, A + 22, promptSource='system'), user(5, A + 23, isCompactSummary=True)])
        r = self.update()
        self.assertEqual((r['sessions'], r['read'], r['lines']), (1, 1, 0))
        self.assertEqual([self.total(k) for k in ('typed', 'git', 'read', 'm')], [1, 1, 1, 3])

    def test_one_message_split_over_lines_counts_once(self):
        a, b = call(1, A), call(2, A + 1)
        b['message']['id'] = a['message']['id']
        self.write('c/p/s1.jsonl', [a, b])
        self.update()
        self.assertEqual((self.total('m'), self.total('git')), (1, 2))

    def test_growing_file_and_half_a_line(self):
        half = json.dumps(call(3, A + 30))
        p = self.write('c/p/s1.jsonl', [user(1, A), call(1, A + 5), half[:40]])
        r = self.update()
        self.assertEqual((self.total('git'), r['lines']), (1, 0))
        self.write('c/p/s1.jsonl', [half[40:] + '\n', call(4, A + 40)], 'a')
        self.update()
        self.assertEqual(self.total('git'), 3)
        self.assertEqual(self.update()['read'], 0)
        self.write('c/p/s1.jsonl', [user(1, A), call(9, A + 5)])       # rewritten: counted again from the start
        self.update()
        self.assertEqual(self.total('git'), 1)
        self.assertTrue(os.path.exists(p))

    def test_resumed_copy_is_not_counted_twice(self):
        old = [user(1, A), call(1, A + 5)]
        self.write('c/p/s1.jsonl', old)
        self.write('c/p/s2.jsonl', old + [user(2, A + 50), call(2, A + 60)])
        self.update()
        self.assertEqual((self.total('git'), self.total('typed'), self.total('m')), (2, 2, 4))

    def test_broken_and_unfamiliar_records(self):
        bad = ['not json\n', '{"type":"user", broken\n', json.dumps(dict(type='assistant', message=None)) + '\n', json.dumps(dict(type='assistant', timestamp='yesterday', message={})) + '\n',
               json.dumps({'type': 'brand-new-thing', 'x': [1]}) + '\n', '[1,2]\n', '\n', json.dumps(dict(type='user', timestamp=iso(A), message=['?'])) + '\n']
        self.write('c/p/s1.jsonl', bad + [call(1, A)])
        with open(self.dir + '/c/p/s2.jsonl', 'wb') as f:
            f.write(os.urandom(5000))
        r = self.update()
        self.assertEqual(self.total('git'), 1)
        self.assertGreaterEqual(r['lines'], 5)

    def test_subagents(self):
        self.write('c/p/s1.jsonl', [user(1, A), call(1, A + 5, 'Agent', {'prompt': SECRET}), call(2, A + 6, 'SendMessage', {'to': 'abc123', 'message': SECRET}),
                                    user(9, A + 90, isMeta=True, origin={'kind': 'peer', 'from': 'abc123'})])
        self.write('c/p/s1/subagents/agent-abc123.jsonl', [user(11, A + 6), call(12, A + 7), user(13, A + 8)])
        self.write('c/p/s1/subagents/agent-old.jsonl', [user(21, A + 6), call(22, A + 7)])        # no description beside it
        with open(self.dir + '/c/p/s1/subagents/agent-abc123.meta.json', 'w') as f:
            json.dump({'agentType': 'Explore', 'description': SECRET}, f)
        self.update()
        self.assertEqual((self.total('typed'), self.total('start')), (1, 2))
        page, _ = self.build()
        by = {n['t']: n for n in page['nodes']}
        self.assertEqual(set(by), {'app', 'Explore', 'subagent'})
        self.assertEqual(by['Explore']['lead'], by['app']['i'])
        lines = {frozenset(e[:2]): e[2]['all'] for e in page['edges']}
        self.assertEqual(lines[frozenset((by['app']['i'], by['Explore']['i']))], 3)               # started, one message each way
        self.assertEqual(lines[frozenset((by['app']['i'], by['subagent']['i']))], 1)

    def test_other_config_folder(self):
        self.write('other/projects/p/s1.jsonl', [call(1, A)])
        self.assertEqual(self.update(claude=[self.dir + '/other'])['sessions'], 1)


class Codex(Case):
    ROOT = 'x/2030/05/20/rollout-2030-05-20T10-00-00-aaa.jsonl'

    def records(self):
        return [item(A, 'session_meta', id='aaa', session_id='aaa', cwd='/w/app', source='cli'),
                item(A + 1, type='message', role='user', content=[dict(type='input_text', text='<environment_context>x')]),
                item(A + 2, type='message', role='user', content=[dict(type='input_text', text=SECRET)]),
                item(A + 3, type='function_call', name='exec_command', arguments=json.dumps({'cmd': 'git push ' + SECRET}), call_id='k1'),
                item(A + 4, type='function_call_output', call_id='k1', output=SECRET),
                item(A + 5, type='custom_tool_call', name='apply_patch', input='*** Begin Patch', call_id='k2'),
                item(A + 6, type='local_shell_call', action={'command': ['ls']}, call_id='k3'),
                item(A + 7, type='web_search_call', action={'query': SECRET}),
                item(A + 8, type='message', role='assistant', content=[dict(type='output_text', text=SECRET)]),
                item(A + 9, 'event_msg', type='brand_new'), 'garbage\n']

    def check(self):
        self.assertEqual([self.total(k) for k in ('typed', 'git', 'edit', 'read', 'web', 'm')], [1, 1, 1, 1, 1, 2])

    def test_counts(self):
        self.write(self.ROOT, self.records())
        self.assertEqual(self.update()['lines'], 1)
        self.check()

    @unittest.skipUnless(shutil.which('zstd'), 'needs the zstd program to make the test file')
    def test_compressed_later_is_the_same_session(self):
        p = self.write(self.ROOT, self.records())
        self.update()
        subprocess.run(['zstd', '-q', '--rm', p], check=True)
        r = self.update()
        self.assertEqual((r['sessions'], r['read'], r['unread']), (1, 1, {}))
        self.check()

    def test_damaged_compressed_file_is_reported(self):
        self.write(self.ROOT + '.zst', ['this is not zstd'])
        self.write('c/p/s1.jsonl', [call(1, A)])
        r = self.update()
        self.assertEqual((sum(r['unread'].values()) + r['lines'] > 0, self.total('git')), (True, 1))

    def test_subagent_copy_of_history(self):
        self.write(self.ROOT, self.records() + [
            item(A + 20, type='function_call', name='send_message', arguments=json.dumps({'target': 'scout', 'message': SECRET}), call_id='k9'),
            item(A + 30, type='agent_message', id='am1', author='/root/scout', recipient='/root', content=[])])
        meta = item(A + 10, 'session_meta', id='bbb', session_id='aaa', parent_thread_id='aaa', cwd='/w/app', agent_role='explorer', agent_path='/root/scout',
                    source={'subagent': {'thread_spawn': {}}}, subagent_history_start_ordinal=4)
        copy = [meta, self.records()[0], *self.records()[2:4], item(A + 11, type='message', role='user', content=[dict(text=SECRET)]),
                item(A + 12, type='function_call', name='exec_command', arguments='{"cmd":"git log"}', call_id='k20')]
        for i, r in enumerate(copy):
            r['ordinal'] = i
        self.write('x/2030/05/20/rollout-2030-05-20T10-00-10-bbb.jsonl', copy)
        self.update()
        self.assertEqual((self.total('git'), self.total('typed'), self.total('start')), (2, 1, 1))
        page, _ = self.build()
        self.assertEqual({n['t'] for n in page['nodes']}, {'app', 'explorer'})
        self.assertEqual(page['edges'][0][2]['all'], 3)


    def test_mark_without_a_copy_means_nothing(self):
        """Without the parent's header there is no copied history, and Codex sets the mark to the length of the file."""
        recs = [item(A, 'session_meta', id='bbb', session_id='aaa', parent_thread_id='aaa', cwd='/w/app', source={'subagent': {'thread_spawn': {}}}, subagent_history_start_ordinal=3),
                item(A + 1, type='message', role='user', content=[dict(text=SECRET)]),
                item(A + 2, type='function_call', name='exec_command', arguments='{"cmd":"git log"}', call_id='k20')]
        for i, r in enumerate(recs):
            r['ordinal'] = i
        self.write(self.ROOT, recs)
        self.update()
        self.assertEqual((self.total('git'), self.total('start')), (1, 1))


class Agentsview(Case):
    def setUp(self):
        super().setUp()
        from agenttracemap.readers import agentsview
        self.addCleanup(agentsview.close)
        self.path = self.dir + '/s.db'
        self.src = sqlite3.connect(self.path)
        self.addCleanup(self.src.close)
        self.src.executescript('''
          create table sessions(id text,machine text,cwd text,relationship_type text,user_message_count int,local_modified_at text,message_count int,started_at text);
          create table messages(id integer primary key,session_id text,ordinal int,role text,content text,timestamp text,is_system int,source_subtype text,prompt_source text);
          create table tool_calls(id integer primary key,message_id int,session_id text,tool_name text,input_json text);''')

    def session(self, sid, times, first=None):
        for t in ('tool_calls', 'messages'):
            self.src.execute(f'delete from {t} where session_id=?', (sid,))
        self.src.execute('delete from sessions where id=?', (sid,))
        self.src.execute('insert into sessions values(?,?,?,?,?,?,?,?)', (sid, 'm', '/w/app', '', 1, str(len(times)), len(times), iso(times[0])))
        for i, t in enumerate(times):
            c = self.src.execute('insert into messages values(?,?,?,?,?,?,0,"",?)', (first + i if first else None, sid, i, 'assistant' if i else 'user', SECRET, iso(t), '' if i else 'typed'))
            if i:
                self.src.execute('insert into tool_calls(message_id,session_id,tool_name,input_json) values(?,?,?,?)', (c.lastrowid, sid, 'Bash', '{"command":"git push"}'))
        self.src.commit()

    def go(self):
        return self.update(agentsview=[self.path])

    times = [NOW - 86400 * 2 + i * 600 for i in range(200)]

    def test_reinserted_and_late_rows(self):
        self.session('a', self.times[50:150])
        self.go()
        self.assertEqual(self.total('git'), 99)
        self.session('a', self.times[50:], first=90000)
        self.go()
        self.assertEqual((self.total('git'), self.total('typed'), self.total('m')), (149, 1, 150))
        self.session('a', self.times)
        self.go()
        self.assertEqual((self.total('git'), self.total('m')), (199, 200))
        self.assertEqual(self.go()['read'], 0)

    def test_dropped_session_goes_away(self):
        self.session('a', self.times)
        self.go()
        self.src.execute('delete from sessions')
        self.src.commit()
        self.go()
        self.assertEqual(self.total('git'), 0)


if __name__ == '__main__':
    unittest.main()
