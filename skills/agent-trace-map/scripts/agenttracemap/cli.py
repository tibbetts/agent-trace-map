"""The command line. python3 agent_trace_map.py --help"""
import argparse, json, os, sqlite3, sys, threading, time

from . import build, serve
from .readers import claude, codex
from .setup import HOME, Setup, check, load
from .share import Share, visible
from .store import forget, open_store, progress, update

DATA = os.path.join(os.environ.get('XDG_CACHE_HOME') or os.path.join(HOME, '.cache'), 'agent-trace-map')
WHY = {'NoZstd': 'are compressed, and need Python 3.14 or the zstd program to read', 'PermissionError': 'could not be opened',
       'FileNotFoundError': 'disappeared while reading', 'OSError': 'are damaged', 'NotAFile': 'are not files (a broken link, for example)'}


def plain(text):
    """For the terminal: a folder's name may hold control codes."""
    return ''.join(c if c.isprintable() else '?' for c in text)


def folders(args, config):
    for p in [p for v in (args.claude, args.codex, args.agentsview, *config.get('folders', {}).values()) for p in v or []]:
        if not os.path.exists(os.path.expanduser(p)):
            sys.exit(f'There is no {p}')
    given = {'claude': args.claude, 'codex': args.codex, 'agentsview': args.agentsview}
    conf = config.get('folders', {})
    if any(given.values()):
        return {k: v for k, v in given.items() if v}
    return {k: conf.get(k, d) for k, d in (('claude', claude.DEFAULT), ('codex', codex.DEFAULT), ('agentsview', [])) if conf.get(k, d)}


def collect(args, setup, quiet=False):
    """Read what is new and return (db, folders, report)."""
    db = open_store(os.path.join(args.data, 'store.db'))
    where = folders(args, setup.config)
    if args.fresh:
        forget(db)
    full = lambda p: os.path.abspath(os.path.expanduser(p))
    now, had = {f'{k} {full(p)}' for k, v in where.items() for p in v}, db.execute("select v from meta where k='folders'").fetchone()
    gone = set(json.loads(had[0])) - now if had else set()
    if gone:                             # never drop counts on our own: their logs may be gone by now
        sys.exit('The counts in ' + args.data + ' also came from other folders:\n  ' + '\n  '.join(map(plain, sorted(gone)))
                 + '\nGive those folders too, or use another --data folder, or start again with --fresh.')
    kinds = json.dumps(setup.config.get('kinds', {}), sort_keys=True)
    was = db.execute("select v from meta where k='kinds'").fetchone()
    if was and was[0] != kinds and not quiet:
        progress('The "kinds" setting changed. Calls counted before keep their old kind, unless you use --fresh.')
    db.executemany('insert or replace into meta values(?,?)', [('folders', json.dumps(sorted(now))), ('kinds', kinds)])
    try:
        r = update(db, setup, where, time.time(), (lambda t: None) if quiet else progress)
    except sqlite3.DatabaseError as e:
        if 'agentsview' not in where:
            raise
        sys.exit(f'The agentsview database could not be read: {e}')
    db.commit()
    return db, where, r


