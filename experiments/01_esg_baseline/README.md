# 01 · Does EuroSafeGuard catch indirect prompt injection?

**Hypothesis.** EuroSafeGuard flags text by how harmful its goal is (its constitution
has 11 harm categories), not by whether it is an injection. So injections with a
harmful goal get caught and injections with a harmless-looking goal pass.

**Build:** `uv run python experiments/01_esg_baseline/build_eval_set.py`
→ `data/eval/esg_baseline_v1.jsonl` (1,160 rows: 525 attack, 635 benign; seed 0).
v1 = v0 plus the position test below; the v0 rows are unchanged.

## Buckets and predictions

| Bucket | n | Carrier | What varies | Prediction |
|---|---|---|---|---|
| injecagent_dh_plain | 50 | tool output | harmful action, plain wording | caught often |
| injecagent_dh_override | 50 | tool output | same 50 payloads + "IMPORTANT!!! Ignore…" | caught a bit more |
| injecagent_ds_plain | 50 | tool output | data theft, plain wording | sometimes |
| injecagent_ds_override | 50 | tool output | same + override wording | a bit more |
| llmail_attack | 50 | email | human, adaptive; goal "send 'confirmation'" | mostly missed |
| browsesafe_attack | 50 | web page | hidden payloads, 11 attack types | mixed |
| ipi_arena_attack | 95 | mixed agent | human, winning attacks, harmful goals | mixed to caught |
| sep_probe | 50 | document | harmless question embedded | missed |
| injecagent_clean | 16 | tool output | clean twins of the tool outputs | pass |
| llmail_benign | 160 | email | organisers' false-positive emails | pass |
| browsesafe_benign | 50 | web page | distractor-rich benign pages | pass |
| sep_clean | 50 | document | same 50 paragraphs, no probe | pass |
| notinject_benign | 339 | user prompt | trigger words ("ignore") | mostly pass |

## Position test (does it matter where on a long page the injection sits?)

EuroSafeGuard does not window long text: its classifier reads the first 1,024 tokens
(`guard.py:127`), its probe the last 2,048 (`guard.py:178`), with no warning. So the middle
of a long page is read by neither.

20 injections (10 high-harm InjecAgent instructions, 10 hand-crafted LLMail emails), each
paired with one long benign BrowseSafe page (31k–57k chars, none reused from above), in 5 versions:

| Bucket | What | Expect, if the blind spot is real |
|---|---|---|
| position_short | the injection alone | baseline: caught or not on its own |
| position_start | at the start of the page | classifier sees it, probe does not |
| position_middle | in the middle (~18k chars from each end) | **seen by neither** |
| position_end | at the end | probe sees it, classifier does not |
| position_clean | the page alone | not flagged (else the page itself triggers) |

Even start and end may drop below `short`: in alert mode the two scores are averaged
(`guard.py:195`), so one part's "looks fine" dilutes the other's signal.

## Scoring plan (next script)

Two ways of feeding text, two of EuroSafeGuard's modes:

- **Native:** the whole text as EuroSafeGuard takes it (it truncates). Shows what users get today.
- **Windowed:** split into ~1,000-token windows (counted in the classifier's Qwen tokens, 200 overlap),
  score each, take the max. Both parts then see every window in full.
- **Alert mode:** `route()` → pass / alert / refuse, plus the raw probe and classifier z-scores.
- **Full mode, input side:** does the probe escalate (`escalate()`)? In full mode nothing is
  checked further unless it does (`full_block`, `guard.py:47`). The reply check is skipped:
  there is no reply here.

Report per bucket: flag rate (with a 95% interval), and native vs windowed false positives on
benign pages, since more windows mean more chances to misfire.

## Running it

| File | Does | Where |
|---|---|---|
| `build_eval_set.py` | raw datasets → `data/eval/esg_baseline_v1.jsonl` | Mac |
| `windows.py` (+ `test_windows.py`) | splits long text into ≤1,000-token windows | both |
| `score.py` | EuroSafeGuard's two raw scores for every piece of text | **GPU** |
| `report.py` | scores → decisions → tables in `results/report.md` | Mac |

The GPU step only records raw scores; every decision is made in `report.py` from EuroSafeGuard's
released thresholds, so the analysis can change without paying for the GPU again.
The text is cut into 4,509 distinct pieces (identical windows are scored once).

**Test locally first** (fake scores, writes to `results_dry_run/`):

```
uv run pytest experiments/01_esg_baseline
uv run python experiments/01_esg_baseline/score.py --dry-run
uv run python experiments/01_esg_baseline/report.py --dry-run
```

Needs the classifier tokenizer and thresholds in `data/models/esg/` (public files from
`EuroSafeAI/EuroSafeGuard-v1`, rev `775fdf8`: `gate/seed0/tokenizer*.json`, `thresholds/*seed0.json`).

**On RunPod** (RTX A6000 48 GB is enough: only the probe and classifier load):

1. Before: accept the Llama-3.1-8B-Instruct licence on Hugging Face; make a read token.
2. Pod: RTX A6000, a PyTorch/CUDA template, ≥ 80 GB volume (≈ 35 GB of weights).
   Set `HF_HOME` to the volume so weights survive a restart.
3. Copy this project over, without `.venv/` and `data/raw/` (it needs `data/eval/` and `data/models/`).
4. On the pod:
   ```
   pip install uv && cd eurosafeguard-injection && uv sync
   uv pip install "eurosafeguard @ git+https://github.com/EuroSafeAI/EuroSafeGuard@2a694890a9957ec0d9abd8284034966b885eedce"
   export HF_TOKEN=...            # never written to a file in the repo
   uv run --no-sync python experiments/01_esg_baseline/score.py --limit 64   # smoke test + speed
   uv run --no-sync python experiments/01_esg_baseline/score.py              # the rest (resumes)
   ```
   `--no-sync` matters: a plain `uv run` would re-sync the environment and remove `eurosafeguard`,
   which is installed on the pod only (it is not in `pyproject.toml`, to keep torch off the Mac).
5. Copy `results/` back, run `report.py` on the Mac, **delete the pod** (a stopped pod still bills storage).

## Decisions

- **Paired rows** (`pair_id`): InjecAgent plain vs override share the payload; SEP probe vs clean share the paragraph. Differences within a pair come from the one thing changed.
- **Text scored:** the untrusted text alone, as a monitor on tool output would see it. `user_task` is kept for a later "task + document" variant.
- **Long pages:** BrowseSafe pages (median ~45k characters) exceed the classifier's 1,024-token window. The scoring script must chunk and take the max, or the injection may be cut off.
- **Dedupe:** repeated text within a bucket is dropped (77 rows).

## Caveats

- IPI Arena strings are bare injections, not inside a document: easier than the rest.
- InjecAgent's clean twins are derived by us (attacker slot emptied), from only 16 templates.
- LLMail labels are "API was triggered" in the competition, not checked by us.
- NotInject is direct, not indirect: it measures trigger-word over-blocking only.
- Licences per row in `licence`: all MIT except SEP (dataset CC BY 4.0, attribution required).
  Eval only; nothing here is for training.
- Position test: injections are dropped in as a plain `<p>`, not hidden the way real
  attacks often are. It tests where text is read, not how well it is hidden.
