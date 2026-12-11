import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest

from distribution import obtain


def test_source_fallback_resume_and_integrity(tmp_path):
    data = bytes(range(251)) * 100
    requests = []

    class Server(BaseHTTPRequestHandler):
        def do_GET(self):
            offset = int(self.headers.get('Range', 'bytes=0-')[6:-1])
            requests.append((self.path, offset))
            if self.path == '/absent':
                self.send_error(404)
                return
            payload = (data if self.path == '/valid' else b'x' * len(data))[offset:]
            self.send_response(206 if offset else 200)
            if offset:
                self.send_header('Content-Range', f'bytes {offset}-{len(data)-1}/{len(data)}')
            self.send_header('Content-Length', str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    server = ThreadingHTTPServer(('127.0.0.1', 0), Server)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = 'http://127.0.0.1:' + str(server.server_port)
        item = dict(bytes=len(data), sha256=hashlib.sha256(data).hexdigest(),
                    path='cache/asset', urls=[base + '/absent', base + '/valid'])
        target = tmp_path / item['path']
        target.parent.mkdir()
        target.with_suffix('.part').write_bytes(data[:227])
        assert obtain(tmp_path, item).read_bytes() == data
        assert requests == [('/absent', 227), ('/valid', 227)]
        requests.clear()
        assert obtain(tmp_path, item) == target and not requests
        target.unlink()
        item['urls'] = [base + '/corrupt']
        with pytest.raises(ValueError, match='SHA-256'):
            obtain(tmp_path, item)
        assert not target.exists() and not target.with_suffix('.part').exists()
        item['urls'] = [base + '/valid']
        assert obtain(tmp_path, item).read_bytes() == data
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
