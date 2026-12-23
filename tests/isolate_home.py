"""What every test run needs before it touches Sneck.

Every test module imports this before anything else. The default data folder is
under the home folder, and Sneck moves a library from an earlier release there on
first use, so the home folder of a run is an empty temporary one. A filtered
discovery (``discover -s tests -p PATTERN``) imports only the modules that
match, which is why one shared setup module is not enough.

A child process that imports a test module again (``multiprocessing``) keeps the
environment its parent gave it.

The checkout is also not a project. Project scopes are read from the working
directory, and the suite runs from the repository root, so skills a maintainer
installed there for their own agents would leak into "all scopes" expectations.
While the working directory is the checkout, ``scopes.working_directory()``
answers an empty folder instead. A test that changes directory, or patches it
itself, is unaffected.
"""

from __future__ import annotations

import atexit
import os
import shutil
import sys
import tempfile
from pathlib import Path

MARKER = "SNECK_SUITE_HOME"

if MARKER not in os.environ:
    for _name in ("SNECK_DATA", "SKILLS_MANAGER_DATA", "XDG_DATA_HOME"):
        os.environ.pop(_name, None)
    _home = os.path.realpath(tempfile.mkdtemp(prefix="sneck-suite-home-"))
    atexit.register(shutil.rmtree, _home, True)
    os.environ["HOME"] = os.environ["USERPROFILE"] = os.environ[MARKER] = _home

CHECKOUT = os.path.realpath(Path(__file__).resolve().parent.parent)
if CHECKOUT not in sys.path:  # a run started inside ``tests``
    sys.path.append(CHECKOUT)

from sneck import scopes as _scopes  # noqa: E402  (after the env reset)

EMPTY_PROJECT = Path(tempfile.mkdtemp(prefix="sneck-suite-project-")).resolve()
atexit.register(shutil.rmtree, EMPTY_PROJECT, True)
_original_cwd = _scopes.working_directory


def _same_folder(a, b) -> bool:
    return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


def _cwd_outside_the_checkout() -> Path:
    here = _original_cwd()
    if _same_folder(here, CHECKOUT):
        return EMPTY_PROJECT
    return here


_scopes.working_directory = _cwd_outside_the_checkout
