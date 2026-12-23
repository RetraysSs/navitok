"""Guard for tests/_isolate.py: every test module must keep the run out of
the real ~/.navitok. Runs the same way locally and in CI."""

import os
import re
import tempfile
import unittest
from pathlib import Path

import _isolate  # noqa: F401  (sets NAVITOK_HOME for this process)

TESTS = Path(__file__).resolve().parent
IMPORT = re.compile(r"^import _isolate\b", re.MULTILINE)


class IsolationTest(unittest.TestCase):
    def test_every_test_module_imports_isolate(self):
        missing = [p.name for p in sorted(TESTS.glob("test_*.py"))
                   if not IMPORT.search(p.read_text(encoding="utf-8"))]
        self.assertEqual(missing, [], "add `import _isolate` to these test modules")

    def test_home_and_navitok_home_are_temp_folders(self):
        temp = str(Path(tempfile.gettempdir()).resolve())
        for home in (os.environ["NAVITOK_HOME"], os.environ["HOME"], os.path.expanduser("~")):
            self.assertTrue(str(Path(home).resolve()).startswith(temp), home)
            self.assertTrue(Path(home).is_dir(), home)


if __name__ == "__main__":
    unittest.main()
