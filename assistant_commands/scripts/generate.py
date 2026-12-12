#!/usr/bin/env python3
"""Generate the Tatar corpus from templates/*.csv + templates_cc0/*.csv (column template_tt).

Usage: python3 scripts/generate.py [--total 100000] [--seed 42] [--out out/corpus_tt]
Writes <out>.jsonl (with metadata) and <out>.txt (one sentence per line) and prints a per-topic report.
"""
import argparse, csv, json, random, re, sys
from collections import Counter, defaultdict
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tatar_morph import inflect, _front  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
# inside the tatar_CC0 repo the original slot lists live in ../data/slots; standalone copy in reference/
CC0_DIR = ROOT.parent / "data/slots" if (ROOT.parent / "data/slots/places.json").exists() else ROOT / "reference/tatar_CC0_slots"
SLOT_RE = re.compile(r"\{(\w+)(?::(\w+))?(?:=[^}]*)?\}")
BAD_VALUE = re.compile(r"[A-Za-z0-9]")

# ---------------------------------------------------------------- numbers
ONES = ["", "бер", "ике", "өч", "дүрт", "биш", "алты", "җиде", "сигез", "тугыз"]
TENS = ["", "ун", "егерме", "утыз", "кырык", "илле", "алтмыш", "җитмеш", "сиксән", "туксан"]


