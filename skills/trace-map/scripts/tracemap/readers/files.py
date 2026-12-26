"""Shared by the readers of .jsonl traces: read what is new in a file, line by line, without holding it in memory."""
import hashlib, os, subprocess, sys


def stamp(path):
    st = os.stat(path)
    return f'{st.st_size}:{st.st_mtime_ns}'


def _mark(f, at):
    """Tells whether a file still has the same text before this point. A hash, so that no text is stored."""
    f.seek(max(0, at - 4096))
    return hashlib.sha256(f.read(min(4096, at))).hexdigest()[:16]


def lines(path, state):
    """-> (iterator of complete lines as bytes, whether they follow what was read before, dict that gets the new position)"""
    pos = {}
    if path.endswith('.zst'):
        return _zst(path), False, pos
    f = open(path, 'rb')
    at = (state or {}).get('at', 0)
    more = bool(at) and os.fstat(f.fileno()).st_size >= at and _mark(f, at) == state.get('mark')
    f.seek(at if more else 0)

    def run():
        n = at if more else 0
        for line in f:
            if not line.endswith(b'\n'):     # still being written: leave it for next time
                break
            n += len(line)
            yield line
        pos.update(at=n, mark=_mark(f, n))
        f.close()
    return run(), more, pos


class NoZstd(Exception):
    pass


def _zst(path):
    if sys.version_info >= (3, 14):
        try:
            from compression import zstd
            with zstd.open(path, 'rb') as f:
                yield from f
            return
        except ImportError:
            pass
    try:
        p = subprocess.Popen(['zstd', '-dcq', '--', path], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    except FileNotFoundError:
        raise NoZstd('compressed') from None
    with p.stdout:
        yield from p.stdout
    if p.wait():
        raise OSError('damaged compressed file')
