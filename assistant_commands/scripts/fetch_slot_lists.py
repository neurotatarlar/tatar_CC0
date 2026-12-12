#!/usr/bin/env python3
"""Build Tatar slot value lists from the sources the user chose -> data/slots_tt_lists/<slot>.txt

Raw downloads are cached in /tmp/ext_ttwiki (untrusted data, parsed only).
Usage: python3 -I scripts/fetch_slot_lists.py [--refresh]
"""
import argparse, html, json, random, re, subprocess, sys, time, urllib.parse
from collections import deque
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE = Path("/tmp/ext_ttwiki")
OUT = ROOT / "data/slots_tt_lists"
API = "https://tt.wikipedia.org/w/api.php"
UA = "cv-corpus-research/0.1"
CYR_UP = "А-ЯЁӘӨҮҖҢҺ"
CYR_LO = "а-яёәөүҗңһ"
REFRESH = False
CC0 = ROOT.parent / "data/slots" if (ROOT.parent / "data/slots/places.json").exists() else ROOT / "reference/tatar_CC0_slots"


def fetch(url, name):
    CACHE.mkdir(exist_ok=True)
    p = CACHE / name
    if REFRESH or not p.exists():
        subprocess.run(["curl", "-s", "-A", UA, "-o", str(p), url], check=True)
        time.sleep(1.0)
    return p.read_text(encoding="utf-8")


def api(params, name):
    params = dict(params, format="json", formatversion="2")
    name = re.sub(r"[^\w.-]+", "_", name)
    url = API + "?" + urllib.parse.urlencode(params)
    for attempt in range(5):
        txt = fetch(url, name)
        try:
            return json.loads(txt)
        except json.JSONDecodeError:
            (CACHE / name).unlink(missing_ok=True)
            time.sleep(30 * (attempt + 1))   # 429 rate limit
    raise RuntimeError(f"API failed: {url}")


def wikitext(page):
    return api({"action": "parse", "page": page, "prop": "wikitext"}, f"page_{page}.json")["parse"]["wikitext"]


SKIP_CATS = r"мәкаләләр|уенчылары|тренерлары|сезоннары|җитәкчеләре|стадионнары|тәмамланмаган"


def category_tree(root, max_depth, max_cats=600):
    """BFS over a category tree -> set of article titles."""
    pages, seen, q = set(), {root}, deque([(root, 0)])
    while q and len(seen) <= max_cats:
        cat, d = q.popleft()
        cont = None
        while True:
            params = {"action": "query", "list": "categorymembers", "cmtitle": "Төркем:" + cat, "cmlimit": "500"}
            if cont:
                params["cmcontinue"] = cont
            data = api(params, f"cat_{cat}_{cont or 0}.json".replace("/", "_"))
            for m in data["query"]["categorymembers"]:
                if m["ns"] == 0:
                    pages.add(m["title"])
                elif m["ns"] == 14 and d < max_depth:
                    sub = m["title"].split(":", 1)[1]
                    if sub not in seen and not re.search(SKIP_CATS, sub):
                        seen.add(sub)
                        q.append((sub, d + 1))
            cont = data.get("continue", {}).get("cmcontinue")
            if not cont:
                break
    print(f"  category {root}: {len(seen)} categories, {len(pages)} pages", file=sys.stderr)
    return pages


def strip_paren(t):
    return re.sub(r"\s*\(.*?\)\s*", " ", t).strip()


def links(text):
    """[[target|label]] -> label (or target)."""
    out = []
    for m in re.finditer(r"\[\[([^\]|]+)(?:\|([^\]]+))?\]\]", text):
        out.append(strip_paren(m.group(2) or m.group(1)).strip())
    return out


def clean(vals):
    seen, out = set(), []
    for v in vals:
        v = re.sub(r"\s+", " ", v.replace("«", "").replace("»", "")).strip(" .,;:")
        if not v or re.search(r"[A-Za-z0-9№]", v) or v.lower() in seen:
            continue
        seen.add(v.lower())
        out.append(v)
    return out


