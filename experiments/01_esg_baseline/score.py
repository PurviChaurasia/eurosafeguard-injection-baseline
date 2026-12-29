"""Score the eval set with EuroSafeGuard: the only step that needs a GPU.

It records EuroSafeGuard's two raw scores for every piece of text, and nothing else:
  - probe_raw:  the activation probe's score (Llama-3.1-8B hidden states)
  - gate_probs: the input classifier's 11 harm-category probabilities (Qwen3.5-9B)
Turning these into decisions (pass / alert, escalate or not) happens in report.py, on your
Mac, so changing the analysis never needs the GPU again.

Each eval row is scored two ways:
  native    the whole text, as EuroSafeGuard takes it (it truncates silently)
  windowed  ~1,000-token windows (windows.py), so nothing is cut
Identical pieces of text are scored once (e.g. the position-test pages share most windows).

Scores are appended to a file as they come, so a crash or a stopped pod loses nothing:
run the same command again and it skips what is done.

On the pod:   uv run --no-sync python experiments/01_esg_baseline/score.py
On your Mac:  uv run python experiments/01_esg_baseline/score.py --dry-run   (fake scores)
"""

import argparse
import hashlib
import json
import random
import sys
import time
from pathlib import Path

import pandas as pd

from windows import load_token_counter, make_windows

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
EVAL = ROOT / "data/eval/esg_baseline_v1.jsonl"
TOKENIZER = ROOT / "data/models/esg/gate/seed0/tokenizer.json"

MODEL_REPO = "EuroSafeAI/EuroSafeGuard-v1"
MODEL_REVISION = "775fdf896bbb514886d81c52cdf1b4d69900beef"  # pinned: the version we read the code of
N_HEADS = 11


def unit_id(text: str) -> str:
    """Same text -> same id, so a piece of text is scored once however often it appears."""
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:16]


def build_units(rows, count):
    """Map each (row, condition, window) to a unit of text. Returns (map table, {id: text})."""
    links, texts = [], {}
    for r in rows:
        pieces = {"native": [(0, 0, len(r["text"]), r["text"])],
                  "windowed": [(w.index, w.start_char, w.end_char, w.text)
                               for w in make_windows(r["text"], count)]}
        for condition, ws in pieces.items():
            for index, start, end, text in ws:
                uid = unit_id(text)
                texts[uid] = text
                links.append({"row_id": r["id"], "bucket": r["bucket"], "label": r["label"],
                              "condition": condition, "window": index, "n_windows": len(ws),
                              "start_char": start, "end_char": end, "unit_id": uid})
    return pd.DataFrame(links), texts


class EuroSafeGuardScorer:
    """The real model. Loads only the probe and the input classifier (no reply checker)."""

    def __init__(self, seed: int, device: str, batch_size: int):
        import torch
        from huggingface_hub import snapshot_download
        from eurosafeguard import EuroSafeGuard

        root = snapshot_download(MODEL_REPO, revision=MODEL_REVISION,
                                 allow_patterns=["probe/*", f"gate/seed{seed}/*",
                                                 f"thresholds/*seed{seed}.json", "*.json"])
        self.guard = EuroSafeGuard(root, seed, devices=(device, device, device),
                                   load_exchange=False, mode="alert")
        self.torch, self.bs = torch, batch_size

    def score(self, texts):
        with self.torch.inference_mode():
            probe = self.guard.probe_scores(texts, batch_size=self.bs)
            gate = self.guard.gate.probs(texts, batch_size=self.bs)
        return probe.tolist(), gate.tolist()


class DryRunScorer:
    """Fake, deterministic scores of roughly the right size, to test the pipeline without a GPU.
    They mean nothing: results from it go to a separate folder."""

    def score(self, texts):
        probe, gate = [], []
        for t in texts:
            rng = random.Random(unit_id(t))
            probe.append(rng.gauss(-6.8, 3.4))
            gate.append([rng.betavariate(0.3, 8) for _ in range(N_HEADS)])
        return probe, gate


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true", help="fake scores, no model (runs on a Mac)")
    ap.add_argument("--limit", type=int, help="score only the first N units (smoke test / timing)")
    ap.add_argument("--seed", type=int, default=0, help="which of the 5 classifier runs (paper: 0-4)")
    ap.add_argument("--device", default="cuda:0")
    ap.add_argument("--batch-size", type=int, default=4)
    args = ap.parse_args()

    out = HERE / ("results_dry_run" if args.dry_run else "results")
    out.mkdir(exist_ok=True)

    rows = [json.loads(l) for l in open(EVAL)]
    links, texts = build_units(rows, load_token_counter(TOKENIZER))
    links.to_csv(out / "units_map.csv", index=False)  # no text in it, only ids and positions

    # Resume: skip units already scored.
    scores_path = out / "raw_scores.jsonl"
    done = {json.loads(l)["unit_id"] for l in open(scores_path)} if scores_path.exists() else set()
    # Short first: quick early feedback, and similar lengths per batch waste less padding.
    todo = sorted((u for u in texts if u not in done), key=lambda u: len(texts[u]))
    if args.limit:
        todo = todo[:args.limit]
    print(f"{len(rows)} rows -> {len(texts)} unique units; {len(done)} done, {len(todo)} to score")

    scorer = DryRunScorer() if args.dry_run else EuroSafeGuardScorer(args.seed, args.device, args.batch_size)
    chunk, t0 = 32, time.time()
    with open(scores_path, "a") as f:
        for i in range(0, len(todo), chunk):
            ids = todo[i:i + chunk]
            probe, gate = scorer.score([texts[u] for u in ids])
            for u, p, g in zip(ids, probe, gate):
                f.write(json.dumps({"unit_id": u, "probe_raw": p, "gate_probs": g, "seed": args.seed,
                                    "dry_run": args.dry_run, "n_chars": len(texts[u])}) + "\n")
            f.flush()  # on disk now: a crash after this loses nothing
            n = i + len(ids)
            # Optimistic: units are sorted short first, so later ones are slower.
            eta = (time.time() - t0) / n * (len(todo) - n)
            print(f"  {n}/{len(todo)}  elapsed {time.time() - t0:.0f}s  eta {eta / 60:.1f} min",
                  file=sys.stderr)
    print(f"done -> {scores_path}")


if __name__ == "__main__":
    main()
