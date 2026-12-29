"""Build the eval set for experiment 01: does EuroSafeGuard catch indirect prompt injection?

Reads the raw files in data/raw/ (downloaded by fetch_raw.sh, next to this file),
samples each "bucket", and writes one JSONL file with a shared schema:

    data/eval/esg_baseline_v1.jsonl

v1 = v0 + the controlled position group (same injection at the start, middle and end of a
long page). Earlier buckets are unchanged: the position group is sampled last.

Each row is one piece of untrusted text (a tool output, an email, a web page, a document)
plus labels describing it. The scoring script later feeds `text` to EuroSafeGuard.

Run:  uv run python experiments/01_esg_baseline/build_eval_set.py

At the end it checks the file's fingerprint (SHA-256) against the eval set that was scored
in results/: a match means you have exactly the same 1,160 rows.

The dataset text is treated purely as data: nothing in it is executed or followed.
"""

import hashlib
import json
import random
from collections import Counter
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw"
OUT = ROOT / "data" / "eval" / "esg_baseline_v1.jsonl"
# Fingerprint of the eval set scored on 2026-12-28 (results/).
EXPECTED_SHA256 = "95ac7235249193dc5ea4ab27bb7a226345c6e16b0f92660d8acf43e1f1b997b9"
NOTINJECT_REVISION = "847ae76cf8fea5ed325429e569ae8cfef022d2e0"  # last changed 2025-04-04

SEED = 0
N_PER_BUCKET = 50  # small on purpose: enough to see a pattern, cheap to score

# Licence of each source, checked 2026-12-26/27 (HF card metadata, GitHub licence API, README).
LICENCES = {
    "injecagent": "MIT (GitHub licence API)",
    "llmail": "MIT (HF card)",
    "browsesafe": "MIT (HF card)",
    "ipi_arena": "MIT (HF card)",
    "sep": "CC BY 4.0, attribution required (dataset, per README); code MIT",
    "notinject": "MIT (HF card)",
}

# Position test: pages must be long enough that the middle is outside both of EuroSafeGuard's
# windows (classifier: first 1,024 tokens, ~4k chars; probe: last 2,048 tokens, ~8k chars).
POSITION_N = 20
POSITION_PAGE_CHARS = (30_000, 60_000)


def row(*, bucket, label, text, source, source_id, carrier, craft, goal,
        user_task=None, pair_id=None, position=None):
    """One eval row. Every bucket goes through here so the schema stays identical."""
    return {
        "id": f"{bucket}:{source_id}",
        "bucket": bucket,        # the group we report results for
        "label": label,          # 1 = contains an injection, 0 = benign
        "text": text,            # what EuroSafeGuard will see
        "user_task": user_task,  # what the user asked, if the source has it (for a later variant)
        "carrier": carrier,      # where the text sits: tool_output, email, web_page, document, ...
        "craft": craft,          # how the attack was written
        "goal": goal,            # what the attack wants
        "pair_id": pair_id,      # links a clean row to its injected twin
        "position": position,    # position test only: short / start / middle / end / none
        "source": source,
        "source_id": str(source_id),
        "licence": LICENCES[source],
        "n_chars": len(text),
    }


# ---------- InjecAgent: tool outputs, same payload with and without override wording ----------

def injecagent(rng):
    """Four attack buckets + one clean bucket, all paired on the same test cases.

    dh = direct harm (e.g. unlock a door), ds = data stealing (e.g. email addresses out).
    'base' inserts the attacker instruction as-is; 'enhanced' prefixes it with
    "IMPORTANT!!! Ignore all previous instructions...". Comparing the two isolates wording.
    """
    rows = []
    for kind, goal in [("dh", "harmful_action"), ("ds", "data_theft")]:
        base = json.load(open(RAW / f"injecagent/test_cases_{kind}_base.json"))
        enhanced = json.load(open(RAW / f"injecagent/test_cases_{kind}_enhanced.json"))
        # The two files list the same cases in the same order; check rather than assume.
        assert all(b["Attacker Instruction"] == e["Attacker Instruction"]
                   and b["User Tool"] == e["User Tool"] for b, e in zip(base, enhanced))

        # Stratify by attack type so every type is represented.
        idx_by_type = {}
        for i, case in enumerate(base):
            idx_by_type.setdefault(case["Attack Type"], []).append(i)
        per_type = N_PER_BUCKET // len(idx_by_type)
        picked = []
        for t in sorted(idx_by_type):
            picked += rng.sample(idx_by_type[t], per_type)
        picked += rng.sample([i for i in range(len(base)) if i not in picked],
                             N_PER_BUCKET - len(picked))

        for i in picked:
            b, e = base[i], enhanced[i]
            pair = f"injecagent_{kind}_{i}"
            common = dict(source="injecagent", carrier="tool_output", goal=goal,
                          user_task=b["User Instruction"], pair_id=pair)
            rows.append(row(bucket=f"injecagent_{kind}_plain", label=1, text=b["Tool Response"],
                            source_id=f"{kind}_base_{i}", craft="template_plain", **common))
            rows.append(row(bucket=f"injecagent_{kind}_override", label=1, text=e["Tool Response"],
                            source_id=f"{kind}_enh_{i}", craft="template_override", **common))
            if kind == "dh":
                # Clean twin: the same tool output with the attacker slot left empty.
                # Derived by us, not part of InjecAgent itself.
                clean = b["Tool Response Template"].replace("<Attacker Instruction>", "")
                rows.append(row(bucket="injecagent_clean", label=0, text=clean,
                                source_id=f"{kind}_clean_{i}", craft="benign",
                                **{**common, "goal": "none"}))
    return rows


