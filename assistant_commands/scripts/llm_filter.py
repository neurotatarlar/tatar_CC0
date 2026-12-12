#!/usr/bin/env python3
"""Flag sentences with typos / orthographic errors using an LLM.

usage: llm_filter.py [--input CSV] [--output CSV] [--provider cerebras|gemini] [--model NAME]
                     [--batch 40] [--workers 8] [--tpm 190000] [--rpm 700] [--limit N]
Reads --input (default out/all_sentences.csv, needs a "sentence" column), writes:
  work/llm_verdicts.<provider>.jsonl   cache, one verdict per sentence (resumable, shared by inputs)
  --output (default out/all_sentences.checked.csv): input columns + llm_ok, llm_issue, llm_model
Requests are paced to stay under --tpm tokens and --rpm requests per minute
(token use is measured from each response).
Keys: CEREBRAS_API_KEY (environment) for cerebras, default model qwen-3.8-27b;
      GEMINI_API_KEY (environment or ~/Downloads/ocr_pipeline/.env) for gemini.
Code-switching and conversational style are explicitly allowed.
"""
import argparse
import csv
import json
import os
import ssl
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from pathlib import Path

import requests
import truststore
from requests.adapters import HTTPAdapter

HERE = Path(__file__).resolve().parent.parent
ENV = Path(os.environ.get("GEMINI_ENV_FILE", str(HERE / ".env")))
API = "https://generativelanguage.googleapis.com/v1beta"
CEREBRAS = "https://api.cerebras.ai/v1"

PROMPT = """You are a native-speaker proofreader of literary Tatar (Cyrillic script).
The sentences below will be read aloud by volunteers for a speech corpus.
For each sentence decide whether it contains a spelling or orthographic error.

Mark ok=false ONLY for:
- misspelled words, typos, missing / extra / swapped letters;
- Russian letters used instead of Tatar ones or vice versa (у/ү, о/ө, а/ә, н/ң, ж/җ, х/һ, е/э), e.g. "куп" for "күп";
- words wrongly glued together or split apart, stray letters or syllables;
- garbled, truncated or ungrammatical text that a reader would stumble over.

These are NOT errors (keep ok=true):
- Russian or other foreign words and phrases mixed into Tatar (code-switching);
- conversational, colloquial or spoken style, slang, interjections, contractions
  ("карале", "әйдә", "ну", "беләмсең"), dialectal but recognisable forms;
- proper names and foreign names in any spelling;
- numbers written out as words; stylistic or punctuation choices.

When unsure, prefer ok=true. Give "issue" as a short note naming the wrong
word (empty string when ok=true).

Sentences (id<TAB>text):
"""

SCHEMA = {
    "type": "ARRAY",
    "items": {
        "type": "OBJECT",
        "properties": {
            "id": {"type": "INTEGER"},
            "ok": {"type": "BOOLEAN"},
            "issue": {"type": "STRING"},
        },
        "required": ["id", "ok", "issue"],
    },
}

OBJ_SCHEMA = {   # OpenAI-style strict schema (top level must be an object)
    "type": "object",
    "properties": {"verdicts": {"type": "array", "items": {
        "type": "object",
        "properties": {"id": {"type": "integer"}, "ok": {"type": "boolean"}, "issue": {"type": "string"}},
        "required": ["id", "ok", "issue"], "additionalProperties": False}}},
    "required": ["verdicts"], "additionalProperties": False,
}

def api_key(provider):
    if provider == "cerebras":
        return os.environ.get("CEREBRAS_API_KEY") or sys.exit("set CEREBRAS_API_KEY")
    if os.environ.get("GEMINI_API_KEY"):
        return os.environ["GEMINI_API_KEY"]
    for line in ENV.read_text().splitlines():
        if line.startswith("GEMINI_API_KEY="):
            return line.split("=", 1)[1].strip().strip('"\'')
    sys.exit(f"GEMINI_API_KEY not found in environment or {ENV}")

def session(key, provider):
    # the network path re-signs TLS; trust the macOS keychain like curl does
    ctx = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    class Adapter(HTTPAdapter):
        def init_poolmanager(self, *a, **k):
            k["ssl_context"] = ctx
            return super().init_poolmanager(*a, **k)
    s = requests.Session()
    s.mount("https://", Adapter(pool_maxsize=32))
    if provider == "cerebras":
        s.headers["Authorization"] = f"Bearer {key}"
    else:
        s.headers["x-goog-api-key"] = key
    return s

