"""How agent-trace-map finds agents, names them and groups them. Subclass Setup to change any of it (references/adapters.md)."""
import fnmatch, json, os, re

from . import kinds

HOME = os.path.expanduser('~')
COLORS = ['#cfa82a', '#6336a6', '#3b82dc', '#da6240', '#2f8f9d', '#9a9a9a']
LIGHT = {'#cfa82a'}                      # needs dark text on it
HOMES = [(-340, 70), (330, -130), (-30, -150), (110, 320), (430, 300), (-260, -260)]
CHAT = re.compile(r'^(.*/Codex)/\d{4}-\d\d-\d\d(?:[^0-9/][^/]*)?(?:/|$)', re.I)      # the Codex app names a chat's folder after its prompt, so never show it
TEMP = re.compile(r'^(?:/private)?/(?:tmp|var/folders|var/tmp)(?:/|$)')
# Folders named after a person's login, also as another system's disk shows them (/mnt/c/Users/...).
USER = re.compile(r'^(?:/mnt/[a-z]|/[a-z]|/var|/usr|/export|/System/Volumes/Data|/(?:media|run/media|mnt|Volumes)/[^/]+(?:/[^/]+)?)?/(?:Users|home)/[^/]+$|^/root$', re.I)
NESTED = re.compile(r'^(.*?)/(?:\.[\w-]+/)?\.?worktrees/([^/]+)')
NOTES = ('Working means a message or call was recorded in the last 5 minutes.',)


def unix(path):
    """A folder in one form: as the Linux inside Windows names it, if it is a Windows one, and with one slash at the start."""
    if re.match(r'[A-Za-z]:(?:[\\/]|$)|\\\\', path):
        path = re.sub(r'^([A-Za-z]):', lambda m: '/mnt/' + m[1].lower(), path.replace('\\', '/'))
        path = re.sub(r'^//wsl(?:\$|\.localhost)/[^/]+(?=/|$)', '/', path, flags=re.I)
    return re.sub('^//+', '/', os.path.normpath(path))


def inside(pattern, folder):
    """Whether a folder, or one that it is in, has this path or name. Capitals do not matter. A home folder's name, a login, does not count for what is in it."""
    p = unix(os.path.expanduser(pattern)).lower()
    if '/' in p and p[0] != '/':
        p = '*/' + p
    names = [os.path.basename(folder)]
    while len(folder) > 1:
        if any(text.lower() == p or fnmatch.fnmatchcase(text.lower(), p) for text in (folder, *names)):
            return True
        folder = os.path.dirname(folder)
        names = [os.path.basename(folder)] if names and folder != HOME and not USER.match(folder) else []
    return False


def folder_name(path, parent=False):
    """A folder's own name, without giving away a login name."""
    if USER.match(path) or path == HOME:
        return 'home folder'
    if path == '/tmp':
        return 'temporary folders'
    if CHAT.match(path + '/2000-01-01'):
        return 'Codex chats'
    up = os.path.dirname(path)
    return (('~' if USER.match(up) or up == HOME else os.path.basename(up)) + '/' if parent else '') + (os.path.basename(path) or path)


