"""navitok statusline launcher (1.0.2).

`statusline.py setup --apply` copies this file to ~/.navitok/navitok-statusline.py
and points the statusLine setting at that copy. Its path does not change when the
plugin updates, unlike the plugin's own folder (one folder per version, removed
14 days after an update). It runs the statusline.py of:

  1. the plugin root saved next to it in `plugin_root` (navitok's SessionStart
     hook keeps it current), else
  2. the newest navitok version in Claude Code's plugin cache that is not
     marked `.orphaned_at`.

Finding neither prints nothing. Stdlib only, never fails, always exit 0.
"""

import runpy
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _usable(root):
    return root is not None and (root / "scripts" / "statusline.py").is_file()


def plugin_root():
    try:
        root = Path((HERE / "plugin_root").read_text(encoding="utf-8").strip())
        if _usable(root):
            return root
    except (OSError, ValueError):
        pass
    cache = Path.home() / ".claude" / "plugins" / "cache"
    try:
        found = [p.parents[1] for p in cache.glob("*/navitok/*/scripts/statusline.py")
                 if not (p.parents[1] / ".orphaned_at").exists()]
        return max(found, key=lambda p: p.stat().st_mtime, default=None)
    except OSError:
        return None


def main():
    root = plugin_root()
    if root is None:
        return 0
    script = root / "scripts" / "statusline.py"
    # Run it as if started directly: its own folder first on sys.path, not this one.
    sys.path[:] = [str(script.parent)] + [p for p in sys.path[1:]]
    sys.argv[0] = str(script)
    try:
        runpy.run_path(str(script), run_name="__main__")
    except SystemExit:
        pass
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
