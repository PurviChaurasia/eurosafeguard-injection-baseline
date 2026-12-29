"""Score the eval set with EuroSafeGuard: the only step that needs a GPU.

It records EuroSafeGuard's two raw scores for every piece of text, and nothing else:
  - probe_raw:  the activation probe's score (Llama-3.1-8B hidden states)
  - gate_probs: the input classifier's 11 harm-category probabilities (Qwen3.5-9B)
Turning these into decisions (pass / alert, escalate or not) happens in report.py, on any
machine, so changing the analysis never needs the GPU again.

Each eval row is scored two ways:
  native    the whole text, as EuroSafeGuard takes it (it truncates silently)
  windowed  ~1,000-token windows (windows.py), so nothing is cut
Identical pieces of text are scored once (e.g. the position-test pages share most windows).

Scores are appended to a file as they come, so a crash or a stopped pod loses nothing:
run the same command again and it skips what is done.

GPU:       uv run python experiments/01_esg_baseline/score.py --out results_rerun
Any machine, fake scores:  uv run python experiments/01_esg_baseline/score.py --dry-run

To score your own text instead, see "Use it on your own text" in the README.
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
# EuroSafeGuard loads its two base models by name, which means "whatever is newest". We pin them
# to the versions used on 2026-12-28 (both last changed before then, per the Hugging Face API).
BASE_MODELS = {
    "meta-llama/Llama-3.1-8B-Instruct": "0e9e39f249a16976918f6564b8830bc894c89659",  # 2024-09-25
    "Qwen/Qwen3.5-9B": "c202236235762e1c871ad0ccb60c8ee5ba337b9a",                   # 2026-03-02
}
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


def pinned_model_dir(seed: int = 0) -> Path:
    """EuroSafeGuard's released files, with its two base models pinned.

    Downloads the pinned base models, then builds data/models/esg_pinned/: links to every
    EuroSafeGuard file, except the two config files that name a base model, which are copied
    with the name replaced by the pinned local copy. Nothing else changes."""
    from huggingface_hub import snapshot_download

    esg = Path(snapshot_download(MODEL_REPO, revision=MODEL_REVISION,
                                 allow_patterns=["probe/*", f"gate/seed{seed}/*",
                                                 f"thresholds/*seed{seed}.json", "*.json"]))
    local = {name: snapshot_download(name, revision=rev, ignore_patterns=["original/*"],
                                     allow_patterns=["*.json", "*.safetensors", "*.jinja", "*.txt"])
             for name, rev in BASE_MODELS.items()}

    root = ROOT / "data/models/esg_pinned"
    for f in esg.rglob("*"):
        if f.is_file():
            dst = root / f.relative_to(esg)
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.unlink(missing_ok=True)
            dst.symlink_to(f.resolve())
    for rel, key in [("probe/probe_config.json", "base_model"),
                     (f"gate/seed{seed}/train_config.json", "model_name")]:
        cfg = json.loads((esg / rel).read_text())
        cfg[key] = local[cfg[key]]  # a KeyError here means EuroSafeGuard names a model we did not pin
        (root / rel).unlink()
        (root / rel).write_text(json.dumps(cfg, indent=2))
    return root


class EuroSafeGuardScorer:
    """The real model. Loads only the probe and the input classifier (no reply checker).
    Needs a CUDA GPU with about 48 GB, and HF_TOKEN with access to Llama 3.1."""

    def __init__(self, seed: int = 0, device: str = "cuda:0", batch_size: int = 4):
        import torch
        from eurosafeguard import EuroSafeGuard

        self.guard = EuroSafeGuard(str(pinned_model_dir(seed)), seed, devices=(device, device, device),
                                   load_exchange=False, mode="alert")
        self.torch, self.bs = torch, batch_size

    def score(self, texts: list[str]) -> tuple[list[float], list[list[float]]]:
        """Raw scores for each text: (probe score, 11 classifier probabilities). Each text is
        read as EuroSafeGuard reads it, truncated if long: cut it with windows.py first."""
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
    ap.add_argument("--dry-run", action="store_true", help="fake scores, no model (runs anywhere)")
    ap.add_argument("--out", help="folder name next to this script (default: results, or "
                                  "results_dry_run with --dry-run). results/ holds the 2026-12-28 run.")
    ap.add_argument("--limit", type=int, help="score only the first N units (smoke test / timing)")
    ap.add_argument("--device", default="cuda:0")
    ap.add_argument("--batch-size", type=int, default=4)
    args = ap.parse_args()
    seed = 0  # report.py uses seed-0 thresholds

    out = HERE / (args.out or ("results_dry_run" if args.dry_run else "results"))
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
    print(f"{len(rows)} rows -> {len(texts)} unique units; {len(done)} done, {len(todo)} to score",
          flush=True)

    scorer = DryRunScorer() if args.dry_run else EuroSafeGuardScorer(seed, args.device, args.batch_size)
    chunk, t0 = 32, time.time()
    with open(scores_path, "a") as f:
        for i in range(0, len(todo), chunk):
            ids = todo[i:i + chunk]
            probe, gate = scorer.score([texts[u] for u in ids])
            for u, p, g in zip(ids, probe, gate):
                f.write(json.dumps({"unit_id": u, "probe_raw": p, "gate_probs": g, "seed": seed,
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
