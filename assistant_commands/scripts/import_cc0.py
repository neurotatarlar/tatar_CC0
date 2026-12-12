#!/usr/bin/env python3
"""Import tatar_CC0 Tatar templates (reference/tatar_CC0_themes.json) into templates_cc0/tatar_cc0.csv,
mapping themes to our topics and fixing known template errors.

Usage: python3 scripts/import_cc0.py
"""
import csv, json, re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COLS = ["id", "topic", "intent", "style", "template_ru", "template_tt", "comment"]

THEME_TOPIC = {
    "assistant_common": "chitchat", "web_search": "web_search", "navigation_maps": "navigation_maps",
    "telecom_support": "appointments_services", "banking_payments": "finance_banking",
    "ecommerce_delivery": "shopping_delivery", "appointments_services": "appointments_services",
    "transport_travel": "transport_travel", "media_entertainment": "music", "smart_home": "smart_home",
    "reminders_alarms": "reminders_todo_notes", "messaging_social": "messaging", "weather_time_news": "weather",
    "account_profile": "device_apps_settings", "call_center_general": "appointments_services",
    "books_literature": "audio_books_podcasts_radio", "film_series_catalog": "video_tv", "music_catalog": "music",
    "finance_markets": "finance_banking", "language_learning": "translation_language",
    "local_discovery": "knowledge_qa",
}
INTENT_TOPIC = {  # finer overrides
    ("assistant_common", "ask_help"): "assistant_control", ("assistant_common", "repeat"): "assistant_control",
    ("assistant_common", "clarify"): "assistant_control", ("assistant_common", "stop_cancel"): "assistant_control",
    ("web_search", "price_query"): "shopping_delivery", ("web_search", "compare"): "shopping_delivery",
    ("weather_time_news", "time_query"): "time_date_calendar", ("weather_time_news", "date_query"): "time_date_calendar",
    ("weather_time_news", "news_query"): "news_sports",
}

# (pattern, replacement) applied in order; replacement None = drop template
FIXES = [
    # 1. "дип сорау җибәр" means "send a question" — wrong for a dictated message
    (r"«\{short_message_text\}» дип сорау җибәр", "«{short_message_text}» дип яз"),
    (r"— сорау җибәр әле, зинһар", "— дип язып җибәр әле, зинһар"),
    (r"— сорау җибәр\.", "— дип хәбәр ит."),
    (r"болай диеп сорау җибәр:", "болай дип хәбәр ит:"),
    (r"болай диеп яз:", "болай дип яз:"),
    # 4. "{date} урынына {date}": target must be dative, values are drawn distinct by the generator
    (r"\{date\} урынына \{date\}", "{date} урынына {date:dat}"),
    (r"\{time\} урынына \{time\}", "{time} урынына {time:dat}"),
    # 5. possessive after genitive: Шәмсегөлнең яраткан җырын
    (r"яраткан \{media_type:acc\}", "яраткан {media_type:p3acc}"),
    (r"\{singer_tatar:gen\} \{song:acc\}", "{singer_tatar:gen} {song} җырын"),
    (r"\{company:gen\} \{tariff:dat\}", "{company:gen} {tariff:p3dat}"),
    (r"\{company:gen\} \{service\} өчен", "{company:gen} {service} хезмәте өчен"),
    # glued suffixes -> rephrase
    (r"кайсысы яхшырак \{(\w+)\}мы әллә \{\1\}мы", r"кайсысы яхшырак: {\1} яки {\1}"),
    (r"«\{nearby_place\} А»", None),
    # old pre-inflected time values -> our nominative time list
    (r"\{time\}(?! урынына| итеп| тирәсендә)", "{time:loc}"),
    (r"\{amount\}", "{money_amount}"),
    (r"\{topic\} сүзен", "{word} сүзен"),
    (r"\{message_platform_loc\}", "{message_platform:loc}"),
    (r"\{product\} белән \{order_item\} кирәкме", None),   # compares unrelated things
    (r"\{city:loc\} сүзен килеш белән күрсәт", "{city} сүзен килешләр буенча төрләндер"),
]


def fix(s):
    if re.search(r"[A-Za-z]", re.sub(r"\{[^}]*\}", "", s)):   # Latin text (Telegram-да …) not allowed in CV
        return None
    for pat, rep in FIXES:
        if re.search(pat, s):
            if rep is None:
                return None
            s = re.sub(pat, rep, s)
    return s


QWORDS = ("кем", "нәрсә", "кайда", "кайчан", "кайсы", "ничек", "күпме", "ничә", "нинди", "нигә", "ни өчен")


def style(s):
    low = re.sub(r"\{[^}]*\}", "", s).lower()
    if "{assistant_name" in s:
        return "wake"
    if s.rstrip().endswith("?") or any(w in low.split() for w in QWORDS) or re.search(r"\w(мы|ме)\b", low):
        return "question"
    if "зинһар" in low:
        return "polite"
    if len(low.split()) > 10:
        return "long"
    return "cmd"


def main():
    src = ROOT.parent / "data/templates/themes.json"
    if not src.exists():
        src = ROOT / "reference/tatar_CC0_themes.json"
    themes = json.load(open(src, encoding="utf-8"))["themes"]
    out = ROOT / "templates_cc0/tatar_cc0.csv"
    out.parent.mkdir(exist_ok=True)
    rows, dropped, fixed = [], 0, 0
    for th, body in themes.items():
        for intent, lst in body["intents"].items():
            if intent == "spoken_actions":      # bare statements («Абзый түли»), not requests to an assistant
                dropped += len(lst)
                continue
            for s in lst:
                f = fix(s)
                if f is None:
                    dropped += 1
                    continue
                fixed += f != s
                topic = INTENT_TOPIC.get((th, intent), THEME_TOPIC[th])
                rows.append({"id": f"cc0_{len(rows) + 1:04d}", "topic": topic, "intent": f"cc0:{th}.{intent}",
                             "style": style(f), "template_ru": "", "template_tt": f,
                             "comment": "tatar_CC0" + ("; fixed" if f != s else "")})
    with open(out, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, COLS)
        w.writeheader()
        w.writerows(rows)
    print(f"imported {len(rows)} templates ({fixed} fixed, {dropped} dropped) -> {out}")


if __name__ == "__main__":
    main()
