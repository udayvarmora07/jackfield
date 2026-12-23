"""``sneck.errors`` stays a leaf module, so it cannot cause an import cycle."""

from __future__ import annotations

import isolate_home  # noqa: F401  (first: a throwaway home folder)
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class LeafImportTests(unittest.TestCase):
    def test_importing_errors_does_not_import_store(self) -> None:
        code = (
            "import sys\n"
            f"sys.path.insert(0, {str(ROOT)!r})\n"
            "import sneck.errors\n"
            "print('store' if 'sneck.store' in sys.modules else 'clean')\n"
        )
        result = subprocess.run(
            [sys.executable, "-I", "-c", code],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "clean", result.stderr)


if __name__ == "__main__":
    unittest.main()
