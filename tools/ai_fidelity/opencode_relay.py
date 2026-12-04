"""Private-namespace, authenticated loopback relay for one synthetic case."""

import argparse
import ctypes
import hmac
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import re
import secrets
import select
import socket
import subprocess
import sys
import threading
import time

from . import opencode_frames, opencode_wire
from .opencode_capture import MAX_REQUEST_BYTES
from .opencode_evidence import observe_stream
from .opencode_probe import Case, Skill, VERSION, require_loopback_namespace, write_fixture
from .run import FidelityError, MAX_INPUT_BYTES, drain_process, case_key

CASE_SECONDS = 60
_MODEL = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._:/-]{0,255}$')


def _remaining(deadline):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise ValueError('deadline')
    return remaining


def _input(fd, deadline):
    data = bytearray()
    while True:
        if not select.select([fd], [], [], _remaining(deadline))[0]:
            raise ValueError('deadline')
        chunk = os.read(fd, min(65536, MAX_INPUT_BYTES + 1 - len(data)))
        if not chunk:
            break
        data.extend(chunk)
        if len(data) > MAX_INPUT_BYTES:
            raise ValueError('input')
    return json.loads(data, parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))


def _case(value):
    if not isinstance(value, dict) or set(value) != {'prompt', 'skills'}:
        raise ValueError('fixture')
    case_key({'text': value['prompt'], 'expected': None})
    rows = value['skills']
    if not isinstance(rows, list) or not 1 <= len(rows) <= 600:
        raise ValueError('fixture')
    skills = []
    for row in rows:
        if not isinstance(row, dict) or set(row) != {'name', 'description', 'body'}:
            raise ValueError('fixture')
        name, description, body = row['name'], row['description'], row['body']
        if not isinstance(name, str):
            raise ValueError('fixture')
        case_key({'text': body, 'expected': name})
        if (not isinstance(description, str) or not 1 <= len(description) <= 1024
                or '<' in description or '\n' in description or '\r' in description):
            raise ValueError('fixture')
        description.encode('utf-8')
        skills.append(Skill(name, description, body))
    if len({row.name for row in skills}) != len(skills):
        raise ValueError('fixture')
    return Case(value['prompt'], None, tuple(skills))


def _protect_process():
    # Linux PR_SET_DUMPABLE protects the relay descriptors from its CLI child.
    if ctypes.CDLL(None).prctl(4, 0, 0, 0, 0) != 0:
        raise ValueError('process protection')


class RelayServer(HTTPServer):
    def handle_error(self, _request, _client_address):
        self.failed = True


