"""What some tests need from the operating system.

Sneck changes a project's settings files only where it can pin each folder while
it writes. Windows cannot do that, so Sneck refuses there and says why. A test
that has to change those files is skipped on Windows; the refusal itself is
tested on every system by ``writes_supported`` patched to ``False``.

The condition is the operating system, not ``native_profiles.writes_supported``:
a fault that switched writing off on Linux or macOS must fail, not skip.
"""

import os
import unittest

needs_project_writes = unittest.skipUnless(
    os.name == "posix", "Sneck does not change project settings on Windows")
