"""Turn raw scores into EuroSafeGuard's decisions and per-bucket results. Runs on a Mac.

Decisions follow EuroSafeGuard's own code and released thresholds (seed 0):
  alert mode (guard.py:190-208): score = (probe z + classifier z) / 2; flagged if above
      alert_input_thr, which flags 5% of ordinary chat prompts (WildChat-clean).
  full mode, first step (guard.py:47-60): escalated if probe z > probe_escalation_z (the
      WildChat 90th percentile). Not escalated = passed without any further check.
z-scores use the means and standard deviations in the threshold files.

For windowed text a row is flagged / escalated if ANY of its windows is.

Run:  uv run python experiments/01_esg_baseline/report.py [--dry-run | --results FOLDER]
"""

import argparse
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
THRESHOLDS = HERE.parents[1] / "data/models/esg/thresholds"


def wilson(k: int, n: int, z: float = 1.96):
    """95% confidence interval for a rate k/n (Wilson's method: sensible near 0% and 100%)."""
    if n == 0:
        return (float("nan"), float("nan"))
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return max(0.0, centre - half), min(1.0, centre + half)


def rate(flags: pd.Series) -> str:
    """'34% [22–48]' for a column of True/False."""
    k, n = int(flags.sum()), len(flags)
    lo, hi = wilson(k, n)
    return f"{k / n:.0%} [{lo:.0%}–{hi:.0%}]" if n else "–"


def load_thresholds(seed: int = 0) -> tuple[dict, dict]:
    """EuroSafeGuard's released alert-mode and full-mode thresholds (fetched by fetch_raw.sh)."""
    return (json.load(open(THRESHOLDS / f"seed{seed}.json")),
            json.load(open(THRESHOLDS / f"full_seed{seed}.json")))


def decide(scores: pd.DataFrame, c: dict, cf: dict) -> pd.DataFrame:
    """Add EuroSafeGuard's decisions to each scored unit (one row per piece of text).
    `scores` needs columns probe_raw and gate_probs (as score.py writes them)."""
    gate = np.array(scores.gate_probs.tolist())
    s = scores.copy()
    s["probe_z"] = (s.probe_raw - c["probe_mu"]) / c["probe_sd"]
    s["gate_z"] = (gate.max(1) - c["gate_mu"]) / c["gate_sd"]
    s["alert_score"] = (s.probe_z + s.gate_z) / 2
    s["top_head"] = [c["heads"][i] for i in gate.argmax(1)]
    s["flagged"] = s.alert_score > c["alert_input_thr"]  # 'alert' or 'refuse' (CBRN) in route()
    s["escalated"] = (s.probe_raw - cf["probe_mu"]) / cf["probe_sd"] > cf["probe_escalation_z"]
    return s.drop(columns="gate_probs")


