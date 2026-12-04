"""Run the pinned OpenCode study fixture through an isolated relay."""

import argparse
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import socket
import stat
import subprocess
import sys
import tempfile
import time

from . import opencode_frames, opencode_probe, opencode_wire, run as fidelity
from .opencode_capture import CaptureBudget, MAX_REQUEST_BYTES
from .opencode_evidence import listing_fingerprint
from .opencode_relay import CASE_SECONDS

_REPO = Path(__file__).resolve().parents[2]
_BWRAP = '/usr/bin/bwrap'
_SUMMARY_BYTES = 8192


def _sandbox(binary, root, fd, model):
    return [
        _BWRAP, '--unshare-user', '--disable-userns', '--unshare-pid',
        '--unshare-net', '--unshare-ipc', '--die-with-parent', '--clearenv',
        '--proc', '/proc', '--dev', '/dev', '--tmpfs', '/tmp',
        '--ro-bind', '/usr/bin', '/usr/bin', '--ro-bind', '/usr/lib', '/usr/lib',
        '--ro-bind-try', '/lib', '/lib', '--ro-bind-try', '/lib64', '/lib64',
        '--ro-bind', str(_REPO / 'skillsmgr'), '/repo/skillsmgr',
        '--ro-bind', str(_REPO / 'tools/ai_fidelity'), '/repo/tools/ai_fidelity',
        '--ro-bind', str(binary), '/opencode', '--bind', str(root), '/case',
        '--chdir', '/case', '/usr/bin/python3', '-I', '-B', '-c',
        'import sys; sys.path.insert(0, "/repo"); from tools.ai_fidelity.opencode_relay import main; sys.exit(main())',
        '--fd', str(fd), '--binary', '/opencode', '--root', '/case', '--model', model,
    ]