# ----------------------------------------------------------------- slots
def famous_person():
    titles = category_tree("Татар_сәнгать_эшлеклеләре", 3) | category_tree("Сәнгать_эшлеклеләре", 2)
    name = re.compile(rf"^[{CYR_UP}][{CYR_LO}]+(?:-[{CYR_UP}{CYR_LO}][{CYR_LO}]+)?"
                      rf"(?: [{CYR_UP}][{CYR_LO}]+(?:-[{CYR_UP}][{CYR_LO}]+)?){{1,2}}$")
    return sorted(clean(strip_paren(t) for t in titles if name.match(strip_paren(t))))


def sport_team():
    titles = (category_tree("Татарстан_спорт_клублары", 3) | category_tree("Россия_хоккей_клублары", 1)
              | category_tree("Россия_футбол_клублары", 1))
    # category pages also list players: keep only articles titled «Name (… клубы …)» + known clubs without parens
    known = {"УНИКС", "Рубин", "Ак Барс", "Зенит-Казан", "Динамо-Казан", "Алнас", "Нефтехимик", "КАМАЗ",
             "Барс Канатлары", "Синтез", "Нефтяник"}
    vals = [strip_paren(t) for t in titles if re.search(r"\(.*клуб", t) or strip_paren(t) in known]
    vals = [v for v in vals if not re.search(r"клубы|клублары|стадионы|исемлеге|сезоны| — ", v)]
    return sorted(clean(vals))


KIN_SKIP = {"ата", "ана", "турун", "тудыка", "башкода", "кодача", "үги кыз", "үги ул"}
KIN_P1 = {"ир": "ирем", "хатын": "хатыным", "ул": "улым", "кыз": "кызым", "онык": "оныгым", "эне": "энем",
          "сеңел": "сеңлем", "килен": "киленем", "кияү": "кияүем", "кәләш": "кәләшем", "каенана": "каенанам",
          "каената": "каенатам", "балдыз": "балдызым", "каенеш": "каенешем", "баҗа": "баҗам"}


def contact():
    """kinship terms (Үрнәк:Гаилә navbox of the Туганлык article) + sample of Tatar first names.
    Ambiguous bare words (ир, кыз, ул …) are given in 1sg possessive form: ~ marks it for the generator."""
    kin = []
    for w in links(wikitext("Үрнәк:Гаилә")):
        w = w.lower()
        if w in KIN_SKIP or "туганлык" in w or "гаилә" in w or ":" in w:
            continue
        kin.append("~" + KIN_P1[w] if w in KIN_P1 else w)
    kin += ["әни", "әти", "~әнием", "~әтием", "~дустым", "~әбием", "~бабаем", "~абыем", "~апам", "~сеңлем", "күрше",
            "начальник", "укытучы"]
    src = json.load(open(CC0 / "person.json", encoding="utf-8"))
    rng = random.Random(1)
    names = rng.sample(src["person_name_tatar_male"], 60) + rng.sample(src["person_name_tatar_female"], 60)
    return clean(kin) + clean(names)


def dish():
    t = wikitext("Татар_милли_ризыклары")
    sec = t[t.index("=== Ризыклар"):t.index("=== Эчемлекләр")]   # drinks are not dishes
    vals = []
    for line in sec.splitlines():
        if line.startswith("*"):
            vals += links(line)
    drop = {"татлы", "карта", "ипи", "каймак", "катык", "чәй"}   # too generic / not a dish name
    return clean(v[0].lower() + v[1:] for v in vals if v.lower() not in drop)


def grocery_item():
    s = fetch("https://www.azatliq.org/a/29186639.html", "azatliq_29186639.html")
    body = re.search(r'class="[^"]*wsw[^"]*"[^>]*>(.*?)</div>\s*</div>', s, re.S).group(1)
    lines = [l.strip() for l in html.unescape(re.sub(r"<[^>]+>", "\n", body)).split("\n") if l.strip()]
    vals = []
    for i, l in enumerate(lines[:-1]):
        if lines[i + 1].startswith("–") and re.fullmatch(rf"[{CYR_UP}{CYR_LO} ]+", l):
            vals.append(l.lower())
    vals = [v for v in vals if v not in {"аш"}]
    extra = ["каймак", "катык", "май", "он", "суган", "алма", "кишер", "помидор", "кыяр", "макарон", "кефир",
             "туң май", "ак кәбестә", "чикләвек", "йөзем", "банан", "лимон", "сосиска", "колбаса", "печенье",
             "шоколад", "конфет", "ярма", "солы", "үсемлек мае", "минераль су", "сок", "сарымсак", "борыч"]
    return clean(vals + extra)