def adapter(path):
    import importlib.util
    if not os.path.isfile(path):
        sys.exit(f'No adapter file at {path}')
    spec = importlib.util.spec_from_file_location('adapter', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if not hasattr(module, 'Mine'):
        sys.exit(f'{path} has no class Mine')
    return module.Mine


def tell(db, r, where, setup):
    out = [f"{r['sessions']:,} sessions found in {', '.join(where)}, counting subagents; {r['read']:,} were new or changed."]
    for why, n in r['unread'].items():
        out.append(f"{n:,} sessions {WHY.get(why, 'could not be understood')} and were skipped.")
    if r['lines']:
        out.append(f"{r['lines']:,} records could not be read and were skipped.")
    blank = db.execute('select count(*) from ses where project is null').fetchone()[0]
    if blank:
        out.append(f'{blank:,} sessions have no folder or are in ignored projects, and are left out.')
    for p in setup.unused():
        out.append(f'"ignore" has "{plain(p)}", but no session matches it, so it left nothing out.')
    return out


def say_names(page, args):
    """Say which names the finished page shows."""
    if not args.share:
        print(f"It shows {len({n['t'] for n in page['nodes'] if 'named' in n}):,} real names. To let someone else see it, use --share.")
        return
    seen = visible(page)
    for name in args.show:
        if name.split(' / ')[-1] not in {s.split(' / ')[-1] for s in seen}:
            progress(f'Nothing is called {plain(name)}, so --show did nothing for it. Worktrees and subagent types need their full name: "project / worktree / type".')
    print('Names that can be seen: ' + (', '.join(map(plain, seen)) or 'none') + '. Activity times, counts and which projects are grouped together can be seen too.\n'
          'So someone who knows when a hidden project was worked on, for example from its public commits, can recognise it.')


def refresh(args, setup, pages, hide):
    db = None
    try:
        db, _, _ = collect(args, setup, quiet=True)
        pages.update(serve.files(*build.build(db, setup, time.time(), hide)))
        db.commit()
    except (Exception, SystemExit) as e:
        progress(f'{time.strftime("%H:%M")} refresh failed: {type(e).__name__}')
        pages.update(serve.status(False, bool(hide)))
    finally:
        if db:
            db.close()                   # also after a failure, or its lock would stop every later refresh


def main(argv=None):
    try:
        return run(argv)
    except sqlite3.OperationalError as e:
        sys.exit(f'The stored counts could not be used: {e}. If another run is busy with them, try again later, or use another --data folder.')
    except PermissionError as e:
        sys.exit(f'No permission to use {e.filename}')


def run(argv):
    p = argparse.ArgumentParser(prog='agent_trace_map.py', description='Draw your coding agents and the kinds of tool call they make, from the traces on this computer. Nothing is sent anywhere.')
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument('--claude', action='append', metavar='FOLDER', help='a Claude Code folder (default ~/.claude/projects); may be repeated. Giving any folder replaces all the defaults')
    common.add_argument('--codex', action='append', metavar='FOLDER', help='a Codex folder (default ~/.codex/sessions); may be repeated')
    common.add_argument('--agentsview', action='append', metavar='FILE', help='an agentsview database, if you use that program')
    common.add_argument('--config', metavar='FILE', help='settings (default: config.json in the data folder)')
    common.add_argument('--adapter', metavar='FILE', help='a Python file of yours with a class Mine(Setup): see references/adapters.md')
    common.add_argument('--data', default=DATA, metavar='FOLDER', help=f'where counts are kept between runs (default {DATA.replace(HOME, "~")})')
    common.add_argument('--fresh', action='store_true', help='forget the stored counts and places, and read everything again. Sessions whose logs are gone are lost')
    share = argparse.ArgumentParser(add_help=False)
    share.add_argument('--share', action='store_true', help='hide every project, worktree, subagent and group name, except those given with --show')
    share.add_argument('--show', action='append', default=[], metavar='NAME', help='with --share: a project or group that may be named, or a worktree or subagent type as "project / worktree / type"; may be repeated')
    sub = p.add_subparsers(dest='cmd', required=True)
    c = sub.add_parser('html', parents=[common, share], help='write one HTML file that works on its own')
    c.add_argument('-o', '--output', help='default: agent-trace-map.html, or agent-trace-map-share.html with --share')
    c = sub.add_parser('serve', parents=[common, share], help='serve a page on this computer that refreshes itself')
    c.add_argument('--port', type=int, default=0, help='default: any free port')
    c.add_argument('--every', type=float, default=15, metavar='MINUTES')
    sub.add_parser('projects', parents=[common], help='list the projects found, with the group and name each one gets')
    c = sub.add_parser('sample', help='write a made-up archive to try this on')
    c.add_argument('folder')
    c.add_argument('--sessions', type=int, default=150)
    args = p.parse_args(argv)
    if args.cmd == 'sample':
        from .sample import write_sample
        write_sample(args.folder, args.sessions)
        print(f'Made-up traces are in {args.folder}. Try: html --claude {args.folder}/claude --codex {args.folder}/codex --data {args.folder}/data')
        return 0
    own = os.path.join(args.data, 'config.json')
    if os.path.isfile(own) and os.stat(own).st_uid == os.getuid():
        os.chmod(own, 0o600)             # it holds names
    try:
        config = load(args.config or own)
    except ValueError as e:
        sys.exit(f'The settings file is not valid JSON: {e}')
    if args.config and not os.path.exists(args.config):
        sys.exit(f'No settings file at {args.config}')
    wrong = check(config)
    if wrong:
        sys.exit('The settings file has a mistake: ' + wrong)
    if args.cmd == 'html' and not args.output:
        args.output = 'agent-trace-map-share.html' if args.share else 'agent-trace-map.html'
    if args.cmd == 'html' and not os.path.isdir(os.path.dirname(os.path.abspath(args.output))):
        sys.exit(f'There is no folder {os.path.dirname(args.output)}')
    os.umask(0o077)                      # what we write is for this user only
    setup = adapter(args.adapter)(config) if args.adapter else Setup(config)
    if args.cmd != 'projects' and args.show and not args.share:
        sys.exit('--show only means something together with --share.')
    hide = Share(args.show) if args.cmd != 'projects' and args.share else None
    os.makedirs(args.data, mode=0o700, exist_ok=True)
    if os.path.abspath(args.data) == os.path.abspath(DATA):
        os.chmod(DATA, 0o700)            # ours alone, even if something else made it. Another folder may have other uses
    db, where, report = collect(args, setup)
    for line in tell(db, report, where, setup):
        progress(line)
    if not db.execute('select 1 from ses where counted limit 1').fetchone():
        sys.exit('No sessions were found. Give the folders with --claude or --codex.')

    if args.cmd == 'projects':
        rows = db.execute('''select project,count(distinct worker)-max(worker=''),sum(sub=''),sum(sub!=''),
          (select sum(n) from cnt join ses b using(sid) where kind='m' and b.project=ses.project) from ses where counted group by 1 order by 5 desc''').fetchall()
        setup.prepare({r[0]: r[4] or 0 for r in rows})
        names = {g['k']: g['name'] for g in setup.groups()}
        print(f'{"name":32} {"group":24} {"sessions":>8} {"subagents":>9} {"worktrees":>9} {"messages":>9}')
        for proj, wt, n, s, m in rows:
            print(f'{plain(setup.label((proj, "", ""))[0])[:32]:32} {plain(names[setup.group(proj)])[:24]:24} {n:8,} {s:9,} {max(0, wt):9,} {m or 0:9,}')
        return 0
    if args.cmd == 'html':
        page, lapses = build.build(db, setup, time.time(), hide)
        db.commit()
        with open(args.output, 'w', encoding='utf-8') as f:
            f.write(serve.one_file(page, lapses))
        say_names(page, args)
        return 0

    page, lapses = build.build(db, setup, time.time(), hide)
    db.commit()
    db.close()
    say_names(page, args)
    pages = serve.files(page, lapses)    # in memory: another run on the same data folder must not change what this one shows
    try:
        web = serve.server(pages, args.port)
    except OSError as e:
        sys.exit(f'Port {args.port} cannot be used: {e.strerror}')

    def keep_fresh():
        while True:
            time.sleep(max(1, args.every) * 60)
            refresh(args, setup, pages, hide)
    args.fresh = False
    threading.Thread(target=keep_fresh, daemon=True).start()
    print(f'Open http://127.0.0.1:{web.server_address[1]}/  It refreshes every {args.every:g} minutes. Other accounts on this computer can open it too. Stop with Ctrl-C.', flush=True)
    try:
        web.serve_forever()
    except KeyboardInterrupt:
        return 0
