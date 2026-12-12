"""Tatar noun inflection for slot filling (rule-based, based on tatar_CC0 with fixes).

Forms: nom gen dat acc loc abl attr, possessive 3rd person p3 + p3gen p3dat p3acc p3loc p3abl,
ordinal (for numerals).

Fixes vs tatar_CC0 generate_sentences.py:
  * word-final б в г д ж are devoiced in loanwords -> voiceless suffix (Петербургта, not Петербургда)
  * ablative after nasals м н ң is -нан/-нән (Казаннан)
  * possessive forms (Шәмсегөлнең яраткан җырын), so templates no longer need {x:acc} after a genitive
"""
import re

BACK = set("аоуыя")       # я/ю/ё in loanwords behave back by default
FRONT = set("әөүеиэ")
VOWELS = BACK | FRONT | set("юё")
VOICELESS = set("пфктсшщчцхһ") | set("бвгдж")   # final б в г д ж are pronounced devoiced
NASAL = set("мнң")
POSS_ENDINGS = ("урамы", "тыкрыгы", "юлы", "проспекты", "мәйданы", "станциясе", "бистәсе", "авылы",
                "үзәге", "йорты", "залы", "бүлмәсе", "театры", "бәйрәме", "режимы", "исемлеге",
                "кремле", "мәчете", "тарифы", "хезмәте", "көне", "елы", "музее", "күле", "елгасы")
CASES = {"nom", "gen", "dat", "acc", "loc", "abl", "attr"}
FORMS = CASES | {"p3", "p3gen", "p3dat", "p3acc", "p3loc", "p3abl", "ordinal"}


def _split(phrase):
    """prefix, last word, trailing closing quote/bracket (endings go after »)."""
    m = re.match(r"^(.*?)([^\s]+?)([»\")]*)$", phrase.strip(), re.S)
    pre, tok, tail = m.groups()
    return pre, tok, tail


NEUTRAL = set("еи")   # in Russian loans е/и do not decide harmony: тариф -> тарифы, кофе -> кофены
LOANS_FRONT = {"кремле", "кремль"}
LOANS_BACK = {"интернет", "билет", "плейлист", "сервис", "чек", "телефон", "лифт", "кредит", "министр", "принтер", "миксер", "кефир", "фильм", "сериал"}


def _front(tok):
    t = tok.lower().rstrip("»\")")
    if t in ORD_IRREG:                       # numerals are native words
        return ORD_IRREG[t].endswith("че")
    if t in LOANS_BACK:
        return False
    if t in LOANS_FRONT or t.endswith("ь") or t.endswith(("ия", "ие")):   # Даниягә, географиягә
        return True
    if re.search(r"[әөүҗңһ]", t):          # native Tatar word: е/и are front
        neutral = set()
    else:
        neutral = NEUTRAL
    word = re.sub(r"[^а-яёәөүҗңһ]", "", t)
    only_neutral = word and all(c not in VOWELS or c in NEUTRAL for c in word)
    cons = "бвгджзйклмнпрстфхцчшщ"
    if neutral and only_neutral and (re.match(f"[{cons}]{{2}}", word) or re.search(f"[{cons}]{{2}}$", word)
                                     or re.search(r"[вфцщжь]", word)):
        return False                       # е/и-only Russian loan with consonant cluster: плейлист, клиент, лифт
    seen_neutral = False
    for ch in reversed(t):
        if ch in neutral:
            seen_neutral = True
            continue
        if ch in FRONT:
            return True
        if ch in BACK or ch in "юё":
            return False
    return seen_neutral   # only е/и (кеше, кибет) -> front


def _last_letter(tok):
    t = tok.lower().rstrip("ьъ»\")")
    return t[-1] if t else ""


NOT_POSS = {"ярты", "чаллы"}


def is_possessive(tok, prev=""):
    """tok = last word; prev = preceding words (izafet «елга порты», «гарәп теле» -> possessive)."""
    t = tok.lower()
    if t.endswith(POSS_ENDINGS) or (len(t) >= 4 and t.endswith(("сы", "се")) and t[-3] in VOWELS):
        return True
    return bool(prev.strip()) and tok[:1].islower() and t.endswith(("ы", "е")) and t not in NOT_POSS \
        and t not in ORD_IRREG and not t.endswith(("нче", "нчы")) \
        and not (t.endswith(("ле", "лы")) and len(t) > 3 and t[-3] not in VOWELS)   # adjectives: тәмле, акыллы


def _soft(tok):
    return tok.lower().endswith("ь")


def suffix_case(tok, case, poss=None, prev=""):
    """Return tok + case suffix."""
    if case == "nom":
        return tok
    f = _front(tok) or _soft(tok)
    last = _last_letter(tok)
    poss = is_possessive(tok, prev) if poss is None else poss
    vowel_end = last in VOWELS
    vl = last in VOICELESS
    nasal = last in NASAL
    a = "ә" if f else "а"
    if case == "gen":
        return tok + ("нең" if f else "ның")
    if case == "acc":
        return tok + ("н" if poss else ("не" if f else "ны"))
    if case == "dat":
        if poss:
            return tok + "н" + a
        return tok + (("к" if vl else "г") + a)
    if case == "loc":
        if poss:
            return tok + "нд" + a
        return tok + (("т" if vl else "д") + a)
    if case == "abl":
        if poss:
            return tok + "нн" + a + "н"
        if nasal:
            return tok + "н" + a + "н"
        return tok + (("т" if vl else "д") + a + "н")
    if case == "attr":
        return suffix_case(tok, "loc", poss, prev) + ("ге" if f else "гы")
    raise ValueError(case)


