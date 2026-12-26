import json, os, sys, tempfile, unittest
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'skills/trace-map/scripts'))
from tracemap import build, store          # noqa: E402
from tracemap.setup import Setup           # noqa: E402

NOW = datetime(2030, 5, 20, 20, 0, tzinfo=timezone.utc).timestamp()
SECRET = 'hunter2-secret'


def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).isoformat(timespec='milliseconds').replace('+00:00', 'Z')


class Case(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = d.name
        self.db = store.open_store(':memory:')
        self.addCleanup(self.db.close)
        self.setup_ = Setup()

    def write(self, path, records, mode='w'):
        path = os.path.join(self.dir, path)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, mode) as f:
            for r in records:
                f.write(r if isinstance(r, str) else json.dumps(r) + '\n')
        os.utime(path, (NOW, os.path.getmtime(path)))
        return path

    def update(self, now=NOW, **folders):
        r = store.update(self.db, self.setup_, folders or {'claude': [self.dir + '/c'], 'codex': [self.dir + '/x']}, now)
        self.assertNotIn('KeyError', r['unread'])
        return r

    def total(self, kind):
        return self.db.execute('select sum(n) from cnt where kind=?', (kind,)).fetchone()[0] or 0

    def build(self, now=NOW):
        return build.build(self.db, self.setup_, now)


# --- made-up Claude Code records ---
def user(i, t, cwd='/w/app', text=SECRET, **d):
    return dict(type='user', uuid=f'u{i}', timestamp=iso(t), cwd=cwd, sessionId='s', message=dict(role='user', content=text), **d)


def call(i, t, name='Bash', inp=None, cwd='/w/app', **d):
    return dict(type='assistant', uuid=f'a{i}', timestamp=iso(t), cwd=cwd, sessionId='s',
                message=dict(role='assistant', id=f'm{i}', content=[dict(type='tool_use', id=f'c{i}', name=name, input=inp or {'command': f'git push {SECRET}'})]), **d)


def result(i, t):
    return dict(type='user', uuid=f'r{i}', timestamp=iso(t), message=dict(role='user', content=[dict(type='tool_result', tool_use_id=f'c{i}', content=SECRET)]))


# --- made-up Codex records ---
def item(t, what='response_item', **p):
    return dict(timestamp=iso(t), type=what, payload=p)