def num(n):
    if n == 0:
        return "нуль"
    parts = []
    if n >= 1000:
        th = n // 1000
        parts.append("мең" if th == 1 else num(th) + " мең")
        n %= 1000
    if n >= 100:
        h = n // 100
        parts.append("йөз" if h == 1 else ONES[h] + " йөз")
        n %= 100
    if n >= 10:
        parts.append(TENS[n // 10])
        n %= 10
    if n:
        parts.append(ONES[n])
    return " ".join(parts)


def gen_values(kind, rng, pools):
    if kind == "number":
        ns = list(range(1, 31)) + [40, 45, 50, 60, 75, 100, 150, 200, 500, 1000]
        NUMVAL.update({num(n): n for n in ns})
        return [num(n) for n in ns]
    if kind == "percent":
        return [num(n) + " процент" for n in range(5, 101, 5)]
    if kind == "temperature":
        return [num(n) + " градус" for n in range(16, 31)]
    if kind == "duration":
        return ([num(n) + " минут" for n in (1, 2, 3, 5, 7, 10, 15, 20, 25, 30, 40, 45)] +
                [num(n) + " сәгать" for n in (1, 2, 3, 4, 5, 8)] + [num(n) + " секунд" for n in (10, 20, 30, 45)] +
                ["ярты сәгать", "бер сәгать ярым", num(2) + " көн", "бер атна"])
    if kind == "relative_time":
        return [inflect(v, "abl") for v in gen_values("duration", rng, pools)]
    if kind == "time":
        out = []
        for h in range(1, 13):
            out += ["сәгать " + num(h), num(h) + " утыз", num(h) + " унбиш",
                    inflect(num(h % 12 + 1), "ordinal") + " ярты"]
            out.append(("иртәнге " if h <= 11 else "төшке ") + num(h))
            if 5 <= h <= 11:
                out.append("кичке " + num(h))
        return sorted(set(out))
    if kind == "money_amount":   # mostly roubles, some foreign currency (needed for conversion templates)
        rub = [num(n) + " сум" for n in (50, 100, 150, 200, 250, 300, 400, 500, 700, 1000, 1500, 2000, 2500,
                                         3000, 5000, 7000, 10000, 15000, 20000, 50000)]
        fx = [num(n) + " " + c for n in (10, 20, 50, 100, 200, 500, 1000) for c in ("доллар", "евро", "юань", "лира")]
        return rub + fx[::2]
    if kind == "phone_number":
        return [" ".join([num(rng.choice([8, 9])), num(rng.randint(900, 999)), num(rng.randint(100, 999)),
                          num(rng.randint(10, 99)), num(rng.randint(10, 99))]) for _ in range(200)] + \
               ["йөз унике", "йөз өч", "йөз ике", "йөз бер"]
    if kind == "address":
        streets = [v["text"] for v in pools.get("street", [])] or ["Бауман урамы"]
        return [f"{rng.choice(streets)}, {num(rng.randint(1, 120))}" for _ in range(500)]
    if kind == "math_expr":
        ops = ["плюс", "минус", "тапкыр", "бүлү"]
        return [f"{num(rng.randint(2, 99))} {rng.choice(ops)} {num(rng.randint(2, 20))}" for _ in range(500)]
    raise ValueError(kind)


NUMVAL = {}
NUMBER_WORDS = set(ONES + TENS + ["йөз", "мең", "ярты", "ярым"]) - {""}
UNIT_GROUP = {}
for g, ws in {"length": "километр метр сантиметр миллиметр миля фут дюйм", "mass": "грамм килограмм фунт тонна унция",
              "volume": "литр миллилитр галлон стакан кашыгы"}.items():
    for w in ws.split():
        UNIT_GROUP[w] = g
RANGE_RE = re.compile(r"\{number:abl[^}]*\}\s*\{number:dat[^}]*\}")


def stem_words(text):
    return [w for w in re.findall(r"[а-яёәөүҗңһ]+", text.lower())]


def coherent(template, subs):
    """reject combinations the LLM check flagged: «сумны сумга», «метрны килограммга», «уннан өчкә кадәр»."""
    fixed = stem_words(SLOT_RE.sub(" ", template))
    for sb in subs:                                   # value word repeated by the template: канал каналын, минут минутка
        w = stem_words(sb["base"])
        last = w[-1] if w else ""
        if len(last) >= 3 and last not in NUMBER_WORDS and any(f.startswith(last) for f in fixed):
            return False
    groups = {UNIT_GROUP[w] for w in fixed if w in UNIT_GROUP}
    groups |= {UNIT_GROUP.get(sb["base"]) for sb in subs if sb["slot"] == "unit"}
    if len(groups - {None}) > 1:
        return False
    if RANGE_RE.search(template):
        vals = [NUMVAL.get(sb["base"]) for sb in subs if sb["slot"] == "number"]
        if len(vals) >= 2 and None not in vals[:2] and vals[0] >= vals[1]:
            return False
    return True


# ---------------------------------------------------------------- slot pools
def mkval(text, fixed=False, forms=None, title=False):
    return {"text": text, "fixed": fixed, "forms": forms or {}, "title": title}


def load_cc0():
    data = {}
    for f in CC0_DIR.glob("*.json"):
        for k, v in json.load(open(f, encoding="utf-8")).items():
            data[f"{f.stem}.{k}"] = v
            data.setdefault(k, v)
    return data


def cc0_values(raw, fixed, title):
    out = []
    for v in raw:
        if isinstance(v, dict):
            base = v.get("nom") or v.get("lemma")
            if base and not BAD_VALUE.search(base):
                out.append(mkval(base, fixed, v, title))
        elif isinstance(v, str) and v.strip() and not BAD_VALUE.search(v):
            out.append(mkval(v.strip(), fixed, None, title))
    return out


def build_pools(rng):
    cfg = yaml.safe_load(open(ROOT / "data/slots_tt.yaml", encoding="utf-8"))["slots"]
    cc0 = load_cc0()
    pools = {}
    order = sorted(cfg, key=lambda k: "generate" in cfg[k])   # generated slots last (address needs street)
    for name in order:
        c = cfg[name] or {}
        fixed, title = bool(c.get("fixed")), bool(c.get("title"))
        vals = []
        raw = [str(v) for v in c.get("values", [])]
        lst = ROOT / "data/slots_tt_lists" / f"{name}.txt"          # lists built by fetch_slot_lists.py
        if lst.exists():
            raw += [l.strip() for l in lst.read_text(encoding="utf-8").splitlines() if l.strip()]
        for v in raw:
            if BAD_VALUE.search(v):
                continue
            if v.startswith("!"):
                vals.append(mkval(v[1:], True, None, title))
            elif v.startswith("~"):      # 1sg possessive (кызым): dative is кызыма, not кызымга
                w = v[1:]
                vals.append(mkval(w, fixed, {"dat": w + ("ә" if _front(w) else "а")}, title))
            else:
                vals.append(mkval(v, fixed, None, title))
        for key in c.get("include", []):
            vals += cc0_values(cc0.get(key, []), fixed, title)
        if "generate" in c:
            vals += [mkval(v, fixed) for v in gen_values(c["generate"], rng, pools)]
        seen, uniq = set(), []
        for v in vals:
            if v["text"] not in seen:
                seen.add(v["text"])
                uniq.append(v)
        pools[name] = uniq
    return pools, cc0


def pool_for(name, pools, cc0):
    if name not in pools:
        pools[name] = cc0_values(cc0.get(name, []), False, False)
    return pools[name]


# ---------------------------------------------------------------- rendering
def render_value(v, form, quoted):
    text = v["text"]
    if v["title"] and not quoted and not text.startswith("«"):
        text = f"«{text}»"
    form = form or "nom"
    if form == "nom":
        return text
    if v["fixed"]:
        return None
    if form in v["forms"]:
        return v["forms"][form]
    try:
        return inflect(text, form)
    except ValueError:
        return None


def capitalize(s):
    i = 0
    while i < len(s) and s[i] in "«\"(":
        i += 1
    if i < len(s) and s[i].isalpha():          # never jump over digits ("2500 сум", not "2500 Сум")
        s = s[:i] + s[i].upper() + s[i + 1:]
    return s


QWORDS = {"кем", "нәрсә", "кайда", "кайчан", "кайсы", "ничек", "күпме", "ничә", "нинди", "нигә"}


def finish(s):
    s = re.sub(r"\d+", lambda m: num(int(m.group())), s)      # CV: no digits
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"\s+([,.?!:;»])", r"\1", s)
    s = re.sub(r"([«])\s+", r"\1", s)
    s = capitalize(s)
    if not s.endswith((".", "?", "!", "…")):
        low = s.lower().split()
        q = any(w.strip(",") in QWORDS for w in low) or any(re.search(r"(мы|ме)$", w) for w in low)
        s += "?" if q else "."
    return s


def render(template, pools, cc0, rng, tries=30):
    for _ in range(tries):
        used = set()                          # values already used in this sentence (any slot)
        subs, ok = [], True

        def rep(m):
            nonlocal ok
            name, form = m.group(1), m.group(2)
            pool = pool_for(name, pools, cc0)
            if not pool:
                ok = False
                return ""
            quoted = template[max(0, m.start() - 1):m.start()] == "«"
            for _ in range(20):
                v = rng.choice(pool)
                if v["text"].lower() in used:        # no value twice in one sentence (date/weekday too)
                    continue
                out = render_value(v, form, quoted)
                if out is not None:
                    used.add(v["text"].lower())
                    subs.append({"slot": name, "form": form or "nom", "base": v["text"], "rendered": out})
                    return out
            ok = False
            return ""

        text = SLOT_RE.sub(rep, template)
        if ok and coherent(template, subs):
            return finish(text), subs
    return None, None


# ---------------------------------------------------------------- main
def load_templates():
    rows = []
    for d in ("templates", "templates_cc0"):
        for f in sorted((ROOT / d).glob("*.csv")):
            for r in csv.DictReader(open(f, newline="", encoding="utf-8")):
                if r["template_tt"].strip():
                    r["source"] = d
                    rows.append(r)
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--total", type=int, default=None, help="override total (topic shares are scaled)")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", default="out/corpus_tt")
    a = ap.parse_args()
    rng = random.Random(a.seed)
    topics = yaml.safe_load(open(ROOT / "topics.yaml"))
    scale = (a.total / topics["total_sentences"]) if a.total else 1.0
    pools, cc0 = build_pools(rng)
    empty = sorted(k for k, v in pools.items() if not v)
    if empty:
        print("WARNING empty slot pools:", empty)

    by_topic = defaultdict(list)
    for r in load_templates():
        by_topic[r["topic"]].append(r)

    seen, out_rows = set(), []

    def fill(topic, n):
        """add up to n new sentences for topic; returns how many were added"""
        tpls = by_topic.get(topic, [])
        got = 0
        stale = Counter()
        active = list(tpls)                              # slot-free and slot templates mixed in random order
        rng.shuffle(active)
        while got < n and active:                        # round-robin; a slot-free template is used once
            nxt = []
            for t in active:
                if got >= n:
                    break
                static = not SLOT_RE.search(t["template_tt"])
                if static:
                    s, subs = finish(t["template_tt"]), []
                else:
                    s, subs = render(t["template_tt"], pools, cc0, rng)
                if s is None or s.lower() in seen:
                    stale[t["id"]] += 1
                    if not static and stale[t["id"]] < 15:
                        nxt.append(t)
                    continue
                seen.add(s.lower())
                out_rows.append({"text": s, "topic": topic, "intent": t["intent"], "style": t["style"],
                                 "template_id": t["id"], "template": t["template_tt"], "substitutions": subs})
                got += 1
                if not static:
                    nxt.append(t)
            active = nxt
        return got

    targets_extra = {}
    targets = {t: round(d["sentences"] * scale) for t, d in topics["topics"].items()}
    got = {t: fill(t, n) for t, n in targets.items()}
    # topics that ran out of unique sentences: spread the deficit over the others by share
    for _ in range(3):
        deficit = sum(targets.values()) - sum(got.values())
        open_t = [t for t in targets if got[t] >= targets[t] + 0]
        if deficit <= 0 or not open_t:
            break
        w = sum(targets[t] for t in open_t)
        for t in open_t:
            extra = round(deficit * targets[t] / w)
            added = fill(t, extra)
            got[t] += added
            targets_extra[t] = targets_extra.get(t, 0) + extra
    report = [(t, targets[t], got[t], sum(1 for x in by_topic.get(t, []) if not SLOT_RE.search(x["template_tt"])),
               sum(1 for x in by_topic.get(t, []) if SLOT_RE.search(x["template_tt"]))) for t in targets]
    rng.shuffle(out_rows)
    out = ROOT / a.out
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out.with_suffix(".jsonl"), "w", encoding="utf-8") as fh:
        for r in out_rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    with open(out.with_suffix(".txt"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(r["text"] for r in out_rows) + "\n")
    print(f"{'topic':28} {'target':>6} {'got':>6}  static/slot templates")
    for t, tg, g, ns, nd in report:
        print(f"{t:28} {tg:6} {g:6}  {ns}/{nd}{'  SHORT' if g < tg else ''}{'  +rebalanced' if t in targets_extra else ''}")
    print(f"TOTAL {len(out_rows)} -> {out.with_suffix('.jsonl')}, {out.with_suffix('.txt')}")


if __name__ == "__main__":
    main()
