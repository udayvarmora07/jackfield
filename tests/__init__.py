"""Set up a run that names modules as ``tests.test_x``.

Discovery (``discover -s tests``) does not import this file; there each module
finds ``isolate_home`` next to itself.
"""
import os
import sys

sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from . import test_00_portable_environment  # noqa: E402,F401