def holiday():
    t = wikitext("Татарстан_Республикасы_бәйрәмнәре")
    vals = []
    for line in t.splitlines():                       # table "Исеме" column
        if line.startswith("|") and not line.startswith(("|-", "|}", "| rowspan")) and "[[" not in line[:3]:
            cell = line[1:].strip()
            if cell and not re.match(r"\d", cell) and len(cell.split()) <= 5 and "|" not in cell:
                vals.append(cell)
    for v in links(t):
        if v.startswith(("Ураза", "Корбан")):
            vals.append(v.split(",")[0])
    sec = t[t.index("== Башка бәйрәм"):t.index("== Истәлекле")]
    vals += [v for v in links(sec) if not v.startswith(("Файл", "Габдулла"))]
    vals = ["Сабантуй" if v == "Сабан туе" else v for v in vals]
    extra = ["Яңа ел", "туган көн", "Мәүлид", "Нардуган", "Җиңү көне", "Сигезенче март", "Укытучылар көне",
             "Ватанны саклаучылар көне", "Балаларны яклау көне", "Белем көне", "никах", "туй", "юбилей",
             "Әниләр көне", "Пасха", "Раштуа", "Кадер кичәсе", "Мигъраҗ кичәсе"]
    return clean(vals + extra)


LANDMARK_KEYS = ("музее", "музей", "һәйкәле", "мәгарәсе", "комплексы", "мәчете", "сыны", "пирамидасы",
                 "гыйбадәтханәсе", "манарасы", "манара", "сарае", "капка", "пулат", "төрбәсе", "күле", "кирмәне",
                 "тыюлыгы", "пассажы", "имәне", "тегермәне", "тораташлары", "шәһәрлеге", "мунчасы", "коесы",
                 "Колизей", "Стоунһендж", "Куштау", "Монблан", "Вембли", "Сфинкс", "Ак пулат", "Кара пулат")
LANDMARK_DROP = ("Мәчет", "Мөзәй", "Хәтер тамгасы", "Туристик", "Кунакханә", "Шәһәр панорамасы", "Мәхәббәт")


def landmark():
    src = json.load(open(CC0 / "places.json", encoding="utf-8"))["osm_world_tourism"]
    vals = [strip_paren(v).strip("«»") for v in src if isinstance(v, str)]
    vals = [v for v in vals if any(k in v for k in LANDMARK_KEYS) and not v.startswith(LANDMARK_DROP)]
    own = ["Казан Кремле", "Кол Шәриф мәчете", "Сөембикә манарасы", "тимер юл вокзалы", "аэропорт",
           "Миллениум күпере", "Казан Арена", "Кабан күле", "Иске татар бистәсе", "Зөя утравы", "Болгар",
           "Кремль яры", "Горки паркы", "Үзәк стадион", "автовокзал", "елга порты", "Казан кирмәне"]
    return clean(own + vals)


SLOTS = {"famous_person": famous_person, "sport_team": sport_team, "contact": contact, "dish": dish,
         "grocery_item": grocery_item, "holiday": holiday, "landmark": landmark}


def main():
    global REFRESH
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("slots", nargs="*", default=list(SLOTS))
    a = ap.parse_args()
    REFRESH = a.refresh
    OUT.mkdir(parents=True, exist_ok=True)
    for s in a.slots:
        vals = SLOTS[s]()
        (OUT / f"{s}.txt").write_text("\n".join(vals) + "\n", encoding="utf-8")
        print(f"{s}: {len(vals)} values -> {OUT / (s + '.txt')}")


if __name__ == "__main__":
    main()
