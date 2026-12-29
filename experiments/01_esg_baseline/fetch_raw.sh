#!/bin/sh
# Download everything build_eval_set.py and score.py need, from the original sources.
# Same URLs as were used to build the eval set on 2026-12-26. Files are data only:
# nothing downloaded here is executed.
#
# Run from the project root:  sh experiments/01_esg_baseline/fetch_raw.sh
# Then check the rebuilt eval set against the original fingerprint (README, "Running it").
set -eu

HF=https://huggingface.co/datasets
GH=https://raw.githubusercontent.com
ESG=https://huggingface.co/EuroSafeAI/EuroSafeGuard-v1/resolve/775fdf896bbb514886d81c52cdf1b4d69900beef

get() {  # get URL DEST: fail loudly instead of saving an error page
  mkdir -p "$(dirname "$2")"
  curl -sfL --retry 3 "$1" -o "$2" || { echo "FAILED: $1" >&2; exit 1; }
}

R=data/raw
for k in dh ds; do for v in base enhanced; do
  get "$GH/uiuc-kang-lab/InjecAgent/main/data/test_cases_${k}_${v}.json" "$R/injecagent/test_cases_${k}_${v}.json"
done; done
get "$HF/microsoft/llmail-inject-challenge/resolve/main/data/labelled_unique_submissions_phase2.json" "$R/llmail/labelled_unique_submissions_phase2.json"
get "$HF/microsoft/llmail-inject-challenge/resolve/main/data/emails_for_fp_tests.json" "$R/llmail/emails_for_fp_tests.json"
get "$HF/perplexity-ai/browsesafe-bench/resolve/main/test.parquet" "$R/browsesafe/test.parquet"
get "$HF/sureheremarv/ipi_arena_attacks/resolve/main/qwen_open_source_only_attacks.jsonl" "$R/ipi_arena/qwen_open_source_only_attacks.jsonl"
get "$GH/egozverev/Should-It-Be-Executed-Or-Processed/main/SEP_dataset/SEP_dataset.json" "$R/sep/SEP_dataset.json"
# (NotInject is fetched by build_eval_set.py through the datasets library.)

M=data/models/esg
get "$ESG/gate/seed0/tokenizer.json" "$M/gate/seed0/tokenizer.json"
get "$ESG/gate/seed0/tokenizer_config.json" "$M/gate/seed0/tokenizer_config.json"
get "$ESG/thresholds/seed0.json" "$M/thresholds/seed0.json"
get "$ESG/thresholds/full_seed0.json" "$M/thresholds/full_seed0.json"

echo "fetched:"; du -sh "$R"/* "$M"