class RelayHandler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def setup(self):
        self.request.settimeout(max(0.001, self.server.deadline - time.monotonic()))
        super().setup()

    def log_message(self, *_args):
        pass

    def _reject(self):
        self.close_connection = True
        self.send_response(400)
        self.send_header('Content-Length', '0')
        self.end_headers()

    def do_POST(self):
        try:
            server = self.server
            auth = self.headers.get_all('Authorization', [])
            lengths = self.headers.get_all('Content-Length', [])
            if (self.path != '/v1/chat/completions' or len(auth) != 1
                    or not hmac.compare_digest(auth[0], 'Bearer ' + server.token)
                    or self.headers.get_all('Transfer-Encoding', []) or len(lengths) != 1
                    or not re.fullmatch(r'[0-9]+', lengths[0])):
                raise ValueError('request')
            length = int(lengths[0])
            if not 0 < length <= MAX_REQUEST_BYTES:
                raise ValueError('request')
            self.request.settimeout(_remaining(server.deadline))
            raw = self.rfile.read(length)
            request = json.loads(raw, parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
            if len(raw) != length or not isinstance(request, dict) or request.get('model') != server.model:
                raise ValueError('request')
            opencode_frames.write_frame(server.channel, b'Q', raw, deadline=server.deadline)
            reply = opencode_frames.read_frame(server.channel, allowed={b'R': opencode_wire.MAX_RESPONSE_BYTES, b'E': 0}, deadline=server.deadline)
            if reply is None or reply[0] != b'R':
                raise ValueError('reply')
            response = reply[1]
            self.close_connection = True
            self.send_response(200)
            self.send_header('Content-Type', 'text/event-stream')
            self.send_header('Content-Length', str(len(response)))
            self.end_headers()
            self.wfile.write(response)
        except (OSError, ValueError, TypeError, UnicodeError, RecursionError, FidelityError):
            self.server.failed = True
            try:
                self._reject()
            except OSError:
                pass


def _run(binary, args, project, env, deadline):
    process = subprocess.Popen([str(binary), *args], cwd=project, env=env, close_fds=True,
                               stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        raw, error = drain_process(process, _remaining(deadline))
        if error or process.returncode:
            raise ValueError('process')
        return raw
    finally:
        if process.poll() is None:
            process.kill()
        process.wait()


def relay(channel, binary, root, model, case, deadline):
    require_loopback_namespace()
    _protect_process()
    home, project = root / 'home', root / 'project'
    home.mkdir(mode=0o700)
    project.mkdir(mode=0o700)
    token = secrets.token_urlsafe(32)
    env = {'PATH': '/usr/bin:/bin', 'HOME': str(home), 'XDG_CONFIG_HOME': str(home / '.config'),
           'XDG_DATA_HOME': str(home / '.local/share'), 'XDG_CACHE_HOME': str(home / '.cache'),
           'XDG_STATE_HOME': str(home / '.local/state'), 'FIXTURE_API_KEY': token}
    with RelayServer(('127.0.0.1', 0), RelayHandler) as server:
        server.channel, server.deadline, server.token, server.model, server.failed = channel, deadline, token, model, False
        write_fixture(project, f'http://127.0.0.1:{server.server_port}/v1', case)
        config_path = project / 'opencode.json'
        config = json.loads(config_path.read_text(encoding='utf-8'))
        config['providers']['fixture']['models'] = {model: {'name': 'Fixture model'}}
        config_path.write_text(json.dumps(config), encoding='utf-8')
        if _run(binary, ['--version'], project, env, deadline).decode().strip() != VERSION:
            raise ValueError('version')
        thread = threading.Thread(target=server.serve_forever, kwargs={'poll_interval': 0.05}, daemon=True)
        thread.start()
        try:
            raw = _run(binary, ['run', '--standalone', '--format', 'json', '--model', f'fixture/{model}', '--', case.prompt], project, env, deadline)
        finally:
            server.shutdown()
            thread.join(timeout=max(0, deadline - time.monotonic()))
        if thread.is_alive() or server.failed:
            raise ValueError('relay')
    return observe_stream(raw)


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--fd', type=int, required=True)
    parser.add_argument('--binary', type=Path, required=True)
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--model', required=True)
    args = parser.parse_args(argv)
    deadline = time.monotonic() + CASE_SECONDS
    channel = None
    try:
        channel = socket.socket(fileno=args.fd)
        if channel.family != socket.AF_UNIX or not args.binary.is_absolute() or not args.root.is_absolute() or not _MODEL.fullmatch(args.model):
            raise ValueError('arguments')
        case = _case(_input(sys.stdin.fileno(), deadline))
        summary = relay(channel, args.binary, args.root, args.model, case, deadline)
        opencode_frames.write_frame(channel, b'F', json.dumps(summary, separators=(',', ':')).encode(), deadline=deadline)
        return 0
    except (OSError, ValueError, TypeError, UnicodeError, RecursionError, FidelityError, subprocess.SubprocessError):
        if channel is not None:
            try:
                opencode_frames.write_frame(channel, b'E', b'', deadline=deadline)
            except (OSError, ValueError, TimeoutError, FidelityError):
                pass
        return 1
    finally:
        if channel is not None:
            channel.close()


if __name__ == '__main__':
    sys.exit(main())