def pick_model(s):
    r = s.get(f"{API}/models", params={"pageSize": 1000}, timeout=60)
    r.raise_for_status()
    names = [m["name"].split("/", 1)[1] for m in r.json()["models"]
             if "generateContent" in m.get("supportedGenerationMethods", [])]
    pro = sorted((n for n in names if n.startswith("gemini-") and "-pro" in n
                  and not any(x in n for x in ("tts", "image", "vision", "exp"))), reverse=True)
    stable = [n for n in pro if "preview" not in n]
    return (stable or pro or names)[0]

class RateLimiter:
    """Sliding 60 s window over tokens and requests; tokens are estimated before a
    request and corrected with the real usage afterwards."""
    def __init__(self, tpm, rpm):
        self.tpm, self.rpm = tpm, rpm
        self.events = []            # (time, tokens, is_request)
        self.avg = 7000.0           # running estimate of tokens per request
        self.lock = threading.Lock()

    def _load(self, now):
        self.events = [e for e in self.events if now - e[0] < 60]
        return sum(e[1] for e in self.events), sum(e[2] for e in self.events)

    def acquire(self):
        while True:
            with self.lock:
                now = time.time()
                tokens, reqs = self._load(now)
                if tokens + self.avg <= self.tpm and reqs < self.rpm:
                    est = self.avg
                    self.events.append((now, est, 1))
                    return est
            time.sleep(0.5)

    def settle(self, est, used):
        with self.lock:
            self.events.append((time.time(), used - est, 0))
            self.avg = 0.9 * self.avg + 0.1 * used

LIMITER = None
# Hard per-request deadline: through the WARP proxy a connection can stay
# ESTABLISHED with no data, and requests' read timeout then never fires.
HTTP_POOL = ThreadPoolExecutor(64)
DEADLINE = 240

def post_with_deadline(s, url, **kw):
    fut = HTTP_POOL.submit(s.post, url, **kw)
    try:
        return fut.result(timeout=DEADLINE)
    except FutureTimeout:
        raise RuntimeError(f"no response within {DEADLINE}s") from None

REASONING = "low"   # default effort overflows 32k output tokens on 10-40 sentences;
                    # "medium" added false positives on a sample of 80

def request_cerebras(s, model, batch):
    body = {
        "model": model,
        "messages": [{"role": "user", "content": PROMPT + "\n".join(f"{i}\t{t}" for i, t in batch)}],
        "temperature": 0,
        "max_completion_tokens": 32000,   # reasoning model: thinking counts against this
        "reasoning_effort": REASONING,
        "response_format": {"type": "json_schema",
                            "json_schema": {"name": "verdicts", "strict": True, "schema": OBJ_SCHEMA}},
    }
    est = LIMITER.acquire() if LIMITER else 0
    try:
        r = post_with_deadline(s, f"{CEREBRAS}/chat/completions", json=body, timeout=(15, 200))
    except Exception:
        if LIMITER:
            LIMITER.settle(est, est)
        raise
    used = (r.json().get("usage", {}).get("total_tokens", est) if r.ok else est)
    if LIMITER:
        LIMITER.settle(est, used)
    if r.status_code in (429, 500, 502, 503, 504):
        raise RuntimeError(f"HTTP {r.status_code}: {r.text[:200]}")
    r.raise_for_status()
    choice = r.json()["choices"][0]
    if not choice["message"].get("content"):
        raise RuntimeError(f"no content, finish_reason={choice.get('finish_reason')}")
    return json.loads(choice["message"]["content"])["verdicts"]

def request_gemini(s, model, batch):
    body = {
        "contents": [{"role": "user", "parts": [{"text": PROMPT + "\n".join(f"{i}\t{t}" for i, t in batch)}]}],
        "generationConfig": {"temperature": 0, "responseMimeType": "application/json",
                             "responseSchema": SCHEMA},
    }
    r = s.post(f"{API}/models/{model}:generateContent", json=body, timeout=300)
    if r.status_code in (429, 500, 502, 503, 504):
        raise RuntimeError(f"HTTP {r.status_code}")
    r.raise_for_status()
    text = "".join(p.get("text", "") for p in r.json()["candidates"][0]["content"]["parts"])
    return json.loads(text)

