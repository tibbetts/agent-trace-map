"""Shared by the readers of .jsonl traces: find the files, and read what is new in one, line by line, without holding it in memory."""
import hashlib, os, stat, subprocess, sys

LONGEST = 32 << 20     # bytes in a line; a longer one is skipped, not held in memory


class NotAFile(Exception):
    """A link to nothing, a named pipe, a device: something that only looks like a log."""


class NoZstd(Exception):
    pass


def opened(path):
    """Open a regular file for reading. Never waits, as opening a named pipe would."""
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        os.close(fd)
        raise NotAFile(path)
    return os.fdopen(fd, 'rb')


def find(folders, inner, wanted):
    """-> [(path relative to its folder, stamp, path)] for each log in the folders, once, whatever links there are.
    inner: a folder to step into if it is there. stamp: 'size:time', or '!' and the reason if the file cannot be read."""
    seen, out = set(), {}

    def once(st):
        new = (st.st_dev, st.st_ino) not in seen
        seen.add((st.st_dev, st.st_ino))
        return new

    def bad(path, root, reason):
        out.setdefault(os.path.relpath(path, root), (0, '!' + reason, path))

    for root in folders:
        root = os.path.expanduser(root)
        if os.path.isdir(os.path.join(root, inner)):
            root = os.path.join(root, inner)
        real, linked, later = [root], [], []
        while real or linked:            # links last, so that a file keeps its own place if a link leads to it too
            folder = real.pop() if real else linked.pop(0)
            try:
                if not once(os.stat(folder)):
                    continue
                with os.scandir(folder) as it:
                    entries = sorted(it, key=lambda e: e.name)
            except OSError as e:
                if folder != root:
                    bad(folder, root, type(e).__name__)
                continue
            for e in entries:
                if e.name.startswith('.'):
                    continue
                try:
                    st = os.stat(e.path)
                    if stat.S_ISDIR(st.st_mode):
                        (linked if e.is_symlink() else real).append(e.path)
                    elif not wanted(os.path.relpath(e.path, root)):
                        continue
                    elif not stat.S_ISREG(st.st_mode):
                        raise NotAFile
                    elif e.is_symlink():
                        later.append((os.path.relpath(e.path, root), st, e.path))
                    elif once(st):
                        _add(out, os.path.relpath(e.path, root), st, e.path)
                except (OSError, NotAFile) as x:
                    if wanted(os.path.relpath(e.path, root)):
                        bad(e.path, root, 'NotAFile' if isinstance(x, (NotAFile, FileNotFoundError)) else type(x).__name__)
        for rel, st, path in later:
            if once(st):
                _add(out, rel, st, path)
    return [(rel, stamp, path) for rel, (_, stamp, path) in out.items()]


def _add(out, rel, st, path):
    if rel not in out or st.st_size > out[rel][0]:       # the same session in two folders: the longer one
        out[rel] = (st.st_size, f'{st.st_size}:{st.st_mtime_ns}', path)


def _mark(f, at):
    """Tells whether a file still has the same text before this point. A hash, so that no text is stored."""
    f.seek(max(0, at - 4096))
    return hashlib.sha256(f.read(min(4096, at))).hexdigest()[:16]


def lines(path, state):
    """-> (iterator of complete lines as bytes, whether they follow what was read before, dict that gets the new position)"""
    pos = {}
    f = opened(path)
    if path.endswith('.zst'):
        return _zst(f), False, pos
    at = (state or {}).get('at', 0)
    more = bool(at) and os.fstat(f.fileno()).st_size >= at and _mark(f, at) == state.get('mark')
    f.seek(at if more else 0)

    def run():
        n = at if more else 0
        for line, size in _split(f):
            if not size:                     # still being written: leave it for next time
                break
            n += size
            yield line
        pos.update(at=n, mark=_mark(f, n))
        f.close()
    return run(), more, pos


def _split(f):
    """-> (line, its size), with size 0 for a last line that has no end. One that is too long comes as b'!'."""
    part = f.readline(LONGEST)
    while part:
        line, size = part, len(part)
        while part and not part.endswith(b'\n'):
            part = f.readline(LONGEST)
            size += len(part)
            line = b'!' if part else line
        yield line, size if part else 0
        part = f.readline(LONGEST)


def _zst(file):
    with file:
        if sys.version_info >= (3, 14):
            try:
                from compression import zstd
                with zstd.open(file, 'rb') as f:
                    yield from (l for l, _ in _split(f))
                return
            except ImportError:
                pass
        try:
            p = subprocess.Popen(['zstd', '-dcq'], stdin=file, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        except FileNotFoundError:
            raise NoZstd('compressed') from None
        with p.stdout:
            yield from (l for l, _ in _split(p.stdout))
        if p.wait():
            raise OSError('damaged compressed file')
