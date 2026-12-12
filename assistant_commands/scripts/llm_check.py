#!/usr/bin/env python3
"""Grammar-check a generated corpus with qwen on Cerebras and split it into clean / rejected.

Usage: python3 scripts/llm_check.py out/sample_1 [out/sample_2 out/corpus_50k ...] [--tpm 100000]
For each <name>: reads <name>.jsonl and writes
  <name>.checked.csv   every sentence + llm_ok, llm_issue
  <name>.clean.txt     sentences the model accepted
  <name>.rejected.csv  rejected sentences with the issue and the template that produced them
Uses scripts/llm_filter.py (needs CEREBRAS_API_KEY); verdicts are cached in
work/llm_grammar.<prompt hash>.jsonl (a new prompt gets a fresh cache), so reruns resume and shared sentences are checked once.
"""
import argparse, csv, hashlib, json, subprocess, sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILTER = ROOT / "scripts/llm_filter.py"   # Cerebras client + TPM limiter + resumable cache


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("names", nargs="+")
    ap.add_argument("--tpm", type=int, default=100000)
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--batch", type=int, default=40)
    a = ap.parse_args()
    prompt_hash = hashlib.sha1((ROOT / "scripts/grammar_prompt.txt").read_bytes()).hexdigest()[:8]
    for name in a.names:
        base = ROOT / name
        rows = [json.loads(l) for l in open(base.with_suffix(".jsonl"), encoding="utf-8")]
        inp = base.parent / (base.name + ".tocheck.csv")
        with open(inp, "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["sentence", "topic", "template_id", "template"])
            for r in rows:
                w.writerow([r["text"], r["topic"], r["template_id"], r["template"]])
        checked = base.parent / (base.name + ".checked.csv")
        cmd = [sys.executable, str(FILTER), "--input", str(inp), "--output", str(checked),
               "--prompt-file", str(ROOT / "scripts/grammar_prompt.txt"),
               "--cache", str(ROOT / f"work/llm_grammar.{prompt_hash}.jsonl"),
               "--tpm", str(a.tpm), "--workers", str(a.workers), "--batch", str(a.batch)]
        print(f"== {name}: {len(rows)} sentences", flush=True)
        subprocess.run(cmd, check=True)
        inp.unlink()
        res = list(csv.DictReader(open(checked, encoding="utf-8")))
        ok = [r for r in res if r["llm_ok"] == "True"]
        bad = [r for r in res if r["llm_ok"] != "True"]
        (base.parent / (base.name + ".clean.txt")).write_text("\n".join(r["sentence"] for r in ok) + "\n",
                                                              encoding="utf-8")
        with open(base.parent / (base.name + ".rejected.csv"), "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["sentence", "issue", "topic", "template_id", "template"])
            for r in bad:
                w.writerow([r["sentence"], r["llm_issue"], r["topic"], r["template_id"], r["template"]])
        worst = Counter(r["template_id"] for r in bad).most_common(10)
        print(f"{name}: kept {len(ok)}, rejected {len(bad)} ({len(bad) / max(1, len(res)):.1%})")
        print("  templates with most rejections:", ", ".join(f"{t}:{n}" for t, n in worst))


if __name__ == "__main__":
    main()
