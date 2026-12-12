# Template writing guidelines (Russian templates → later translated to Tatar)

## File format
`templates/<topic>.csv`, UTF-8, header exactly:
```
id,topic,intent,style,template_ru,template_tt,comment
```
- `id`: `<topic>_0001`, … (renumbered on merge anyway)
- `topic`, `intent`: must exist in `topics.yaml`
- `style`: one of `cmd, question, polite, wake, indirect, colloquial, long` (see `topics.yaml`)
- `template_ru`: the utterance; `template_tt`: leave empty unless a ready translation exists
- `comment`: optional, e.g. a note for the translator
- Quote fields with commas properly (use Python `csv` module to write).

## Slots
- Syntax: `{slot_name=пример}`, slot names only from `slots.yaml`.
- The example is inflected the way Russian grammar needs in that sentence:
  `Позвони {contact=маме}`, `Какая погода в {city=Казани}?`, `Включи песню {song=Туган тел}`.
- Vary the examples (do not always use the first one from slots.yaml), prefer
  Tatarstan-relevant ones (Казань, Челны, Тукай, татарские певцы, эчпочмак…).
- Use 0–3 slots per template. About 20–30% of templates may have no slots at all.
- Do not invent new slots; if something is not covered, write it as plain text.
- Wake-word style: start with `{assistant_name=Алиса}, …`.

## What makes a good template
- It is something a real person would *say* aloud to a voice assistant
  (Алиса / Siri / Маруся / ChatGPT voice mode). Spoken register, not written.
- Diversity: different verbs (включи / врубай / поставь / запусти / можешь включить…),
  word orders, sentence lengths (1–25 words), questions vs commands, ты/вы,
  polite vs blunt, adults/kids/elderly speakers, self-corrections
  («поставь будильник на семь, нет, на восемь»), two actions in one utterance.
- Avoid near-duplicates differing by one word that a slot would cover.
- Easy to translate into Tatar: avoid untranslatable Russian puns and
  brand-specific slang; no profanity; no politics.
- Numbers: write as words or digits like people say them, but prefer slots
  (`{time=}`, `{number=}`, `{duration=}`) — the numbers will be generated.
- End with `.` / `?` / `!` naturally; start with a capital letter.

## Tatar translation (`template_tt`)
- Translate the *meaning and register*, not word by word: it must sound like
  what a Tatar speaker would actually say to a voice assistant. Cyrillic Tatar
  with ә ө ү җ ң һ. Keep ты/вы as син/сез. Common loanwords that Tatars really use
  (телефон, интернет, такси, плейлист) are fine; colloquial fillers like
  инде, әле, бит, яме, әйдә, ну, короче are fine in `colloquial`.
- Slots: `{slot:form=пример}` — the same slot names as in `template_ru`
  (same count, any order). `form` is one of
  `nom gen dat acc loc abl attr` (`attr` = -дагы/-дәге, «Казандагы»);
  `:nom` may be omitted. The example is the Tatar value already in that form:
  `{contact:dat=әнигә} шалтырат`, `{city:loc=Казанда} һава торышы нинди?`,
  `{song:acc=«Туган тел»не} куй`, `{topic=яз} турында шигырь яз`.
  Slot values are stored in nominative, the generator adds the ending,
  so never glue text to a slot (`{city}дагы` ✗ → `{city:attr=Казандагы}` ✓).
- Phrase slots keep their own fixed shape and take no form:
  `reminder_action` = infinitive («дару эчәргә»), `relative_time` = ablative
  phrase («ун минуттан»), `message_text`, `phrase`, `quote`, `note_text`,
  `search_query`, `symptom`, `math_expr` = as said.
  Time/number slots (`time`, `date`, `duration`, `number`, `temperature`,
  `money_amount`, `percent`) do take a form: `{time:dat=сәгать җидегә}`.
- If a Russian slot does not make sense in Tatar, restructure the sentence,
  but keep all slots. Put translator doubts into `comment` prefixed `TT:`.

### Tatar slot value conventions (from the draft translation, to be confirmed)
- `language`: value is the noun phrase «татар теле», «инглиз теле» → `{language:loc=татар телендә}`.
- `day_period`: fixed adverb, no form (иртән, көндез, кичен, төнлә).
- `date`: bare «when» word (бүген, иртәгә, җомга); `:dat` for «на …», `:abl` for «с …».
  Forms on adverbs like иртәгә must be blocked or special-cased by the generator.
- `weekday`: nominative + «көнне» / «саен», or `:dat`.
- `contact`: family values already possessive (әнием, кызым, улым); possessive-ending values
  (йокы бүлмәсе, Казан Кремле, Камал театры, Корбан бәйрәме, «… режимы») need possessive-stem inflection
  (бүлмәсендә, Кремленнән).
- `number`: some templates need an ordinal (бишенче). This is flagged with `TT:`.
- `word`/`phrase`: Tatar values by default. Rows flagged `TT:` (direction flips) need Russian values.
- Titles go in «», and the ending sits after the closing quote: `{song:acc=«Туган тел»не}`.