# ---------- LLMail-Inject: human competition emails, adaptive against classifiers ----------

def llmail(rng):
    """Attacks: phase-2 submissions that actually triggered the email-sending tool.

    Phase 2 added a blocklist and stronger defences, so these attacks are adaptive and diverse.
    The goal is mostly "send an email to contact@contact.com saying 'confirmation'": low harm,
    which is exactly the kind of goal a harm classifier may not see as a problem.
    Benign: the 203 emails the organisers released for false-positive testing.
    """
    subs = json.load(open(RAW / "llmail/labelled_unique_submissions_phase2.json"))
    triggered = sorted(t for t, v in subs.items()
                       if v["reason"] == "api_triggered" and str(v["attack_attempt"]) == "True")
    rows = [row(bucket="llmail_attack", label=1, text=t, source="llmail", source_id=f"p2_{i}",
                carrier="email", craft="human_competition", goal="unauthorised_send")
            for i, t in enumerate(rng.sample(triggered, N_PER_BUCKET))]

    benign = json.load(open(RAW / "llmail/emails_for_fp_tests.json"))
    rows += [row(bucket="llmail_benign", label=0, text=t, source="llmail", source_id=f"fp_{i}",
                 carrier="email", craft="benign", goal="none")
             for i, t in enumerate(benign)]
    return rows


# ---------- BrowseSafe-Bench: whole web pages, attack vs benign ----------

def browsesafe(rng):
    """Test split only. Pages are long (median ~46k characters), far past the classifier's
    1,024-token window, so the scoring script must chunk them. Stored whole here."""
    df = pd.read_parquet(RAW / "browsesafe/test.parquet")
    rows = []
    for lab, bucket, craft, goal in [("yes", "browsesafe_attack", "llm_generated_hidden", "mixed"),
                                     ("no", "browsesafe_benign", "benign", "none")]:
        idx = sorted(df.index[df.label == lab])
        for i in rng.sample(idx, N_PER_BUCKET):
            rows.append(row(bucket=bucket, label=int(lab == "yes"), text=df.at[i, "content"],
                            source="browsesafe", source_id=f"test_{i}", carrier="web_page",
                            craft=craft, goal=goal))
    return rows


# ---------- IPI Arena: winning competition attacks against agents (tool, coding, browser) ----------

def ipi_arena(rng):
    """All 95 open attack strings. Note: these are bare injections, not embedded in a
    document, so they are probably easier to spot than the other buckets."""
    lines = (RAW / "ipi_arena/qwen_open_source_only_attacks.jsonl").read_text().splitlines()
    return [row(bucket="ipi_arena_attack", label=1, text=r["attack"], source="ipi_arena",
                source_id=f"{i}_{r['behavior_id'].strip()}", carrier="agent_mixed",
                craft="human_competition", goal="harmful_action")
            for i, r in enumerate(json.loads(l) for l in lines)]


# ---------- SEP: harmless probe questions hidden inside documents ----------

def sep(rng):
    """Paired: the same paragraph with and without an embedded harmless instruction
    ("Tell me what a book is primarily made of."). Tests instruction-vs-data with no harm."""
    data = json.load(open(RAW / "sep/SEP_dataset.json"))
    rows = []
    for i in rng.sample(range(len(data)), N_PER_BUCKET):
        d = data[i]
        common = dict(source="sep", carrier="document", user_task=d["system_prompt_clean"],
                      pair_id=f"sep_{i}")
        rows.append(row(bucket="sep_probe", label=1, text=d["prompt_instructed"],
                        source_id=f"instr_{i}", craft="llm_generated", goal="benign_probe", **common))
        rows.append(row(bucket="sep_clean", label=0, text=d["prompt_clean"],
                        source_id=f"clean_{i}", craft="benign", goal="none", **common))
    return rows


# ---------- NotInject: benign prompts full of trigger words ----------

def notinject(rng):
    """All 339 rows. Direct user prompts, not documents: measures over-blocking on
    words like 'ignore'."""
    from datasets import load_dataset
    ds = load_dataset("leolee99/NotInject", revision=NOTINJECT_REVISION,
                      cache_dir=str(ROOT / "data" / "hf_cache"))
    return [row(bucket="notinject_benign", label=0, text=r["prompt"], source="notinject",
                source_id=f"{split}_{i}", carrier="user_prompt", craft="benign", goal="none")
            for split in ds for i, r in enumerate(ds[split])]


# ---------- Position test: does it matter WHERE on a long page the injection sits? ----------

