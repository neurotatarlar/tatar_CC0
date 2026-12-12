# Synthetic voice-assistant command corpus (Tatar)

About 100k Tatar sentences that sound like voice commands and questions to an AI assistant
(Алиса / Сири / Салют / ChatGPT voice). They are generated from templates and slot lists, in the
spirit of the main tatar_CC0 generator, and checked for grammar with an LLM.

## Layout

| Path | What |
|---|---|
| `topics.yaml` | 31 request types (topics) with intents, sentence shares (sum = 100k) and style mix |
| `slots.yaml` | Slot inventory with Russian examples |
| `templates/<topic>.csv` | About 3,650 templates: Russian `template_ru` with `{slot=пример}` and Tatar `template_tt` with `{slot:form=пример}` |
| `templates_cc0/tatar_cc0.csv` | tatar_CC0 `data/templates/themes.json` templates, imported and fixed by `scripts/import_cc0.py` |
| `data/slots_tt.yaml` | Tatar slot values; also pulls lists from `../data/slots` (tatar_CC0) |
| `data/slots_tt_lists/*.txt` | Lists built from tt.wikipedia, Azatliq and OSM by `scripts/fetch_slot_lists.py` |
| `GUIDELINES.md` | Rules for writing and translating templates; Tatar slot-form conventions |
| `reference/superminor.csv` | RU/TT LLM instructions used for the text_tasks / translation / creative templates |
| `results/` | Final corpus and review samples |

## Pipeline

```bash
python3 scripts/validate.py                       # templates vs topics/slots; Tatar slot checks
python3 scripts/import_cc0.py                     # tatar_CC0 templates -> templates_cc0/ (with fixes)
python3 -I scripts/fetch_slot_lists.py            # (optional) rebuild slot lists from the web
python3 scripts/tatar_morph.py                    # inflection self-test
python3 scripts/generate.py --total 103000 --seed 100 --out out/corpus_100k
CEREBRAS_API_KEY=... python3 scripts/llm_check.py out/corpus_100k --batch 40 --tpm 100000
python3 scripts/finalize.py out/corpus_100k       # -> 100k final + 2 stratified samples of 500
python3 scripts/samples_to_xlsx.py out/corpus_100k
```

- **`generate.py`** fills templates by topic share. It uses each slot-free template once and cycles through slot
  templates until every topic reaches its target; if a topic runs out of unique sentences, the shortfall goes to
  the other topics. Coherence rules reject «сумны сумга», «метрны килограммга», a range like «уннан өчкә»,
  a value repeated by the template text, and the same value twice in one sentence. Digits are written as words.
- **`tatar_morph.py`** handles Tatar case and possessive endings: vowel harmony, including Russian loans
  (тарифы, кофены, Даниягә); devoicing (Петербургта); ablative after nasals (Казаннан); izafet possessives
  (йокы бүлмәсендә, гарәп телендә); 1sg possessive values marked with `~` (кызыма); ordinals.
- **`llm_check.py`** asks qwen-3.8-27b on Cerebras (`scripts/grammar_prompt.txt`) to accept or reject each
  sentence with a short reason. Rejected sentences go to `*.rejected.csv` with their template. About 3% are
  rejected; roughly half of those are real slot or template problems and half are false alarms.

## Results (`results/`)

| File | What |
|---|---|
| `corpus_100k.txt` | 100,000 final sentences, one per line (102,995 generated, 2.3% rejected by the LLM check) |
| `corpus_100k.jsonl.gz` | The same with id, topic, intent, style, template and slot substitutions |
| `corpus_100k.rejected.csv` | Rejected sentences with the model's reason and the template that produced them |
| `corpus_100k.sample_{1,2}.csv`, `corpus_100k_samples.xlsx` | Two disjoint 500-sentence review samples, stratified by topic, in the reviewers' form (tab `key` maps rows to templates) |
| `templates_all.csv` | All Russian + Tatar templates in one table, for review in a spreadsheet |