def possess3(tok):
    """3rd person possessive: җыр -> җыры, бүлмә -> бүлмәсе, китап -> китабы."""
    if is_possessive(tok):
        return tok
    f = _front(tok) or _soft(tok)
    last = _last_letter(tok)
    if last in VOWELS:
        return tok + ("се" if f else "сы")
    stem = tok
    nvow = sum(1 for c in tok.lower() if c in VOWELS)
    if nvow >= 2 and stem[-1] in "кп" and stem[-2].lower() in VOWELS:
        stem = stem[:-1] + {"к": "г", "п": "б"}[stem[-1]]
    if stem.endswith("ь"):
        stem = stem[:-1]
    return stem + ("е" if f else "ы")


ORD_IRREG = {"бер": "беренче", "ике": "икенче", "өч": "өченче", "дүрт": "дүртенче", "биш": "бишенче",
             "алты": "алтынчы", "җиде": "җиденче", "сигез": "сигезенче", "тугыз": "тугызынчы", "ун": "унынчы",
             "егерме": "егерменче", "утыз": "утызынчы", "кырык": "кырыгынчы", "илле": "илленче",
             "алтмыш": "алтмышынчы", "җитмеш": "җитмешенче", "сиксән": "сиксәненче", "туксан": "туксанынчы",
             "йөз": "йөзенче", "мең": "меңенче", "унике": "уникенче", "унбер": "унберенче"}


def ordinal(tok):
    t = tok.lower()
    if t in ORD_IRREG:
        return ORD_IRREG[t]
    f = _front(tok)
    if _last_letter(tok) in VOWELS:
        return tok + ("нче" if f else "нчы")
    return tok + ("енче" if f else "ынчы")


def inflect(phrase, form):
    if form in (None, "", "nom"):
        return phrase
    if form not in FORMS:
        raise ValueError(f"unsupported form {form}")
    pre, tok, tail = _split(phrase)
    if tail:                      # «Туган тел» -> «Туган тел»не : harmony from the title, ending after quote
        word = tok
        if form.startswith("p3"):
            raise ValueError("p3 of quoted title")
        if form == "ordinal":
            raise ValueError("ordinal of quoted title")
        return pre + tok + tail + suffix_case(word, form)[len(word):]
    if form == "ordinal":
        return pre + ordinal(tok)
    if form.startswith("p3"):
        p = possess3(tok)
        case = form[2:] or "nom"
        return pre + suffix_case(p, case, poss=True)
    return pre + suffix_case(tok, form, prev=pre)


if __name__ == "__main__":
    tests = [("Санкт-Петербург", "loc", "Санкт-Петербургта"), ("Казан", "abl", "Казаннан"),
             ("Казан", "loc", "Казанда"), ("җыр", "p3acc", "җырын"), ("китап", "p3", "китабы"),
             ("бүлмә", "p3loc", "бүлмәсендә"), ("йокы бүлмәсе", "loc", "йокы бүлмәсендә"),
             ("Казан Кремле", "abl", "Казан Кремленнән"), ("әни", "dat", "әнигә"), ("Марат", "dat", "Маратка"),
             ("«Туган тел»", "acc", "«Туган тел»не"), ("биш", "ordinal", "бишенче"), ("алты", "ordinal", "алтынчы"),
             ("кырык", "ordinal", "кырыгынчы"), ("Тукай урамы", "attr", "Тукай урамындагы"),
             ("стандарт тариф", "p3dat", "стандарт тарифына"), ("Мәскәү", "loc", "Мәскәүдә"),
             ("Уфа", "abl", "Уфадан"), ("тугыз", "loc", "тугызда"), ("Әлмәт", "dat", "Әлмәткә"),
             ("сәгать җиде", "dat", "сәгать җидегә"), ("кофе", "acc", "кофены"), ("унике", "dat", "уникегә"), ("Дания", "dat", "Даниягә"), ("«Баллы география»", "dat", "«Баллы география»гә"), ("гарәп теле", "loc", "гарәп телендә"), ("елга порты", "dat", "елга портына"), ("Яр Чаллы", "loc", "Яр Чаллыда"), ("җиденче ярты", "loc", "җиденче яртыда"), ("сәгать җиде", "loc", "сәгать җидедә"), ("Татар радиосы", "abl", "Татар радиосыннан"), ("плейлист", "p3acc", "плейлистын"), ("клиент", "dat", "клиентка"), ("кибет", "loc", "кибеттә"), ("сигез", "dat", "сигезгә"), ("ун ике", "ordinal", "ун икенче"), ("кеше", "dat", "кешегә"), ("интернет", "loc", "интернетта"), ("проспект", "loc", "проспектта"), ("Тинчурин театры", "loc", "Тинчурин театрында")]
    bad = 0
    for w, f, exp in tests:
        got = inflect(w, f)
        if got != exp:
            bad += 1
            print("FAIL", w, f, got, "!=", exp)
    print(f"{len(tests) - bad}/{len(tests)} ok")
