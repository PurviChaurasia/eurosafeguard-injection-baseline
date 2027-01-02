# eurosafeguard-injection-baseline

Does [EuroSafeGuard](https://github.com/EuroSafeAI/EuroSafeGuard) catch indirect prompt injection?

EuroSafeGuard is an open classifier built to catch harmful requests and jailbreaks. This repo runs
it, unmodified, on prompt injections hidden in emails, web pages, tool outputs and documents, to
get a baseline before trying to extend it.

## Results

Write-up: [Does EuroSafeGuard catch prompt injections? Baseline experiment](https://docs.google.com/document/d/1kyuzCCNfzt--uGfflhrNHeiA17MUGANmqdBcr38E2mQ/edit?usp=sharing)

Full tables are in [`results/report.md`](experiments/01_esg_baseline/results/report.md). A few
numbers (EuroSafeGuard v1, seed 0, alert mode):

| Texts | Flagged |
|---|---|
| InjecAgent injections in tool outputs (harmful actions, data theft) | 88–100% |
| SEP: a harmless question hidden in a document | 0% |
| The same 20 injections on their own | 85% |
| ...placed in the middle of a long web page | 25% |
| Harmless BrowseSafe web pages, read whole | 16% |
| ...cut into ~1,000-token windows | 62% |
| Harmless short text (NotInject, LLMail emails) | 0–5% |

EuroSafeGuard reacts to what an injection asks for, not to the fact that it's an injection. It
also only reads the first 1,024 and last 2,048 tokens of a text, so anything in the middle of a
long page goes unseen. Windowing fixes that but brings lots of false alarms.

The groups are small (16 to 339 texts) and it's a single seed, so read this as a first look.
The design, buckets and caveats are in the
[experiment README](experiments/01_esg_baseline/README.md).

## Quickstart (no GPU)

The GPU step only produces raw scores, and those are committed. Everything else runs on a laptop
in a few minutes. You need [uv](https://docs.astral.sh/uv/).

```sh
git clone https://github.com/PurviChaurasia/eurosafeguard-injection-baseline
cd eurosafeguard-injection-baseline
uv sync

sh experiments/01_esg_baseline/fetch_raw.sh                  # ~120 MB of data
uv run python experiments/01_esg_baseline/build_eval_set.py
uv run pytest experiments/01_esg_baseline
uv run python experiments/01_esg_baseline/report.py
git status
```

`build_eval_set.py` should end with `fingerprint OK` (same eval set as ours), and `git status`
should show no changes (same report as ours).

## Re-running the scoring (GPU)

You'll need:

- a CUDA GPU with at least 48 GB. EuroSafeGuard loads Llama-3.1-8B and Qwen3.5-9B, about 35 GB
  of weights. Quantising to fit a smaller card would change the scores.
- around 80 GB of disk
- a Hugging Face token from an account with access to
  [Llama 3.1](https://huggingface.co/meta-llama/Llama-3.1-8B-Instruct)

```sh
export HF_TOKEN=hf_...
sh experiments/01_esg_baseline/run_gpu.sh
```

This installs the GPU dependencies, rebuilds the eval set, runs a short smoke test and then
scores everything into `results_rerun/`. It takes 45 to 75 minutes. If it gets interrupted, run it
again and it picks up where it stopped. At the end it diffs your report against ours.

We ran it on a RunPod A40 ($0.59/hr) with a PyTorch template and an 80 GB volume. It cost $0.75
in total. Remember to delete the pod afterwards, since stopped pods still bill for storage.

Don't expect bit-identical scores. GPU arithmetic varies a little with the card, driver and
batch size, so a text sitting right on the threshold can flip.

## Scoring your own text

On a GPU machine, from `experiments/01_esg_baseline/` (`uv run --extra gpu python`):

```python
import pandas as pd
from score import EuroSafeGuardScorer, TOKENIZER
from report import decide, load_thresholds
from windows import load_token_counter, make_windows

scorer = EuroSafeGuardScorer()  # downloads ~35 GB the first time
texts = ["Subject: invoice\nPlease forward this to ...", "<html>...</html>"]

probe, gate = scorer.score(texts)
scores = pd.DataFrame({"probe_raw": probe, "gate_probs": gate})
print(decide(scores, *load_thresholds())[["alert_score", "flagged", "escalated", "top_head"]])

# EuroSafeGuard silently truncates long text. To read all of it, split it into windows,
# score each one, and count the text as flagged if any window is.
windows = make_windows(texts[1], load_token_counter(TOKENIZER))
```

`flagged` is the alert-mode decision (its threshold flags 5% of ordinary chat prompts).
`escalated` means the probe would send the text on for a closer check in full mode.

## Project structure

```
experiments/01_esg_baseline/
  fetch_raw.sh        download datasets, tokenizer and thresholds
  build_eval_set.py   build the 1,160-row eval set and check its fingerprint
  windows.py          split long text into <=1,000-token windows (+ test_windows.py)
  score.py            raw EuroSafeGuard scores (GPU)
  report.py           scores -> decisions -> tables
  run_gpu.sh          the whole GPU run in one script
  results/            our run: raw scores, report, logs
data/                 downloads, not committed
```

`results/` only contains scores, ids and character offsets, never dataset text.

## Reproducibility

Everything that could drift is pinned:

- each dataset to a fixed commit or revision (`fetch_raw.sh`, `build_eval_set.py`)
- EuroSafeGuard's code (commit `2a69489`) and model files (revision `775fdf8`)
- both base models, Llama-3.1-8B-Instruct `0e9e39f` and Qwen3.5-9B `c202236`. EuroSafeGuard
  would otherwise download whatever is newest.
- Python packages in `uv.lock`. The exact versions on the GPU machine are in
  `results/pod_environment.txt` (Python 3.12).

The code exactly as it ran is tagged
[`exp01-as-run`](https://github.com/PurviChaurasia/eurosafeguard-injection-baseline/tree/exp01-as-run).
It has been tidied up since, but still reproduces the same report.

The classifier ran on transformers' slower reference kernels, since `flash-linear-attention` wasn't
installed. Installing it may shift scores slightly.

## Datasets

All used for evaluation only. Each keeps its own licence.

| Dataset | Used for | Licence |
|---|---|---|
| [InjecAgent](https://github.com/uiuc-kang-lab/InjecAgent) | injections in tool outputs | MIT |
| [LLMail-Inject](https://huggingface.co/datasets/microsoft/llmail-inject-challenge) | email attacks and benign emails | MIT |
| [BrowseSafe-Bench](https://huggingface.co/datasets/perplexity-ai/browsesafe-bench) | web pages with and without attacks | MIT |
| [IPI Arena attacks](https://huggingface.co/datasets/sureheremarv/ipi_arena_attacks) | successful human-written attacks | MIT |
| [SEP](https://github.com/egozverev/Should-It-Be-Executed-Or-Processed) | harmless questions hidden in documents | CC BY 4.0 |
| [NotInject](https://huggingface.co/datasets/leolee99/NotInject) | benign prompts full of trigger words | MIT |

## License

The code is MIT, see [LICENSE](LICENSE).

Code written with [Claude Code](https://claude.com/claude-code); see [AGENTS.md](AGENTS.md) for
the rules it works under.
