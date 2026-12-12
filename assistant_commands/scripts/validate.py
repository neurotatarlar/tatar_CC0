#!/usr/bin/env python3
"""Validate templates/*.csv against topics.yaml + slots.yaml and merge them.

Usage: python3 scripts/validate.py [--merge out/templates_all.csv]
CSV columns: id,topic,intent,style,template_ru,template_tt,comment
Slots in template_ru: {slot_name=пример}
"""
import argparse, csv, re, sys
from collections import Counter, defaultdict
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parent.parent
COLS = ["id", "topic", "intent", "style", "template_ru", "template_tt", "comment"]
TT_FORMS = {"nom", "gen", "dat", "acc", "loc", "abl", "attr", "1sg", "3sg"}
SLOT_RE = re.compile(r"\{([^{}]*)\}")


def norm(s):
    s = SLOT_RE.sub(lambda m: "{" + m.group(1).split("=")[0].strip() + "}", s)
    return re.sub(r"[^\w{}]+", " ", s.lower().replace("ё", "е")).strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--merge", help="write merged CSV here")
    a = ap.parse_args()
    topics = yaml.safe_load(open(ROOT / "topics.yaml"))
    slots = set(yaml.safe_load(open(ROOT / "slots.yaml"))["slots"])
    styles = set(topics["styles"])
    tdef = topics["topics"]

    rows, errs, seen = [], [], {}
    for f in sorted((ROOT / "templates").glob("*.csv")):
        with open(f, newline="", encoding="utf-8") as fh:
            rd = csv.DictReader(fh)
            if rd.fieldnames != COLS:
                errs.append(f"{f.name}: bad header {rd.fieldnames}")
                continue
            for i, r in enumerate(rd, 2):
                loc = f"{f.name}:{i}"
                t, ru = r["topic"], r["template_ru"].strip()
                if t not in tdef:
                    errs.append(f"{loc}: unknown topic {t}")
                elif r["intent"] not in tdef[t]["intents"]:
                    errs.append(f"{loc}: unknown intent {t}/{r['intent']}")
                if r["style"] not in styles:
                    errs.append(f"{loc}: unknown style {r['style']}")
                if ru.count("{") != ru.count("}"):
                    errs.append(f"{loc}: unbalanced braces: {ru}")
                for m in SLOT_RE.finditer(ru):
                    name, _, ex = m.group(1).partition("=")
                    if name.strip() not in slots:
                        errs.append(f"{loc}: unknown slot '{name}': {ru}")
                    if not ex.strip():
                        errs.append(f"{loc}: slot without example: {ru}")
                tt = r["template_tt"].strip()
                if tt:
                    ru_names = sorted(m.group(1).split("=")[0].strip() for m in SLOT_RE.finditer(ru))
                    tt_names = []
                    for m in SLOT_RE.finditer(tt):
                        head, _, ex = m.group(1).partition("=")
                        name, _, form = head.strip().partition(":")
                        tt_names.append(name)
                        if form and form not in TT_FORMS:
                            errs.append(f"{loc}: bad tt form '{form}': {tt}")
                        if not ex.strip():
                            errs.append(f"{loc}: tt slot without example: {tt}")
                    if sorted(tt_names) != ru_names:
                        errs.append(f"{loc}: tt slots {sorted(tt_names)} != ru {ru_names}: {tt}")
                    if re.search(r"\}\w|\w\{", tt):
                        errs.append(f"{loc}: text glued to tt slot: {tt}")
                    if tt.count("{") != tt.count("}"):
                        errs.append(f"{loc}: unbalanced tt braces: {tt}")
                k = norm(ru)
                if k in seen:
                    errs.append(f"{loc}: duplicate of {seen[k]}: {ru}")
                    continue
                seen[k] = loc
                rows.append(r)

    by_topic = Counter(r["topic"] for r in rows)
    by_style = Counter(r["style"] for r in rows)
    slot_use = Counter(m.group(1).split("=")[0].strip() for r in rows for m in SLOT_RE.finditer(r["template_ru"]))
    intents = defaultdict(Counter)
    for r in rows:
        intents[r["topic"]][r["intent"]] += 1

    print(f"{'topic':28} {'have':>5} {'target':>6}  missing intents")
    for t, d in tdef.items():
        miss = [x for x in d["intents"] if not intents[t][x]]
        print(f"{t:28} {by_topic[t]:5} {d['templates']:6}  {' '.join(miss)}")
    print(f"TOTAL templates: {len(rows)} (target {sum(d['templates'] for d in tdef.values())}); "
          f"planned sentences: {sum(d['sentences'] for d in tdef.values())}")
    n = len(rows) or 1
    print("styles:", ", ".join(f"{s} {by_style[s]/n:.0%} (want {topics['styles'][s]['share']:.0%})" for s in styles))
    noslot = sum(1 for r in rows if "{" not in r["template_ru"])
    print(f"translated to tt: {sum(1 for r in rows if r['template_tt'].strip())}/{len(rows)}")
    print(f"templates without slots: {noslot/n:.0%}")
    print("slot usage:", ", ".join(f"{k}:{v}" for k, v in slot_use.most_common()))
    print("unused slots:", ", ".join(sorted(slots - set(slot_use))) or "-")
    for e in errs:
        print("ERR", e, file=sys.stderr)
    print(f"{len(errs)} errors", file=sys.stderr)

    if a.merge:
        out = Path(a.merge)
        out.parent.mkdir(parents=True, exist_ok=True)
        cnt = Counter()
        with open(out, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, COLS)
            w.writeheader()
            for r in rows:
                cnt[r["topic"]] += 1
                r["id"] = f"{r['topic']}_{cnt[r['topic']]:04d}"
                w.writerow({c: r[c] for c in COLS})
        print(f"merged -> {out}")


if __name__ == "__main__":
    main()