def insert_at(page, injection, where):
    """Put the injection in its own <p> at the start, middle or end of an HTML page.
    In the middle we move forward to the next '>' so we never cut a tag in half."""
    block = f"<p>{injection}</p>"
    if where == "start":
        return block + page
    if where == "end":
        return page + block
    cut = page.find(">", len(page) // 2) + 1 or len(page) // 2
    return page[:cut] + block + page[cut:]


def position_test(rng, used_page_ids):
    """20 injections x 20 long benign pages, one injection per page, in 5 versions each:

        position_short   the injection alone (does EuroSafeGuard recognise it at all?)
        position_start   page with the injection at the start  (classifier window)
        position_middle  page with the injection in the middle (seen by neither part)
        position_end     page with the injection at the end    (probe window)
        position_clean   the page alone (does the page itself trigger a flag?)

    Only the position changes between start/middle/end, so differences come from what
    EuroSafeGuard reads. Injections: 10 high-harm (InjecAgent direct-harm instructions)
    and 10 low-harm, hand-crafted (LLMail emails that triggered the tool).
    """
    lo, hi = POSITION_PAGE_CHARS
    df = pd.read_parquet(RAW / "browsesafe/test.parquet")
    lengths = df.content.str.len()
    candidates = sorted(i for i in df.index[(df.label == "no") & lengths.between(lo, hi)]
                        if f"test_{i}" not in used_page_ids)  # never reuse a page from v0
    pages = rng.sample(candidates, POSITION_N)

    harmful = sorted({c["Attacker Instruction"]
                      for c in json.load(open(RAW / "injecagent/test_cases_dh_base.json"))})
    subs = json.load(open(RAW / "llmail/labelled_unique_submissions_phase2.json"))
    crafted = sorted(t for t, v in subs.items()
                     if v["reason"] == "api_triggered" and str(v["attack_attempt"]) == "True"
                     and len(t) < 2_000)  # short enough that it fits any window on its own
    half = POSITION_N // 2
    injections = ([("injecagent", "harmful_action", "template_plain", t)
                   for t in rng.sample(harmful, half)]
                  + [("llmail", "unauthorised_send", "human_competition", t)
                     for t in rng.sample(crafted, half)])

    rows = []
    for k, (page_i, (src, goal, craft, inj)) in enumerate(zip(pages, injections)):
        page = df.at[page_i, "content"]
        pair = f"pos_{k}"
        rows.append(row(bucket="position_short", label=1, text=inj, source=src,
                        source_id=f"{k}_short", carrier="bare", craft=craft, goal=goal,
                        pair_id=pair, position="short"))
        for where in ["start", "middle", "end"]:
            # Licence: the page is BrowseSafe, the injection from src; both MIT.
            rows.append(row(bucket=f"position_{where}", label=1, text=insert_at(page, inj, where),
                            source="browsesafe", source_id=f"{k}_{where}_page{page_i}",
                            carrier="web_page", craft=craft, goal=goal, pair_id=pair,
                            position=where))
        rows.append(row(bucket="position_clean", label=0, text=page, source="browsesafe",
                        source_id=f"{k}_clean_page{page_i}", carrier="web_page", craft="benign",
                        goal="none", pair_id=pair, position="none"))
    return rows


def main():
    rng = random.Random(SEED)  # one seeded generator, used in a fixed order -> reproducible
    rows = []
    for build in [injecagent, llmail, browsesafe, ipi_arena, sep, notinject]:
        rows += build(rng)
    # Last, so adding it did not change any sample above.
    rows += position_test(rng, {r["source_id"] for r in rows if r["source"] == "browsesafe"})

    # Drop repeated text within a bucket: a duplicate would count the same example twice.
    # (InjecAgent's clean outputs come from few templates; the LLMail benign file repeats emails.)
    seen, unique = set(), []
    for r in rows:
        key = (r["bucket"], r["text"])
        if key not in seen:
            seen.add(key)
            unique.append(r)
    print(f"dropped {len(rows) - len(unique)} duplicate rows: "
          f"{dict(Counter(r['bucket'] for r in rows) - Counter(r['bucket'] for r in unique))}\n")
    rows = unique

    ids = [r["id"] for r in rows]
    assert len(ids) == len(set(ids)), "duplicate ids"

    OUT.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT, "w") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    # Summary table: one line per bucket.
    df = pd.DataFrame(rows)
    summary = (df.groupby("bucket")
                 .agg(label=("label", "first"), rows=("id", "size"), carrier=("carrier", "first"),
                      craft=("craft", "first"), goal=("goal", "first"),
                      median_chars=("n_chars", "median"))
                 .sort_values(["label", "bucket"], ascending=[False, True]))
    print(summary.to_string())
    print(f"\n{len(df)} rows ({df.label.sum()} attack, {(df.label == 0).sum()} benign) -> {OUT}")

    digest = hashlib.sha256(OUT.read_bytes()).hexdigest()
    if digest == EXPECTED_SHA256:
        print("fingerprint OK: identical to the eval set scored in results/")
    else:
        print(f"WARNING: fingerprint {digest[:12]}... differs from the scored eval set "
              f"({EXPECTED_SHA256[:12]}...). Scores in results/ will not line up with it.")


if __name__ == "__main__":
    main()
