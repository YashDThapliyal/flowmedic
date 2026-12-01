#!/usr/bin/env bash
# Fetch the CirFix benchmark (Ahmad, Huang, Weimer, ASPLOS 2022; MIT license) at a pinned commit.
# Only the sources the conversion needs are checked out (Verilog, oracles, compile commands,
# repair.conf, LICENSE), not the VCS build products, into external/cirfix/src (gitignored).
#   scripts/fetch_cirfix.sh            # then: python -m flowmedic.cirfix   (or just: make cirfix)
set -euo pipefail
cd "$(dirname "$0")/.."
REPO=https://github.com/hammad-a/verilog_repair
COMMIT=8219cd0405fbd024c406703fa1b969abefaba81a
DEST=external/cirfix/src
if [ -f "$DEST/.fetched-$COMMIT" ]; then echo "CirFix $COMMIT already in $DEST"; exit 0; fi
rm -rf "$DEST"
git clone -q --filter=blob:none --no-checkout "$REPO" "$DEST"
git -C "$DEST" sparse-checkout init --no-cone
git -C "$DEST" sparse-checkout set '/LICENSE' '/README.md' '/prototype/repair.conf' \
    '/benchmarks/**/*.v' '/benchmarks/**/*.vh' '/benchmarks/**/oracle*.txt' '/benchmarks/**/vcs_sim_command*'
git -C "$DEST" checkout -q "$COMMIT"
touch "$DEST/.fetched-$COMMIT"
echo "CirFix $COMMIT -> $DEST ($(du -sh "$DEST" | cut -f1))"