class Setup:
    """The defaults work without any configuration."""
    title = 'What your agents are doing'
    person = 'You'
    start = None                         # time of the oldest record to use; None for all
    subagents = 'circles'                # 'circles': one per project and subagent type. 'fold': count them in the agent that ran them
    machines = {'local': 'this computer'}
    notes = list(NOTES)

    def __init__(self, config=None):
        self.config, self.notes = config or {}, list(self.notes)
        for k in ('title', 'person', 'subagents'):
            if self.config.get(k):
                setattr(self, k, self.config[k])
        self._groups, self._of, self._text, self._git, self._used = [], {}, {}, {}, set()

    # --- finding agents ---
    def place(self, cwd, machine='local'):
        """Folder -> (project, worker), or None to leave the session out. A project is known by its full path here;
        the path never leaves this program. A worker is a git worktree of the project."""
        if not cwd:
            return None
        cwd = unix(cwd)
        if cwd not in self._git:
            found = self._find(cwd)
            hits = [p for p in self.config.get('ignore', []) if inside(p, cwd) or inside(p, found[0])]
            self._used.update(hits)
            self._git[cwd] = None if hits else found
        return self._git[cwd]

    def unused(self):
        """What "ignore" lists and no session matched, so that a project meant to be left out is not shown without a word."""
        return [p for p in self.config.get('ignore', []) if p not in self._used]

    def _find(self, cwd):
        m = CHAT.match(cwd)
        if m:
            return m.group(1), ''
        temp = bool(TEMP.match(cwd))     # throwaway folders count together, unless one is a worktree of a real project
        d = cwd
        while len(d) > 1 and d != HOME:
            git = os.path.join(d, '.git')
            if os.path.isdir(git):
                break
            if os.path.isfile(git):      # a linked worktree says where its main repository is
                try:
                    with open(git, errors='replace') as f:
                        m = re.match(r'gitdir: (.*)/\.git/worktrees/([^/\n]+)', f.read(8192))
                except OSError:
                    m = None
                if m:
                    return os.path.normpath(os.path.join(d, m.group(1))), os.path.basename(d)
                break
            d = os.path.dirname(d)
        else:
            if temp:
                return '/tmp', ''
            m = NESTED.match(cwd)        # the worktree is gone, but its path still tells
            return (m.group(1), m.group(2)) if m else (cwd, '')
        if temp:
            return '/tmp', ''
        m = NESTED.match(d)
        return (m.group(1), m.group(2)) if m else (d, '')

    def counted(self, s):
        """Whether a session counts. s: project, worker, sub, prompts, live."""
        return not (self.config.get('skip_single_prompt') and not s['sub'] and not s['worker'] and s['prompts'] < 2 and not s['live'])

    def lead(self, key, known):
        """The agent that a worker or subagent belongs to, or None. key: (project, worker, sub)."""
        project, worker, sub = key
        for k in ([(project, worker, '')] if sub else []) + ([(project, '', '')] if worker or sub else []):
            if k in known and k != key:
                return k
        return None

    # --- groups and names ---
    def prepare(self, sizes):
        """Called before each build with {project: messages}, to choose groups and names."""
        names = {}
        for p in sizes:
            names.setdefault(folder_name(p), []).append(p)
        given = self.config.get('names', {})
        for n, ps in names.items():
            for p in ps:
                here = folder_name(p, parent=len(ps) > 1 and folder_name(p) == os.path.basename(p))
                self._text[p] = given.get(p, given.get(here, given.get(n, here)))
        order = sorted(sizes, key=lambda p: -sizes[p])      # equal sizes stay in the order given, which does not come from names
        buckets, left = [], list(order)      # (name, projects, color)

        def take(name, projects, color=None):
            buckets.append((name, projects, color))
            left[:] = [p for p in left if p not in projects]
        for name, spec in (self.config.get('groups') or {}).items():
            spec = spec if isinstance(spec, dict) else {'projects': spec}
            take(name, [p for p in left if any(q in (p, self._text[p], os.path.basename(p)) or fnmatch.fnmatch(p, unix(os.path.expanduser(q)))
                                               for q in spec['projects'])], spec.get('color'))
        if not buckets:                  # automatic: by parent folder if that tells projects apart, else the biggest projects
            parents = {}
            for p in order:
                parents.setdefault(os.path.dirname(p), []).append(p)
            big = sorted((d for d in parents if len(parents[d]) > 1), key=lambda d: -sum(sizes[p] for p in parents[d]))[:5]
            if len(big) > 1:
                alike = [folder_name(d) for d in big]
                for d in big:
                    take(folder_name(d, parent=alike.count(folder_name(d)) > 1), parents[d])
            else:
                for p in order[:5]:
                    take(self._text[p], [p])
        rest = len(buckets)              # its name is ours, so share-safe mode may show it
        if left:
            take('Other projects', left[:], COLORS[-1])
        self._groups, self._of = [], {}
        for i, (name, projects, color) in enumerate(buckets):
            color = color or COLORS[i % 5]
            self._groups.append(dict(k=f'g{i}', name=name, color=color, light=color in LIGHT, **({'rest': 1} if i == rest else {})))
            self._of.update(dict.fromkeys(projects, f'g{i}'))

    def groups(self):
        """[{k, name, color, light}], in the order the page lists them."""
        return self._groups

    def group(self, project):
        return self._of[project]

    def home(self, group):
        """Where a group gathers, from the middle of the picture."""
        i = next((i for i, g in enumerate(self.groups()) if g['k'] == group), 0)
        return HOMES[i % len(HOMES)]

    def label(self, key):
        """-> (text, whether it is a real name). Share-safe mode hides names later, whatever this gives."""
        project, worker, sub = key
        return sub or worker or self._text[project], True

    # --- other sources: see references/adapters.md ---
    def machine(self, name):
        """A reader's machine name -> a key of self.machines."""
        return 'local'

    def status(self):
        """Live status, if something knows it: ({agent key: {machine: [status]}}, {machine: answered?}, {session ids}).
        Statuses: working, blocked, done, idle."""
        return {}, {}, set()

    def links(self, store):
        """Messages from other places: an iterable of (time, agent key, agent key). PERSON stands for you."""
        return []

    def problems(self):
        """Sentences for the page to show, such as a source that could not be read. Share-safe mode replaces them with one fixed sentence."""
        return []


