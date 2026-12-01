"""Keep the test run out of the real ~/.navitok (1.0.4).

Imported by every test module. It points NAVITOK_HOME at a temporary folder
for the whole process, so hook error logging (scripts/errlog.py) and anything
started as a subprocess never write to, or read from, the user's real
~/.navitok/errors.log. The folder is removed when the run ends.
"""

import atexit
import os
import shutil
import tempfile

if "NAVITOK_TEST_HOME" not in os.environ:
    _home = tempfile.mkdtemp(prefix="navitok-home-")
    os.environ["NAVITOK_TEST_HOME"] = _home
    os.environ["NAVITOK_HOME"] = _home
    atexit.register(shutil.rmtree, _home, True)


def reset():
    """Empty the test home (call in setUp where a test counts log lines)."""
    home = os.environ["NAVITOK_HOME"]
    for name in os.listdir(home):
        path = os.path.join(home, name)
        if os.path.isdir(path):
            shutil.rmtree(path, True)
        else:
            os.remove(path)
