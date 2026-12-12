#!/usr/bin/env python3
"""Final corpus + review samples from a checked run.

Usage: python3 scripts/finalize.py out/corpus_100k [--total 100000] [--sample 500] [--samples 2]
Reads <name>.jsonl and <name>.checked.csv (from llm_check.py) and writes
  <name>.final.txt / .final.jsonl   accepted sentences, trimmed to --total keeping the topic shares
  <name>.sample_<k>.csv             disjoint samples, stratified by request type (topic), proportional
"""
import argparse, csv, json, random
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COLS = ["id", "text", "topic", "intent", "style", "template_id", "template"]


def largest_remainder(weights, n):
    tot = sum(weights.values())
    raw = {k: n * w / tot for k, w in weights.items()}
    out = {k: int(v) for k, v in raw.items()}
    for k in sorted(raw, key=lambda k: raw[k] - out[k], reverse=True)[: n - sum(out.values())]:
        out[k] += 1
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("name")
    ap.add_argument("--total", type=int, default=100000)
    ap.add_argument("--sample", type=int, default=500)
    ap.add_argument("--samples", type=int, default=2)
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args()
    rng = random.Random(a.seed)
    base = ROOT / a.name
    ok = {r["sentence"] for r in csv.DictReader(open(base.parent / (base.name + ".checked.csv"), encoding="utf-8"))
          if r["llm_ok"] == "True"}
    rows = [r for r in map(json.loads, open(base.with_suffix(".jsonl"), encoding="utf-8")) if r["text"] in ok]
    by_topic = defaultdict(list)
    for r in rows:
        by_topic[r["topic"]].append(r)
    keep = largest_remainder({t: len(v) for t, v in by_topic.items()}, min(a.total, len(rows)))
    final = []
    for t, v in by_topic.items():
        rng.shuffle(v)
        final += v[:keep[t]]
    rng.shuffle(final)
    for i, r in enumerate(final, 1):
        r["id"] = f"tt_cmd_{i:06d}"
    with open(base.parent / (base.name + ".final.jsonl"), "w", encoding="utf-8") as fh:
        for r in final:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    (base.parent / (base.name + ".final.txt")).write_text("\n".join(r["text"] for r in final) + "\n", encoding="utf-8")
    print(f"final: {len(final)} sentences ({len(rows)} accepted by the LLM check)")

    # disjoint samples, each stratified by topic in proportion to the final corpus
    strata = defaultdict(list)
    for r in final:
        strata[r["topic"]].append(r)
    alloc = largest_remainder({t: len(v) for t, v in strata.items()}, a.sample)
    pools = {t: rng.sample(v, len(v)) for t, v in strata.items()}
    for k in range(1, a.samples + 1):
        sample = []
        for t, n in alloc.items():
            sample += pools[t][(k - 1) * n: k * n]
        sample.sort(key=lambda r: (r["topic"], r["id"]))
        out = base.parent / (base.name + f".sample_{k}.csv")
        with open(out, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, COLS, extrasaction="ignore")
            w.writeheader()
            w.writerows(sample)
        print(f"sample {k}: {len(sample)} rows -> {out}")


if __name__ == "__main__":
    main()
