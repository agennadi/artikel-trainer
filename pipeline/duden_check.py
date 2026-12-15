#!/usr/bin/env python3
"""Duden cross-reference via the search endpoint (the /rechtschreibung/ deep-link
404s for some real words, but /suchen/dudenonline/ pages contain 'keine Ergebnisse'
iff the word is NOT in Duden). Sequential + 403 back-off (Duden rate-limits bursts).
Writes data/sources/duden_cache.json {lemma_key: true|false|null}."""
import sqlite3, json, time, os, sys, signal, urllib.request, urllib.parse

os.chdir(os.path.dirname(os.path.abspath(__file__)) + "/..")
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")
CACHE = "data/sources/duden_cache.json"
LIMIT = int(sys.argv[1]) if len(sys.argv) > 1 else 0
RATE = float(sys.argv[2]) if len(sys.argv) > 2 else 0.5

con = sqlite3.connect("data/app.db")
words = con.execute("SELECT lemma, lemma_key FROM words WHERE status='ok' ORDER BY freq_rank").fetchall()
cache = json.load(open(CACHE, encoding="utf-8")) if os.path.exists(CACHE) else {}
NOTFOUND = ("keine ergebnisse", "nichts gefunden", "keine treffer")

class _ReqTimeout(Exception):
    pass

def _on_alarm(signum, frame):
    raise _ReqTimeout()

signal.signal(signal.SIGALRM, _on_alarm)

def check(lemma):
    url = "https://www.duden.de/suchen/dudenonline/" + urllib.parse.quote(lemma)
    for attempt in range(5):
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        signal.alarm(20)   # hard wall-clock cap; the socket timeout alone does NOT
        try:               # interrupt a hung SSL read (observed wedging in poll)
            html = urllib.request.urlopen(req, timeout=15).read().decode("utf-8", "ignore").lower()
            return False if any(m in html for m in NOTFOUND) else True
        except _ReqTimeout:
            time.sleep(2 + attempt * 2)
            continue
        except urllib.error.HTTPError as e:
            if e.code == 403:            # rate-limited -> back off and retry
                time.sleep(6 + attempt * 4)
                continue
            if e.code == 404:            # no Duden entry. NB: real compounds also
                return False             # 404 here; build_dataset guards those.
            return None
        except Exception:
            time.sleep(3)
            continue
        finally:
            signal.alarm(0)
    return None

todo = [(l, k) for (l, k) in words if cache.get(k) is None or k not in cache]
if LIMIT:
    todo = todo[:LIMIT]
t0 = time.time(); nT = nF = nE = 0
for i, (lemma, key) in enumerate(todo, 1):
    res = check(lemma)
    cache[key] = res
    if res is True: nT += 1
    elif res is False: nF += 1
    else: nE += 1
    if i % 100 == 0:
        json.dump(cache, open(CACHE, "w", encoding="utf-8"))
        el = time.time() - t0
        print(f"{i}/{len(todo)} in={nT} out={nF} err={nE} {el:.0f}s ({i/el:.2f}/s)", flush=True)
    time.sleep(RATE)
json.dump(cache, open(CACHE, "w", encoding="utf-8"))
print(f"done: checked={len(todo)} in={nT} out={nF} err={nE} total={len(cache)}", flush=True)