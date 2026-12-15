#!/usr/bin/env python3
"""Re-check duden_cache False verdicts (transient 404s during the crawl
marked some real words as absent). Corrects False -> True only when Duden
now serves the word without NOTFOUND markers. Never touches True entries.
Python 3.9+, stdlib only. ASCII-safe output."""
import json, os, signal, sys, time
import urllib.error, urllib.parse, urllib.request

os.chdir(os.path.dirname(os.path.abspath(__file__)) + "/..")
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")
CACHE = "data/sources/duden_cache.json"
NOTFOUND = ("keine ergebnisse", "nichts gefunden", "keine treffer")


class _ReqTimeout(Exception):
    pass


def _on_alarm(signum, frame):
    raise _ReqTimeout()


signal.signal(signal.SIGALRM, _on_alarm)


def fetch(lemma):
    url = "https://www.duden.de/suchen/dudenonline/" + urllib.parse.quote(lemma)
    for attempt in range(4):
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        signal.alarm(20)
        try:
            html = urllib.request.urlopen(req, timeout=15).read()
            html = html.decode("utf-8", "ignore").lower()
            return False if any(m in html for m in NOTFOUND) else True
        except _ReqTimeout:
            time.sleep(2 + attempt * 2)
        except urllib.error.HTTPError as e:
            if e.code == 403:
                time.sleep(6 + attempt * 4)
                continue
            if e.code == 404:
                return False
            return None
        except Exception:
            time.sleep(3)
        finally:
            signal.alarm(0)
    return None


def main():
    import sqlite3
    cache = json.load(open(CACHE, encoding="utf-8"))
    false_keys = [k for k, v in cache.items() if v is False]
    con = sqlite3.connect("data/app.db")
    key2lemma = dict(con.execute("SELECT lemma_key, lemma FROM words").fetchall())
    con.close()
    fixed, still, err = [], [], 0
    for i, k in enumerate(false_keys, 1):
        lemma = key2lemma.get(k, k)
        res = fetch(lemma)
        if res is True:
            cache[k] = True
            fixed.append(lemma)
        elif res is False:
            still.append(lemma)
        else:
            err += 1
        if i % 25 == 0:
            json.dump(cache, open(CACHE, "w", encoding="utf-8"))
            print("%d/%d fixed=%d still=%d err=%d" % (i, len(false_keys),
                                                       len(fixed), len(still), err),
                  flush=True)
        time.sleep(0.7)
    json.dump(cache, open(CACHE, "w", encoding="utf-8"))
    print("DONE fixed=%d still_false=%d err=%d" % (len(fixed), len(still), err))
    print("FIXED:", ", ".join(sorted(fixed)))
    print("STILL:", ", ".join(sorted(still)))


if __name__ == "__main__":
    main()