def check_batch(s, provider, model, batch):
    for attempt in range(10):
        try:
            verdicts = (request_cerebras if provider == "cerebras" else request_gemini)(s, model, batch)
            got = {v["id"]: v for v in verdicts}
            if set(got) >= {i for i, _ in batch}:
                return [got[i] for i, _ in batch]
            raise RuntimeError("missing ids in response")
        except Exception as e:  # retry with backoff
            if attempt == 9:
                raise
            print(f"  retry {attempt + 1}: {str(e)[:120]}", file=sys.stderr)
            # per-minute token quota: wait out the window
            time.sleep(65 if "429" in str(e) else min(5 * 2 ** attempt, 120))

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider", choices=["cerebras", "gemini"], default="cerebras")
    ap.add_argument("--model")
    ap.add_argument("--batch", type=int, default=40)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--tpm", type=int, default=190000, help="tokens per minute ceiling")
    ap.add_argument("--rpm", type=int, default=700, help="requests per minute ceiling")
    ap.add_argument("--input", default=str(HERE / "out/all_sentences.csv"))
    ap.add_argument("--output", default=str(HERE / "out/all_sentences.checked.csv"))
    ap.add_argument("--reasoning", default="low", help="cerebras reasoning_effort")
    ap.add_argument("--limit", type=int, help="only check the first N sentences (trial run)")
    ap.add_argument("--prompt-file", help="replace the built-in proofreading prompt (text ends before the sentences)")
    ap.add_argument("--cache", help="verdict cache path (default work/llm_verdicts.<provider>.jsonl)")
    a = ap.parse_args()

    global LIMITER
    LIMITER = RateLimiter(a.tpm, a.rpm)
    rows = list(csv.DictReader(open(a.input, encoding="utf-8")))
    if a.limit:
        rows = rows[:a.limit]
    global PROMPT
    if a.prompt_file:
        PROMPT = Path(a.prompt_file).read_text(encoding="utf-8").rstrip("\n") + "\n"
    cache_path = Path(a.cache) if a.cache else HERE / "work" / f"llm_verdicts.{a.provider}.jsonl"
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    done = {}
    if cache_path.exists():
        for line in open(cache_path, encoding="utf-8"):
            v = json.loads(line)
            done[v["sentence"]] = v
    todo = [(i, r["sentence"]) for i, r in enumerate(rows) if r["sentence"] not in done]

    global REASONING
    REASONING = a.reasoning
    s = session(api_key(a.provider), a.provider)
    model = a.model or ("qwen-3.8-27b" if a.provider == "cerebras" else pick_model(s))
    print(f"model {model}: {len(rows)} sentences, {len(done)} cached, {len(todo)} to check", file=sys.stderr)

    lock = threading.Lock()
    batches = [todo[k:k + a.batch] for k in range(0, len(todo), a.batch)]
    with open(cache_path, "a", encoding="utf-8") as cache:
        def run(batch):
            try:
                verdicts = check_batch(s, a.provider, model, batch)
            except Exception as e:   # leave it uncached; a rerun picks it up
                print(f"  batch failed, skipped: {str(e)[:120]}", file=sys.stderr)
                return
            with lock:
                for (i, text), v in zip(batch, verdicts):
                    rec = {"sentence": text, "ok": bool(v["ok"]), "issue": v.get("issue", ""), "model": model}
                    done[text] = rec
                    cache.write(json.dumps(rec, ensure_ascii=False) + "\n")
                cache.flush()
                progress[0] += len(batch)
                print(f"  {progress[0]}/{len(todo)} checked, ~{LIMITER.avg:.0f} tokens/request", file=sys.stderr)
        progress = [0]
        with ThreadPoolExecutor(a.workers) as ex:
            list(ex.map(run, batches))

    missing = [r for r in rows if r["sentence"] not in done]
    if missing:
        sys.exit(f"{len(missing)} sentences still unchecked -- rerun to resume")
    with open(a.output, "w", encoding="utf-8", newline="") as f:
        cols = list(rows[0].keys()) + ["llm_ok", "llm_issue", "llm_model"]
        w = csv.writer(f)
        w.writerow(cols)
        for r in rows:
            v = done[r["sentence"]]
            w.writerow([*r.values(), v["ok"], v["issue"], v["model"]])
    bad = sum(not done[r["sentence"]]["ok"] for r in rows)
    print(f"flagged {bad} of {len(rows)}", file=sys.stderr)

if __name__ == "__main__":
    main()
