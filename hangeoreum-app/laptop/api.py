import json
import os
import socket
import sqlite3
import ssl
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from errors import Problem
from localnet import PORTS, allowed_address, tls_identity
from photos import MAX_IMAGE
from policy import TASKS
from storage import SOURCES

MAX_BODY = ((MAX_IMAGE + 2) // 3) * 4 + 4096


class Handler(BaseHTTPRequestHandler):
    server_version = 'Hangeoreum/0.4'
    protocol_version = 'HTTP/1.0'

    def log_message(self, *_):
        # URLs, headers, bodies and provider responses never go to a log.
        pass

    def reply(self, status, value):
        body = json.dumps(value, ensure_ascii=False).encode()
        try:
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Connection', 'close')
            self.end_headers()
            self.wfile.write(body)
        except OSError:
            pass

    def read_json(self, limit):
        if (self.headers.get('Transfer-Encoding')
            or self.headers.get_content_type() != 'application/json'
            or len(self.headers.get_all('Content-Length', [])) != 1):
            raise Problem('bad_input')
        try:
            length = int(self.headers.get('Content-Length', '0'))
        except ValueError:
            raise Problem('bad_input') from None
        if length > limit:
            raise Problem('photo_size' if limit == MAX_BODY else 'bad_input', 413)
        if length < 2:
            raise Problem('bad_input')
        try:
            data = json.loads(self.rfile.read(length))
        except (ValueError, RecursionError, OSError):
            raise Problem('bad_input') from None
        if not isinstance(data, dict):
            raise Problem('bad_input')
        return data

    def route(self, method):
        try:
            path = urlsplit(self.path)
            self.reply(200, self.action(method, path))
        except Problem as exc:
            self.reply(exc.status, {'error': exc.payload()})
        except (OSError, sqlite3.Error):
            issue = Problem('storage', 503)
            self.reply(issue.status, {'error': issue.payload()})
        except (ValueError, TypeError, RecursionError):
            issue = Problem('bad_input')
            self.reply(issue.status, {'error': issue.payload()})
        except Exception:
            self.reply(500, {'error': Problem('startup', 500).payload()})

    def action(self, method, path):
        svc = self.server.service
        # Android/host TLS clients identify the local IP in Host.
        if path.scheme or path.netloc or self.headers.get('Origin'):
            raise Problem('auth', 403)
        if method == 'POST' and path.path == '/api/pair':
            data = self.read_json(2048)
            return svc.pair(data.get('secret'), data.get('device_id'))
        owner = svc.authenticate(self.headers.get('Authorization', ''))
        if method == 'GET':
            if path.path == '/api/health':
                return svc.phone_health(owner)
            if path.path == '/api/tasks':
                return {'tasks': list(TASKS.values())}
            if path.path == '/api/records':
                params = parse_qs(path.query, max_num_fields=3)
                source = params.get('source', [''])[0]
                offset = int(params.get('offset', ['0'])[0])
                if source not in SOURCES or not 0 <= offset <= 100_000:
                    raise Problem('bad_input')
                rows = svc.storage.records(source, owner, limit=101, offset=offset)
                return {'records': rows[:100], 'next_offset': offset + 100 if len(rows) > 100 else None}
        if method == 'POST':
            if path.path == '/api/guide':
                return svc.guide(owner, self.read_json(MAX_BODY))
            if path.path == '/api/speak':
                return svc.speak(owner, self.read_json(2048))
            if path.path == '/api/record':
                return {'record': svc.family_record(owner, self.read_json(4096))}
        raise Problem('not_found', 404)

    def do_GET(self):
        self.route('GET')

    def do_POST(self):
        self.route('POST')


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name != 'nt'

    def __init__(self, service, address='0.0.0.0', port_candidates=PORTS, loopback=False):
        self.service, self.loopback = service, loopback
        self.tls, self.fingerprint = tls_identity(service.storage.root)
        self.workers = threading.BoundedSemaphore(16)
        super().__init__((address, 0), Handler, bind_and_activate=False)
        if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        last = None
        for port in port_candidates:
            self.server_address = (address, port)
            try:
                self.server_bind()
            except OSError as exc:
                last = exc
                continue
            break
        else:
            self.server_close()
            raise Problem('port', 503) from last
        self.server_activate()

    def verify_request(self, request, client_address):
        return allowed_address(client_address[0], self.loopback)

    def process_request(self, request, client_address):
        if not self.workers.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self.workers.release()
            raise

    def process_request_thread(self, request, client_address):
        conn = request
        try:
            request.settimeout(8)
            conn = self.tls.wrap_socket(request, server_side=True)
            conn.settimeout(12)
            self.finish_request(conn, client_address)
        except (OSError, ssl.SSLError):
            pass
        finally:
            self.shutdown_request(conn)
            self.workers.release()

    def handle_error(self, request, client_address):
        pass

    def start(self):
        thread = threading.Thread(target=self.serve_forever, daemon=True)
        thread.start()
        return thread
