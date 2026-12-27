"""Page server: a short fixed list of files on 127.0.0.1, nothing else."""
import gzip, hashlib, json, os, tempfile, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .setup import NOTES

WEB = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'web')
JS, JSON = 'text/javascript; charset=utf-8', 'application/json'
CSP = "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'"


def files(page, lapses):
    """{name: text} of everything a page asks for."""
    pack = lambda o: json.dumps(o, separators=(',', ':')).encode()
    return {'map.json': pack(page), **{f'lapse-{n}.json': pack(l) for n, l in lapses.items()}, **status(True, 'utc' in page)}


def status(ok, share=False):
    # The page gets only the fact and the time: an error message could contain a name or a path.
    return {'status.json': json.dumps(dict(ok=ok, at=int(time.time() // 60 * 60 if share else time.time()))).encode()}


def write(folder, data):
    """For a setup that collects in one program and serves in another. Each file is replaced in one step, so that a page never
    reads half of it. The folder must belong to one setup: whoever writes last decides what is served."""
    for name, body in data.items():
        fd, tmp = tempfile.mkstemp(dir=folder, prefix=name + '.')      # a new file that only this user can read
        try:
            with os.fdopen(fd, 'wb') as f:
                f.write(body)
            os.replace(tmp, os.path.join(folder, name))
        except BaseException:
            os.unlink(tmp)
            raise


def publish(folder, page, lapses):
    write(folder, files(page, lapses))


def failed(folder):
    write(folder, status(False))


def handler(source, hosts=()):
    """source: a folder that publish() writes to, or a dict from files(), which may be replaced while running."""
    files = {'/': (os.path.join(WEB, 'index.html'), 'text/html; charset=utf-8'), '/style.css': (os.path.join(WEB, 'style.css'), 'text/css; charset=utf-8'),
             **{f'/{n}': (os.path.join(WEB, n), JS) for n in ('app.js', 'logic.js')},
             **{f'/{n}': (n, JSON) for n in ('map.json', 'status.json', 'lapse-24h.json', 'lapse-7d.json', 'lapse-all.json')}}

    class Handler(BaseHTTPRequestHandler):
        protocol_version, timeout = 'HTTP/1.1', 60

        def do_GET(self):
            host = self.headers.get('Host', '').rsplit(':', 1)[0]
            f = files.get(self.path.split('?')[0])
            if host not in ('127.0.0.1', 'localhost') and not host.endswith(tuple(hosts) or ('\0',)):
                return self.reply(403, b'', 'text/plain')       # another website pointing its own name at this address
            try:
                if f[1] == JSON and isinstance(source, dict):
                    body = source[f[0]]
                else:
                    with open(os.path.join(source, f[0]) if f[1] == JSON else f[0], 'rb') as page:
                        body = page.read()
            except (OSError, TypeError, KeyError):
                body = None
            if body is None:
                return self.reply(404, b'not found', 'text/plain')
            tag = '"' + hashlib.sha1(body).hexdigest()[:16] + '"'
            if self.headers.get('If-None-Match') == tag:
                return self.reply(304, b'', f[1], tag)
            self.reply(200, body, f[1], tag)

        do_HEAD = do_GET

        def reply(self, code, body, ctype, tag=None):
            zipped = len(body) > 1000 and 'gzip' in self.headers.get('Accept-Encoding', '')
            if zipped:
                body = gzip.compress(body, 5)
            self.send_response(code)
            for k, v in {'Content-Type': ctype, 'Cache-Control': 'no-cache', 'X-Content-Type-Options': 'nosniff', 'Referrer-Policy': 'no-referrer',
                         'Vary': 'Accept-Encoding', 'Content-Security-Policy': CSP, **({'ETag': tag} if tag else {}),
                         **({'Content-Encoding': 'gzip'} if zipped else {})}.items():
                self.send_header(k, v)
            if code != 304:
                self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            if self.command != 'HEAD' and code != 304:
                self.wfile.write(body)

        def log_message(self, *a):
            pass
    return Handler


def server(source, port, hosts=()):
    ThreadingHTTPServer.daemon_threads = True
    return ThreadingHTTPServer(('127.0.0.1', port), handler(source, hosts))


def one_file(page, lapses):
    """The whole picture as one HTML page that asks the network for nothing."""
    def web(n):
        with open(os.path.join(WEB, n), encoding='utf-8') as f:
            return f.read()
    data = {'map.json': dict(page, snapshot=1, notes=[n for n in page['notes'] if n not in NOTES]), 'status.json': dict(ok=True, at=page['collected']), **{f'lapse-{n}.json': v for n, v in lapses.items()}}
    text = json.dumps(data, separators=(',', ':')).replace('<', '\\u003c')
    logic = web('logic.js').replace('\nexport ', '\n')
    app = '\n'.join(l for l in web('app.js').split('\n') if not l.startswith('import '))
    csp = "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src data:"
    html = web('index.html').replace('<meta charset="utf-8">', f'<meta charset="utf-8">\n<meta http-equiv="Content-Security-Policy" content="{csp}">')
    html = html.replace('<link rel="stylesheet" href="style.css">', '<style>' + web('style.css') + '</style>')
    return html.replace('<script type="module" src="app.js"></script>',
                        f'<script type="application/json" id="saved">{text}</script>\n<script type="module">\n{logic}\n{app}</script>')
