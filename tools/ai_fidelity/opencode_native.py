"""Development-only adapter for an already admitted isolated capture.

The supplied RoutedCapture owns estimation, admission, routing and transport.
This function does not establish that the environment or evidence is authentic.
"""

import hashlib
import tempfile
from pathlib import Path

from skillsmgr.ai_study import OPENROUTER_ENDPOINT_SHA256

from . import opencode_isolated
from .opencode_probe import Case, VERSION, _STUDY, _load_replay
from .opencode_route import RoutedCapture
from .run import FidelityError


def capture_isolated(binary, root, capture):
    """Capture each archived case and trial sequentially, stopping after failure.

    ``root`` must already exist. Each executed trial receives a new private,
    empty directory. The caller constructs the capture with its own estimator.
    Incomplete trials remain in the returned comparator envelope.
    """
    if not isinstance(capture, RoutedCapture):
        raise FidelityError('invalid isolated capture')
    joined, skills, _ = _load_replay(_STUDY)
    if (capture.cases != tuple((row['text'], row['expected']) for row in joined)
            or type(capture.repeats) is not int or not 1 <= capture.repeats <= 5):
        raise FidelityError('invalid isolated capture')
    # A reused capture cannot establish which run admitted its existing rows.
    if any(capture.records(case, trial) for case in range(1, len(joined) + 1)
           for trial in range(1, capture.repeats + 1)):
        raise FidelityError('invalid isolated capture')
    names = {skill.name for skill in skills}
    rows = []
    stopped = False
    for index, row in enumerate(joined, 1):
        for trial in range(1, capture.repeats + 1):
            result = {'terminal': 'incomplete', 'completed_skills': []}
            if not stopped:
                try:
                    with tempfile.TemporaryDirectory(prefix=f'case-{index:02d}-{trial:02d}-', dir=root) as directory:
                        result = opencode_isolated.run_isolated_case(
                            binary, Path(directory), Case(row['text'], row['expected'], skills),
                            model=capture.route.model,
                            exchange=lambda request: capture.exchange(index, trial, request))
                    if (not isinstance(result, dict) or result.get('terminal') not in ('stop', 'incomplete')
                            or not isinstance(result.get('completed_skills'), list)
                            or any(not isinstance(name, str) or name not in names
                                   for name in result['completed_skills'])):
                        raise FidelityError('invalid isolated result')
                except (FidelityError, OSError):
                    result = {'terminal': 'incomplete', 'completed_skills': []}
                if result['terminal'] != 'stop' or not capture.records(index, trial):
                    result = {**result, 'terminal': 'incomplete'}
                    stopped = True
            rows.append({'prompt_sha256': hashlib.sha256(row['text'].encode('utf-8')).hexdigest(),
                         'expected': row['expected'], 'trial': trial,
                         'terminal': result['terminal'], 'completed_skills': result['completed_skills'],
                         'requests': capture.records(index, trial)})
    return {'kind': 'opencode-native-evidence', 'schema': 1, 'source': 'attended',
            'opencode': VERSION, 'model': capture.route.model, 'provider': 'openrouter',
            'endpoint_sha256': OPENROUTER_ENDPOINT_SHA256,
            'openrouter_route': capture.route.provenance(),
            'simulation_sha256': capture.simulation_sha256,
            'prompt_set_sha256': capture.prompt_set_sha256, 'repeats': capture.repeats,
            'limits': capture.limits, 'cases': rows}
