#!/bin/sh
# The whole experiment on a GPU machine, from a fresh clone: download, build, test, score, report.
#
# Needs: a CUDA GPU with >= 48 GB (we used a RunPod A40), ~80 GB of disk, and HF_TOKEN set to a
# Hugging Face read token whose account has accepted the Llama 3.1 licence.
# Run from the project root:   sh experiments/01_esg_baseline/run_gpu.sh
#
# About 45 minutes: ~35 GB of weights to download, ~3 min of windowing, ~30 min of scoring.
# Writes to results_rerun/, never to results/ (the 2026-12-28 run), then compares the reports.
# Stopped halfway? Run it again: scoring resumes where it left off.
set -eu
: "${HF_TOKEN:?set HF_TOKEN first (see README)}"
export PYTHONUNBUFFERED=1   # progress appears live, also when run under nohup

E=experiments/01_esg_baseline
OUT=${OUT:-results_rerun}
# Python 3.12 as on the pod. --extra gpu on every call: a plain `uv run` would re-sync the
# environment without the GPU packages and remove EuroSafeGuard.
RUN="uv run --extra gpu --python 3.12"

command -v uv >/dev/null || pip install -q uv
$RUN true                                     # install everything (pinned in uv.lock)
sh $E/fetch_raw.sh                            # datasets + classifier tokenizer + thresholds
$RUN python $E/build_eval_set.py              # should end with "fingerprint OK"
$RUN pytest -q $E                             # windowing checks
$RUN python $E/score.py --out "$OUT" --limit 64   # smoke test: fails fast, shows the speed
$RUN python $E/score.py --out "$OUT"              # everything else
$RUN python $E/report.py --results "$OUT" > /dev/null

if cmp -s "$E/results/report.md" "$E/$OUT/report.md"; then
  echo "Report identical to results/report.md"
else
  echo "Report differs from results/report.md. Small differences are expected (GPU arithmetic, see README):"
  diff "$E/results/report.md" "$E/$OUT/report.md" || true
fi
echo "Done: $E/$OUT/"
