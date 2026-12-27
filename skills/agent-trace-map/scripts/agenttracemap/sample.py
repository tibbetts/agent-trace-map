"""A made-up archive in the real formats, for trying agent-trace-map and for its tests. Every name and count here is invented."""
import json, os, random, time

PROJECTS = [('work', 'orchard-api', 9), ('work', 'checkout-web', 7), ('work', 'price-rules', 4), ('work', 'warehouse-sync', 3),
            ('research', 'tidepool', 6), ('research', 'glacier-model', 4), ('research', 'sensor-notes', 2),
            ('games', 'paper-kites', 5), ('games', 'dungeon-letters', 3), ('home', 'recipe-box', 2), ('home', 'garden-log', 1)]
WORKTREES = {'orchard-api': ['retries', 'billing-v2', 'docs'], 'checkout-web': ['dark-mode', 'coupons'], 'tidepool': ['fast-solver'], 'paper-kites': ['wind']}
TYPES = ['Explore', 'general-purpose', 'reviewer', 'Plan']
TOOLS = [('Read', {'file_path': 'a.py'}, 24), ('Grep', {'pattern': 'x'}, 8), ('Edit', {'file_path': 'a.py'}, 14), ('Bash', {'command': 'git status'}, 12),
         ('Bash', {'command': 'pytest -q'}, 9), ('Bash', {'command': 'python3 run.py'}, 6), ('Bash', {'command': 'ls'}, 8), ('WebSearch', {'query': 'x'}, 3),
         ('Bash', {'command': 'sqlite3 app.db .schema'}, 3), ('mcp__mail__search', {}, 2), ('TodoWrite', {}, 3)]


def iso(t):
    return time.strftime('%Y-%m-%dT%H:%M:%S', time.gmtime(t)) + f'.{int(t % 1 * 1000):03d}Z'


def write_sample(folder, sessions=150, now=None, days=60, seed=7):
    rnd, now = random.Random(seed), now or time.time()
    uid = lambda: '%08x-%04x-4%03x-8%03x-%012x' % (rnd.getrandbits(32), rnd.getrandbits(16), rnd.getrandbits(12), rnd.getrandbits(12), rnd.getrandbits(48))
    first = {p[1]: rnd.random() * .6 for p in PROJECTS}

    def tool():
        return rnd.choices(TOOLS, [t[2] for t in TOOLS])[0][:2]

    def claude(path, cwd, t, turns, agent=None):
        """One transcript; returns its end time."""
        os.makedirs(os.path.dirname(path), exist_ok=True)
        sid = os.path.basename(path)[:-6] if not agent else agent[0]
        base = dict(cwd=cwd, sessionId=sid, version='2.1.0', isSidechain=bool(agent), **({'agentId': agent[1]} if agent else {}))
        with open(path, 'w') as f:
            put = lambda **d: f.write(json.dumps({**base, 'uuid': uid(), 'timestamp': iso(t), **d}) + '\n')
            for turn in range(turns):
                put(type='user', message=dict(role='user', content='A made-up prompt.'), **({} if agent else dict(promptSource='typed', origin={'kind': 'human'})))
                for _ in range(rnd.randint(2, 12)):
                    t += rnd.uniform(3, 90)
                    if t > now:
                        return t
                    if not agent and rnd.random() < .07:
                        kind_, aid = rnd.choice(TYPES), '%016x' % rnd.getrandbits(64)
                        put(type='assistant', message=dict(role='assistant', id='msg_' + uid(), content=[dict(type='tool_use', id='toolu_' + uid(), name='Agent', input=dict(subagent_type=kind_, prompt='x'))]))
                        p = os.path.join(path[:-6], 'subagents', f'agent-{aid}.jsonl')
                        end = claude(p, cwd, t + 1, 1, (sid, aid))
                        with open(p[:-6] + '.meta.json', 'w') as m:
                            json.dump(dict(agentType=kind_), m)
                        t = min(end, now)
                        put(type='user', isMeta=True, origin={'kind': 'peer', 'from': aid}, message=dict(role='user', content='Done.'))
                        continue
                    name, inp = tool()
                    call = 'toolu_' + uid()
                    put(type='assistant', message=dict(role='assistant', id='msg_' + uid(), content=[dict(type='text', text='Made up.'), dict(type='tool_use', id=call, name=name, input=inp)]))
                    put(type='user', message=dict(role='user', content=[dict(type='tool_result', tool_use_id=call, content='made-up output')]))
                t += rnd.uniform(60, 1500)
                if t > now:
                    break
        return t

    def codex(cwd, t, turns):
        sid = uid()
        path = os.path.join(folder, 'codex', time.strftime('%Y/%m/%d', time.gmtime(t)), f"rollout-{time.strftime('%Y-%m-%dT%H-%M-%S', time.gmtime(t))}-{sid}.jsonl")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w') as f:
            put = lambda what, **p: f.write(json.dumps(dict(timestamp=iso(t), type=what, payload=p)) + '\n')
            put('session_meta', id=sid, session_id=sid, cwd=cwd, source='cli', cli_version='0.100.0')
            for _ in range(turns):
                put('response_item', type='message', role='user', content=[dict(type='input_text', text='A made-up prompt.')])
                for _ in range(rnd.randint(2, 12)):
                    t += rnd.uniform(3, 60)
                    if t > now:
                        return
                    name, inp = tool()
                    put('response_item', type='function_call', name='exec_command', arguments=json.dumps({'cmd': inp.get('command', 'cat a.py')}), call_id='call_' + uid())
                put('response_item', type='message', role='assistant', content=[dict(type='output_text', text='Made up.')])
                t += rnd.uniform(60, 900)

    for i in range(sessions):
        area, name, _ = PROJECTS[i] if i < min(len(PROJECTS), sessions // 2) else rnd.choices(PROJECTS, [p[2] for p in PROJECTS])[0]
        cwd = f'/sample/{area}/{name}'
        if name in WORKTREES and rnd.random() < .45:
            cwd += '/.worktrees/' + rnd.choice(WORKTREES[name])
        begin = now - days * 86400 * (1 - first[name])
        # a few sessions are recent, so that the live view has something to show
        t = now - rnd.uniform(600, 5000) if i % 25 == 3 else begin + (now - begin) * rnd.random() ** .7
        t = min(t, now - 400)
        if rnd.random() < .2:
            codex(cwd, t, rnd.randint(1, 6))
        else:
            claude(os.path.join(folder, 'claude', cwd.replace('/', '-').replace('.', '-'), uid() + '.jsonl'), cwd, t, rnd.randint(1, 8))
