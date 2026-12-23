#!/bin/sh
# Run a navitok hook with the first working Python 3.10+.
# On Windows, `python3` may be a Microsoft Store alias that does not run, so
# each candidate is probed. Always exits 0: a hook must never break a session.
#
#   run.sh start            session recorder and calibration refresh (silent),
#                           then the handoff summary:
#                           its stdout goes to Claude's context, empty unless
#                           .navitok/HANDOFF.md exists
#   run.sh stop|end         session recorder, fully silent (stop: Stop, and
#                           StopFailure when an API error ends the response)
#   run.sh prompt           schedule engine (UserPromptSubmit): its stdout is the
#                           Tier-1 line for Claude, usually empty

# Anything else is ignored, e.g. `trim` (the hook removed in 1.0.8) from a
# session that was already open.
case "$1" in start|stop|end|prompt) ;; *) exit 0 ;; esac

# UTF-8 mode for every Python started here (1.0.3). The scripts already decode
# stdin and files as UTF-8; this also covers anything that would otherwise use
# the Windows ANSI code page (e.g. cp1254), such as a future bare open().
export PYTHONUTF8=1

dir="$(dirname "$0")/../scripts"
for py in python3 python; do
  if "$py" -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" </dev/null >/dev/null 2>&1; then
    if [ "$1" = "prompt" ]; then
      "$py" "$dir/schedule.py" hook 2>/dev/null
    elif [ "$1" = "start" ]; then
      # All three scripts need the same hook JSON, so read stdin once.
      payload="$(cat)"
      printf '%s' "$payload" | "$py" "$dir/hook_session.py" start >/dev/null 2>&1
      printf '%s' "$payload" | "$py" "$dir/calibrate.py" hook >/dev/null 2>&1
      printf '%s' "$payload" | "$py" "$dir/handoff.py" hook 2>/dev/null
      # Stable statusline launcher (1.0.2): keep its plugin root current, and say
      # once when the setting still points at another version's folder.
      if [ -f "$HOME/.navitok/navitok-statusline.py" ] || [ -n "$CLAUDE_PLUGIN_DATA" ]; then
        "$py" "$dir/statusline.py" refresh </dev/null 2>/dev/null
      fi
    else
      "$py" "$dir/hook_session.py" "$@" >/dev/null 2>&1
    fi
    exit 0
  fi
done
exit 0
