#!/usr/bin/env bash
# The recorded runs the UI demo, compare view and showcase replay. runs/ is gitignored, so a fresh
# clone gets them from traces/ui_runs.tar.gz.
#   scripts/ui_runs.sh pack     # maintainer: refresh the bundle from runs/
#   scripts/ui_runs.sh unpack   # extract into runs/ (skips runs that already exist)
set -euo pipefail
cd "$(dirname "$0")/.."
BUNDLE=traces/ui_runs.tar.gz
RUNS=(
  rv32_soc_bug_014-20261124-074806-c1a2   # demo-hard replay: graph, waveform, review gate
  rv32_soc_bug_014-20261124-071722-ec4d   # compare: one-shot, whole design
  rv32_soc_bug_014-20261124-072100-543f   # compare: one-shot, 24k-token context
  rv32_soc_bug_014-20261124-072531-6771   # compare: agent
  pwm_bug_401-20261124-140018-0527        # correct escalation (showcase)
  stopwatch_bug_108-20261124-044603-2bbf  # demo replay
  counter_bug_101-20261124-044632-42d5    # demo-fail replay
  alu_bug_401-20261124-073805-bd48        # false fix caught by the hidden suite (false-fix view)
)
case "${1:-}" in
  pack)
    tar -czf "$BUNDLE" --exclude='*/probe' --exclude='*/ui_base' --exclude='*/logs/hidden*.log' -C runs "${RUNS[@]}"
    du -h "$BUNDLE" ;;
  unpack)
    mkdir -p runs
    missing=()
    for r in "${RUNS[@]}"; do [ -d "runs/$r" ] || missing+=("$r"); done
    if [ ${#missing[@]} -gt 0 ]; then
      tar -xzf "$BUNDLE" -C runs "${missing[@]}"
      echo "unpacked ${#missing[@]} recorded runs into runs/"
    fi ;;
  *) echo "usage: $0 pack|unpack" >&2; exit 2 ;;
esac
