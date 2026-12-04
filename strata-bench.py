#!/usr/bin/env python3
"""Measures the loaded Strata model: prompt reading (prefill) and writing (decode) speed.

Usage: strata-bench [prompt_tokens]      (default 16000, about one doc-kit session)
Env:   STRATA_URL (default http://127.0.0.1:8080), STRATA_API_KEY

Uses synthetic text only (no project code), with a random start so the
server cannot reuse a cached prompt. Results are appended to
~/.local/share/strata-bench.csv so models can be compared later.
"""
import json, os, random, sys, time, urllib.request

URL = os.environ.get("STRATA_URL", "http://127.0.0.1:8080").rstrip("/")
KEY = os.environ.get("STRATA_API_KEY", "")
WANT = int(sys.argv[1]) if len(sys.argv) > 1 else 16000
HDR = {"Authorization": f"Bearer {KEY}", "Content-Type": "application/json"}


def get(path):
    req = urllib.request.Request(URL + path, headers=HDR)
    return json.load(urllib.request.urlopen(req, timeout=10))


model = get("/v1/models")["data"][0]["id"]

rnd = random.Random()
words = ("module function request server buffer queue config parser handler "
         "record table index cache thread socket file stream value field state").split()
# about 1.3 tokens per word for this kind of text
text = " ".join(rnd.choice(words) + str(rnd.randint(0, 999)) for _ in range(int(WANT / 1.3)))
prompt = (f"Run {rnd.random()}. Below is a list of made-up identifiers.\n\n{text}\n\n"
          "Write about 300 words describing what kind of software could use names like these.")

body = {"model": model, "stream": True, "max_tokens": 1200,
        "stream_options": {"include_usage": True},
        "messages": [{"role": "user", "content": prompt}]}
req = urllib.request.Request(URL + "/v1/chat/completions", data=json.dumps(body).encode(), headers=HDR)

t0 = time.time()
first = None
chunks = 0
usage = None
with urllib.request.urlopen(req, timeout=1800) as r:
    for raw in r:
        line = raw.decode("utf-8", "replace").strip()
        if not line.startswith("data:") or line == "data: [DONE]":
            continue
        d = json.loads(line[5:])
        if d.get("usage"):
            usage = d["usage"]
        for c in d.get("choices", []):
            delta = c.get("delta", {})
            if delta.get("content") or delta.get("reasoning_content") or delta.get("reasoning") or delta.get("tool_calls"):
                if first is None:
                    first = time.time()
                chunks += 1
t1 = time.time()

if first is None:
    sys.exit("no tokens came back")
ptok = (usage or {}).get("prompt_tokens") or int(WANT)
ctok = (usage or {}).get("completion_tokens") or chunks
prefill_s = first - t0
decode_s = max(t1 - first, 1e-6)
row = (time.strftime("%F %T"), model, ptok, round(prefill_s, 1), round(ptok / prefill_s),
       ctok, round(decode_s, 1), round(ctok / decode_s, 1))
print(f"model {model}\n"
      f"prompt  {ptok} tokens in {row[3]} s -> {row[4]} tok/s (reading)\n"
      f"answer  {ctok} tokens in {row[6]} s -> {row[7]} tok/s (writing)"
      + ("" if usage else "\n(no usage from server: counts are estimates)"))

csv = os.path.expanduser("~/.local/share/strata-bench.csv")
os.makedirs(os.path.dirname(csv), exist_ok=True)
new = not os.path.exists(csv)
with open(csv, "a") as f:
    if new:
        f.write("date,model,prompt_tokens,prompt_s,prompt_tok_s,answer_tokens,answer_s,answer_tok_s\n")
    f.write(",".join(map(str, row)) + "\n")
print(f"saved to {csv}")
