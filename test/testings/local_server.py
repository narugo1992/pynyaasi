"""
A scripted HTTP server on ``127.0.0.1``, to play what a site really does to a client: refusing with 429 or 503,
answering slowly, ... without mocking ``requests`` or ``urllib3``.
"""
import threading
import time
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Dict, List

EMPTY_PAGE = '<html><body></body></html>'


@dataclass
class Reply:
    status: int = 200
    body: str = EMPTY_PAGE
    headers: Dict[str, str] = field(default_factory=dict)
    delay: float = 0.0
    # Sent with the headers, then the rest of the body waits this long: a site
    # which starts answering and then stalls, so a read timeout fires mid-body.
    body_delay: float = 0.0


class LocalServer:
    def __init__(self):
        self.replies: List[Reply] = []
        self.requests: List[str] = []
        self._lock = threading.Lock()

        owner = self

        class _Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                with owner._lock:
                    owner.requests.append(self.path)
                    reply = owner.replies.pop(0) if len(owner.replies) > 1 else owner.replies[0]
                if reply.delay:
                    time.sleep(reply.delay)
                data = reply.body.encode('utf-8')
                try:
                    self.send_response(reply.status)
                    for key, value in reply.headers.items():
                        self.send_header(key, value)
                    self.send_header('Content-Type', 'text/html; charset=utf-8')
                    self.send_header('Content-Length', str(len(data)))
                    self.end_headers()
                    if reply.body_delay:
                        half = len(data) // 2
                        self.wfile.write(data[:half])
                        self.wfile.flush()
                        time.sleep(reply.body_delay)
                        self.wfile.write(data[half:])
                    else:
                        self.wfile.write(data)
                except (BrokenPipeError, ConnectionResetError):
                    # the client gave up waiting (a timeout), nobody reads the answer any more
                    pass

            def log_message(self, format, *args):
                pass

        self._server = ThreadingHTTPServer(('127.0.0.1', 0), _Handler)
        self._server.daemon_threads = True
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    @property
    def url(self) -> str:
        host, port = self._server.server_address[:2]
        return f'http://{host}:{port}'

    def script(self, *replies: Reply):
        """The replies in order, the last one is repeated forever."""
        with self._lock:
            self.replies = list(replies)
            self.requests = []

    def start(self):
        self._thread.start()

    def stop(self):
        self._server.shutdown()
        self._server.server_close()


def closed_port_url() -> str:
    server = ThreadingHTTPServer(('127.0.0.1', 0), BaseHTTPRequestHandler)
    host, port = server.server_address[:2]
    server.server_close()
    return f'http://{host}:{port}'