PERSON = ('', '', '')


def check(c):
    """-> what is wrong with the settings, in words, or None. A single name where a list belongs is accepted."""
    if not isinstance(c, dict):
        return 'it must be an object, { ... }'
    texts = lambda v: isinstance(v, list) and all(isinstance(x, str) for x in v)
    types = dict(title=str, person=str, subagents=str, skip_single_prompt=bool, groups=dict, names=dict, folders=dict, kinds=dict, ignore=list)
    if isinstance(c.get('ignore'), str):
        c['ignore'] = [c['ignore']]
    for k, v in c.items():
        if k not in types:
            return f'there is no setting "{k}". There are: {", ".join(sorted(types))}'
        if not isinstance(v, types[k]):
            return f'"{k}" must be ' + {str: 'text', bool: 'true or false', dict: 'an object, { ... }', list: 'a list, [ ... ]'}[types[k]]
    if c.get('subagents', 'fold') not in ('fold', 'circles'):
        return '"subagents" must be "fold" or "circles"'
    if not texts(c.get('ignore', [])):
        return '"ignore" must be a list of names'
    if not texts(list(c.get('names', {}).values())):
        return '"names" must give a text for each project'
    for part in ('groups', 'folders', 'kinds'):
        for name, v in c.get(part, {}).items():
            if part != 'groups' and name not in {'folders': ('claude', 'codex', 'agentsview'), 'kinds': ('commands', 'wrappers', 'tools')}[part]:
                return f'"{part}" has no "{name}"'
            if isinstance(v, str):
                v = c[part][name] = [v]
            if part == 'groups' and isinstance(v, dict):
                if set(v) - {'projects', 'color'} or not re.match(r'#[0-9a-fA-F]{6}$', str(v.get('color', '#000000'))):
                    return f'group "{name}" may have "projects", a list, and "color", such as "#3b82dc"'
                v = v.get('projects')
            if not texts(v):
                return f'"{name}" in "{part}" must be a list of names'
    try:
        kinds.configure(**c.get('kinds', {}))
    except re.error as e:
        return f'"wrappers" has something that is not a regular expression: {e}'


def load(path):
    if not path or not os.path.exists(path):
        return {}
    with open(path) as f:
        return json.load(f)
