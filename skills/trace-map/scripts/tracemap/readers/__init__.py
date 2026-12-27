"""One small module per trace format. references/readers.md says how to add one."""
from collections import namedtuple

# One session's worth of facts. sub: subagent type, or ''. alias: other ids that messages may use for it.
Session = namedtuple('Session', 'id cwd machine sub prompts alias')
# events: (time, kind, key). kind: 'm' message, 'typed' your prompt, 'peer' a message from another agent, 'start' a subagent's
# first message, or a kind of tool call. key: a number that is the same wherever a copy of this record appears, or None.
# links: (time, '' to or 'from:', id or alias of the other agent, key of its event). The store keeps only a digest of that id.
# since: None if events replace everything known, 'add' if they come after it,
# or a time, if they replace everything from then on.
Batch = namedtuple('Batch', 'session events links since state skipped')


def key(*parts):
    """A stable 63-bit number for a record's own id."""
    import hashlib
    return int.from_bytes(hashlib.blake2b('\x1f'.join(map(str, parts)).encode('utf-8', 'replace'), digest_size=8).digest(), 'big') >> 1


def text(v):
    """A folder or name from a log, fit to store and to give to the system. Raises ValueError for anything that is not one."""
    if v is None:
        return ''
    if not isinstance(v, str) or '\0' in v or len(v) > 4096:
        raise ValueError
    return v.encode('utf-8', 'replace').decode()


def epoch(ts):
    """ISO time -> seconds, or None, also for years that no log can be from. Works on Python 3.9, which does not accept 'Z' or odd fractions."""
    import calendar, re
    m = re.match(r'(\d{4})-(\d\d)-(\d\d)[T ](\d\d):(\d\d):(\d\d)(\.\d+)?(Z|[+-]\d\d:?\d\d)?$', ts) if isinstance(ts, str) else None
    if not m:
        return None
    try:
        t = calendar.timegm(tuple(int(m.group(i)) for i in range(1, 7))) + float(m.group(7) or 0)
    except (ValueError, OverflowError):
        return None
    z = m.group(8)
    if z and z != 'Z':
        off = int(z[1:3]) * 3600 + int(z[-2:]) * 60
        t += -off if z[0] == '+' else off
    return t if 946684800 <= t < 4102444800 else None      # 2000 to 2099
