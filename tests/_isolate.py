"""Keep the test run out of the real home folder (1.0.4, whole home since 1.0.7).

Imported by every test module. It points HOME, USERPROFILE and NAVITOK_HOME at
a temporary folder for the whole process, so nothing here, subprocesses
included, writes to or reads from the user's real ~/.navitok or ~/.claude.
NAVITOK_HOME alone is not enough: it only moves the error log, while
`run.sh start` also refreshes ~/.navitok/plugin_root through $HOME. The folder
is removed when the run ends.
"""

import atexit
import os
import shutil
import tempfile

if "NAVITOK_TEST_HOME" not in os.environ:
    _home = tempfile.mkdtemp(prefix="navitok-home-")
    os.environ["NAVITOK_TEST_HOME"] = os.environ["HOME"] = os.environ["USERPROFILE"] = _home
    os.environ["NAVITOK_HOME"] = os.path.join(_home, ".navitok")
    os.environ.pop("CLAUDE_CONFIG_DIR", None)  # would point at real transcripts
    os.mkdir(os.environ["NAVITOK_HOME"])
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
