import importlib.util, json, os, sys
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler

os.chdir(r'C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\speech-applicability-core-ux-fb0425f048bb-6f9fc4ad')
sys.path.insert(0, 'tests'); sys.path.insert(0, '.')
spec = importlib.util.spec_from_file_location('e2e_speech', 'tests/ui_p0a_ux_speech_compact_e2e.py')
e2e = importlib.util.module_from_spec(spec); spec.loader.exec_module(e2e)
api = e2e.make_api_handler()
SDK = e2e.SDK_STUB
WEBROOT = os.path.abspath('web')

class FakeReq:
    def __init__(self, url, method, headers, post_data):
        self.url = url; self.method = method; self.headers = headers; self.post_data = post_data

class FakeRoute:
    def __init__(self, req):
        self.request = req; self.status = None; self.body = None; self.ctype = None
    def fulfill(self, status=200, content_type='application/json', body=''):
        self.status = status; self.body = body; self.ctype = content_type

class H(SimpleHTTPRequestHandler):
    def _send(self, status, ctype, body):
        data = body.encode('utf-8') if isinstance(body, str) else body
        self.send_response(status); self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(data))); self.end_headers()
        try: self.wfile.write(data)
        except Exception: pass
    def do_GET(self):
        path = self.path.split('?')[0]
        if path == '/static/vendor/telegram-web-app.js':
            return self._send(200, 'application/javascript', SDK)
        if path.startswith('/api/'):
            hdrs = {k.lower(): v for k, v in self.headers.items()}
            r = FakeRoute(FakeReq('http://127.0.0.1:8871' + self.path, 'GET', hdrs, None))
            api(r)
            return self._send(r.status or 200, r.ctype or 'application/json', r.body or '{}')
        if path in ('/', '', '/index.html'):
            path = '/index.html'
        rel = path[len('/web/'):] if path.startswith('/web/') else path.lstrip('/')
        full = os.path.join(WEBROOT, rel.replace('/', os.sep))
        if not os.path.isfile(full):
            return self._send(404, 'text/plain', 'not found')
        ctype = self.guess_type(full)
        with open(full, 'rb') as f: data = f.read()
        self._send(200, ctype, data)
    def do_POST(self):
        n = int(self.headers.get('Content-Length') or 0)
        body = self.rfile.read(n).decode('utf-8') if n else ''
        hdrs = {k.lower(): v for k, v in self.headers.items()}
        r = FakeRoute(FakeReq('http://127.0.0.1:8871' + self.path, 'POST', hdrs, body))
        api(r)
        self._send(r.status or 200, r.ctype or 'application/json', r.body or '{}')
    do_PUT = do_POST
    do_DELETE = do_POST
    def log_message(self, *a): pass

httpd = ThreadingHTTPServer(('127.0.0.1', 8871), H)
print('serving', WEBROOT, flush=True)
httpd.serve_forever()

