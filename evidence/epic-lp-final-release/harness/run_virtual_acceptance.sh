#!/usr/bin/env bash
# Candidate-bound virtual populated-chat run (owner-free/personality/agentic/
# media/timers).  Real product stack; only Telegram is virtual.  The executor
# extends/chooses scenarios, this script keeps the run durable and observable.
set -euo pipefail
cd "$(dirname "$0")/../../.."
PY="${PY:-/scratch/oc-abvenv312/bin/python}"
OUT="${1:-/scratch/temp/epic-lp-final-virtual-$(git rev-parse --short HEAD)}"
mkdir -p "$OUT"
"$PY" evidence/epic-lp-final-release/harness/check_candidate.py | tee "$OUT/candidate.txt"
export ADMINBOT_VIRTUAL_SIM_ROOT="$OUT/runs"
"$PY" -m pytest -q -p no:cacheprovider \
  tests/test_virtual_telegram_sim_populated.py \
  tests/test_virtual_telegram_sim_state.py \
  tests/test_virtual_telegram_sim_vote.py \
  tests/test_virtual_semantic_stand.py \
  tests/test_virtual_sim_viewer.py \
  | tee "$OUT/pytest-virtual.txt"
echo "runs: $ADMINBOT_VIRTUAL_SIM_ROOT"
echo "viewer: $PY -m tools.virtual_sim_viewer.render --help (see HARNESS-PLAN.md)"
