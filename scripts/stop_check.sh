#!/usr/bin/env bash
# Stop hook: before Claude ends a turn, make sure the test suite still passes.
# Exit 2 sends Claude back to work with the reason on stderr.
cd "$CLAUDE_PROJECT_DIR" 2>/dev/null || cd "$(dirname "$0")/.." || exit 0
# Nothing to enforce until phase 1 has created a test target.
if [ ! -f Makefile ] || ! grep -q '^test:' Makefile; then
  exit 0
fi
if ! make test >/tmp/flowmedic_stop.log 2>&1; then
  echo "make test is failing. Fix it (do not delete or weaken tests) before stopping. Last output:" >&2
  tail -40 /tmp/flowmedic_stop.log >&2
  exit 2
fi
exit 0