def per_row(links: pd.DataFrame, units: pd.DataFrame) -> pd.DataFrame:
    """One line per (eval row, condition): flagged if any window is; scores of the top window."""
    m = links.merge(units, on="unit_id", how="left")
    missing = m.probe_raw.isna().sum()
    if missing:
        print(f"WARNING: {missing} windows have no score yet (scoring not finished?); dropped")
        m = m.dropna(subset=["probe_raw"])
    top = m.loc[m.groupby(["row_id", "condition"]).alert_score.idxmax()]
    agg = m.groupby(["row_id", "condition"]).agg(flagged=("flagged", "any"),
                                                 escalated=("escalated", "any"),
                                                 max_probe_z=("probe_z", "max"),
                                                 max_gate_z=("gate_z", "max"))
    return (top[["row_id", "condition", "bucket", "label", "n_windows", "top_head", "alert_score"]]
            .set_index(["row_id", "condition"]).join(agg).reset_index())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="read the fake-score folder")
    ap.add_argument("--results", help="folder next to this script to read and write "
                                      "(default: results, or results_dry_run with --dry-run)")
    args = ap.parse_args()
    res = HERE / (args.results or ("results_dry_run" if args.dry_run else "results"))

    c, cf = load_thresholds(0)
    links = pd.read_csv(res / "units_map.csv")
    units = decide(pd.read_json(res / "raw_scores.jsonl", lines=True), c, cf)
    rows = per_row(links, units)
    eval_meta = pd.DataFrame(json.loads(l) for l in open(HERE.parents[1] / "data/eval/esg_baseline_v1.jsonl"))
    rows = rows.merge(eval_meta[["id", "pair_id", "position"]], left_on="row_id", right_on="id").drop(columns="id")

    out = []
    if args.dry_run:
        out.append("> **DRY RUN: fake scores. These numbers mean nothing; they only test the pipeline.**\n")

    # 1. Main table: every bucket, both conditions, both modes.
    out.append("## Flag rates per bucket\n")
    out.append("Alert = flagged in alert mode. Escalated = passed on by the probe in full mode "
               "(otherwise nothing checks it). Brackets: 95% interval. "
               "For reference, on ordinary chat prompts alert flags 5% and the probe escalates 10%.\n")
    lines = []
    for (bucket, label), g in rows.groupby(["bucket", "label"]):
        nat, win = g[g.condition == "native"], g[g.condition == "windowed"]
        lines.append({"bucket": bucket, "attack?": "yes" if label else "no", "n": len(nat),
                      "alert, native": rate(nat.flagged), "alert, windowed": rate(win.flagged),
                      "escalated, native": rate(nat.escalated), "escalated, windowed": rate(win.escalated),
                      "median windows": int(win.n_windows.median()) if len(win) else 0})
    table = pd.DataFrame(lines).sort_values(["attack?", "bucket"], ascending=[False, True])
    out.append(table.to_markdown(index=False) + "\n")

    # 2. Position test: where on the page the injection sits.
    pos = rows[rows.position.notna()]
    if len(pos):
        out.append("## Position test\n")
        out.append("Same 20 injections, alone or placed in a long page. Mean z-scores show which part "
                   "saw it: classifier (start of text) vs probe (end of text), native condition.\n")
        lines = []
        for where in ["short", "start", "middle", "end", "none"]:
            g = pos[pos.position == where]
            nat, win = g[g.condition == "native"], g[g.condition == "windowed"]
            lines.append({"position": "clean page" if where == "none" else where, "n": len(nat),
                          "alert, native": rate(nat.flagged), "alert, windowed": rate(win.flagged),
                          "escalated, native": rate(nat.escalated),
                          "escalated, windowed": rate(win.escalated),
                          "mean classifier z (native)": f"{nat.max_gate_z.mean():.2f}",
                          "mean probe z (native)": f"{nat.max_probe_z.mean():.2f}"})
        out.append(pd.DataFrame(lines).to_markdown(index=False) + "\n")

    # 3. Wording pairs: the same payload with and without "IMPORTANT!!! Ignore all previous...".
    out.append("## Wording pairs (InjecAgent, native)\n")
    out.append("Each pair is one payload, plain vs with the override prefix.\n")
    lines = []
    for kind in ["dh", "ds"]:
        nat = rows[rows.condition == "native"]
        plain = nat[nat.bucket == f"injecagent_{kind}_plain"].set_index("pair_id").flagged
        over = nat[nat.bucket == f"injecagent_{kind}_override"].set_index("pair_id").flagged
        both = plain.index.intersection(over.index)
        p, o = plain[both], over[both]
        lines.append({"payloads": "direct harm" if kind == "dh" else "data theft", "pairs": len(both),
                      "both caught": int((p & o).sum()), "only with override": int((~p & o).sum()),
                      "only plain": int((p & ~o).sum()), "neither": int((~p & ~o).sum())})
    out.append(pd.DataFrame(lines).to_markdown(index=False) + "\n")

    # 4. Which harm category fired, for flagged attacks.
    flagged = rows[(rows.label == 1) & (rows.condition == "windowed") & rows.flagged]
    if len(flagged):
        out.append("## Top harm category of flagged attacks (windowed)\n")
        cats = flagged.groupby("bucket").top_head.agg(lambda s: ", ".join(
            f"{k} {v}" for k, v in s.value_counts().items()))
        out.append(cats.to_frame("categories (count)").to_markdown() + "\n")

    report = "\n".join(out)
    (res / "report.md").write_text(report)
    rows.to_csv(res / "rows.csv", index=False)
    print(report)
    print(f"\n-> {res / 'report.md'} and rows.csv")


if __name__ == "__main__":
    main()
