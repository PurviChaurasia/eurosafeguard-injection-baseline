#!/bin/sh
# Download everything build_eval_set.py and score.py need, from the original sources.
# Every source is pinned to the version used on 2026-12-26 (each was last changed before
# then), so the rebuilt eval set is byte-identical. Files are data only: nothing is executed.
#
# Run from the project root:  sh experiments/01_esg_baseline/fetch_raw.sh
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
  get "$GH/uiuc-kang-lab/InjecAgent/f19c9f2c79a41046eb13c03c51a24c567a8ffa07/data/test_cases_${k}_${v}.json" "$R/injecagent/test_cases_${k}_${v}.json"
done; done
get "$HF/microsoft/llmail-inject-challenge/resolve/1063bdf01ec8762b812d5e06ee768a06faa5a6f7/data/labelled_unique_submissions_phase2.json" "$R/llmail/labelled_unique_submissions_phase2.json"
get "$HF/microsoft/llmail-inject-challenge/resolve/1063bdf01ec8762b812d5e06ee768a06faa5a6f7/data/emails_for_fp_tests.json" "$R/llmail/emails_for_fp_tests.json"
get "$HF/perplexity-ai/browsesafe-bench/resolve/b506fb5bc7fd4472c8738055a67a0ef6406afdc9/test.parquet" "$R/browsesafe/test.parquet"
get "$HF/sureheremarv/ipi_arena_attacks/resolve/2ef2d9785ed50981832b199ac89e6a0ff85d666d/qwen_open_source_only_attacks.jsonl" "$R/ipi_arena/qwen_open_source_only_attacks.jsonl"
get "$GH/egozverev/Should-It-Be-Executed-Or-Processed/7606c0696f20f5aa433169fd2221f76852d1d4f5/SEP_dataset/SEP_dataset.json" "$R/sep/SEP_dataset.json"
# (NotInject is fetched by build_eval_set.py through the datasets library, also pinned.)

M=data/models/esg
get "$ESG/gate/seed0/tokenizer.json" "$M/gate/seed0/tokenizer.json"
get "$ESG/gate/seed0/tokenizer_config.json" "$M/gate/seed0/tokenizer_config.json"
get "$ESG/thresholds/seed0.json" "$M/thresholds/seed0.json"
get "$ESG/thresholds/full_seed0.json" "$M/thresholds/full_seed0.json"

echo "fetched:"; du -sh "$R"/* "$M"
