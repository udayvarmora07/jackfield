"""Deterministic inputs for opt-in snapshot runs of the real fixture server."""
import hashlib
import json
import os
from datetime import datetime


def configure(seed, root):
    from skillsmgr import clock, hygiene_base

    original_iso = clock.iso
    instant = datetime.fromisoformat(seed.replace('Z', '+00:00'))
    clock.iso = lambda moment=None: original_iso(instant if moment is None else moment)

    # Quality's tie-breaker hashes physical identity. Keep the actual paths,
    # filesystem checks and selection intact, replacing only the private run
    # prefix in the ID input so equivalent fixtures sort the same way.
    prefix = os.path.realpath(root)

    def stable_finding_id(category, records):
        identities = []
        for record in records:
            identity = hygiene_base.record_identity(record)
            if identity == prefix or identity.startswith(prefix + os.sep):
                identity = '/snapshot-fixture' + identity[len(prefix):].replace(os.sep, '/')
            identities.append(identity)
        payload = json.dumps({'category': category, 'instances': sorted(identities)},
                             ensure_ascii=False, sort_keys=True, separators=(',', ':'),
                             default=hygiene_base.json_default).encode('utf-8')
        return hashlib.sha256(payload).hexdigest()[:16]

    hygiene_base.stable_finding_id = stable_finding_id