def _decode(payload):
    try:
        return json.loads(payload, object_pairs_hook=opencode_wire._object,
                          parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
    except (ValueError, UnicodeError, RecursionError):
        raise fidelity.FidelityError('invalid relay data') from None


def _summary(payload, names):
    value = _decode(payload)
    if (not isinstance(value, dict) or set(value) != {'terminal', 'completed_skills'}
            or value['terminal'] not in ('stop', 'incomplete')
            or not isinstance(value['completed_skills'], list)
            or any(not isinstance(name, str) or name not in names for name in value['completed_skills'])):
        raise fidelity.FidelityError('invalid relay summary')
    return value


def _drive(channel, exchange, deadline, names):
    allowed = {b'Q': MAX_REQUEST_BYTES, b'E': 0, b'F': _SUMMARY_BYTES}
    requests = 0
    while True:
        frame = opencode_frames.read_frame(channel, allowed=allowed, deadline=deadline)
        if frame is None or frame[0] == b'E':
            raise fidelity.FidelityError('isolated OpenCode case did not complete')
        tag, payload = frame
        if tag == b'F':
            if not requests:
                raise fidelity.FidelityError('isolated OpenCode case made no requests')
            result = _summary(payload, names)
            if opencode_frames.read_frame(channel, allowed={}, deadline=deadline) is not None:
                raise fidelity.FidelityError('unexpected data after relay summary')
            return result
        requests += 1
        try:
            if requests > opencode_probe.MAX_REQUESTS:
                raise ValueError
            request = _decode(payload)
            if not isinstance(request, dict):
                raise ValueError
            response = exchange(request)
            if not isinstance(response, bytes) or not 0 < len(response) <= opencode_wire.MAX_RESPONSE_BYTES:
                raise ValueError
        except (ValueError, OSError, TypeError, RecursionError):
            opencode_frames.write_frame(channel, b'E', b'', deadline=deadline)
            raise fidelity.FidelityError('isolated OpenCode request was refused') from None
        opencode_frames.write_frame(channel, b'R', response, deadline=deadline)


def run_isolated_case(binary, root, case, *, model, exchange):
    """Run one pinned fixture. Only the host callback can send upstream."""
    try:
        binary, root = Path(binary).resolve(strict=True), Path(root).resolve(strict=True)
        if (not binary.is_file() or not root.is_dir() or any(root.iterdir())
                or stat.S_IMODE(root.stat().st_mode) != 0o700 or not callable(exchange)):
            raise fidelity.FidelityError('relay needs a trusted binary and an empty private case directory')
        payload = json.dumps({'prompt': case.prompt, 'skills': [asdict(skill) for skill in case.skills]},
                             allow_nan=False).encode('utf-8')
        if len(payload) > fidelity.MAX_INPUT_BYTES:
            raise fidelity.FidelityError('isolated OpenCode fixture is too large')
        host, child = socket.socketpair(socket.AF_UNIX)
        with host, child, tempfile.TemporaryFile(dir=root) as settings:
            settings.write(payload)
            settings.seek(0)
            deadline = time.monotonic() + CASE_SECONDS + 5
            with subprocess.Popen(_sandbox(binary, root, child.fileno(), model), stdin=settings,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                  env={}, pass_fds=(child.fileno(),), start_new_session=True) as process:
                child.close()
                try:
                    result = _drive(host, exchange, deadline, {skill.name for skill in case.skills})
                    if process.wait(timeout=max(0, deadline - time.monotonic())) != 0:
                        raise fidelity.FidelityError('isolated OpenCode process failed')
                    return result
                finally:
                    fidelity.stop_process(process)
    except (OSError, TypeError, UnicodeError, subprocess.SubprocessError, RecursionError):
        raise fidelity.FidelityError('could not run the isolated OpenCode fixture') from None


def scripted_replay(binary, root):
    """Exercise every retained fixture case through the relay without a live provider."""
    joined, skills, meta = opencode_probe._load_replay(opencode_probe._STUDY)
    budget = CaptureBudget(opencode_probe.MODEL, output_tokens=opencode_probe.FIXTURE_OUTPUT_TOKENS)
    listing_hash = listing_fingerprint([{'name': s.name, 'description': s.description} for s in skills])
    rows = []
    for index, entry in enumerate(joined, 1):
        case = opencode_probe.Case(entry['text'], entry['expected'], skills)
        case_key = f'case-{index:02d}'
        prompt_hash = hashlib.sha256(case.prompt.encode()).hexdigest()

        def respond(payload):
            delta, status, _ = opencode_probe._delta(json.loads(payload), case)
            return opencode_probe._fixture_response(delta, status, opencode_probe._fixture_input_tokens(payload))

        def exchange(request):
            return budget.exchange(case_key, request, prompt_sha256=prompt_hash,
                                   listing_sha256=listing_hash, estimate_input=opencode_probe._fixture_input_tokens,
                                   send=respond)

        with tempfile.TemporaryDirectory(prefix=f'{case_key}-', dir=root) as directory:
            stream = run_isolated_case(binary, Path(directory), case, model=opencode_probe.MODEL, exchange=exchange)
        if stream != {'terminal': 'stop', 'completed_skills': [case.choice] if case.choice else []}:
            raise fidelity.FidelityError('scripted case did not reproduce the expected outcome')
        rows.append({'prompt_sha256': prompt_hash, 'scripted_choice': case.choice, 'stream': stream,
                     'requests': budget.records(case_key)})
    return {'kind': 'offline-opencode-isolated-replay', 'source': 'loopback-stub',
            'usage_source': 'scripted', 'opencode': opencode_probe.VERSION,
            'listing_sha256': meta['listing_sha256'], 'cases': rows}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--opencode', type=Path, required=True, help='path to trusted OpenCode 2.3.2')
    args = parser.parse_args(argv)
    try:
        with tempfile.TemporaryDirectory(prefix='opencode-isolated-') as temporary:
            report = scripted_replay(args.opencode, Path(temporary))
    except (ValueError, OSError):
        print('isolated OpenCode replay failed', file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == '__main__':
    sys.exit(main())
