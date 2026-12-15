#!/usr/bin/env python3
"""Fix Duden false-404s using the local Wiktionary DB.

Duden's search endpoint transiently 404s some real words (rate-limit bursts),
leaving them False in duden_cache.json; build_dataset.py's not_in_duden gate
would then drop those real words. This re-checks every False verdict against
de_wiktionary_normalized.db (970k entries, local, no network/hang): a word
present as a German noun is real, so flip False->True. Words absent from
Wiktionary stay False (genuine non-words / names / English). Only ever flips
False->True; never touches an existing True. Safe to re-run.
"""
import json, os, shutil, sqlite3, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
CACHE = os.path.join(ROOT, "data", "sources", "duden_cache.json")
WIK = os.path.join(ROOT, "data", "sources", "de_wiktionary_normalized.db")


def main():
    if not os.path.exists(CACHE):
        sys.exit(f"no cache: {CACHE}")
    if not os.path.exists(WIK):
        sys.exit(f"no wiktionary db: {WIK}")
    with open(CACHE) as f:
        cache = json.load(f)
    false_keys = [k for k, v in cache.items() if v is False]
    print(f"cache: {len(cache)} entries, False={len(false_keys)}")
    if not false_keys:
        print("nothing to fix")
        return

    con = sqlite3.connect(WIK)
    cur = con.cursor()
    fixed, still = [], []
    for k in false_keys:
        row = cur.execute(
            "SELECT 1 FROM entries WHERE LOWER(word)=? AND lang_code='de' "
            "AND pos='noun' LIMIT 1", (k,)).fetchone()
        if row:
            cache[k] = True
            fixed.append(k)
        else:
            still.append(k)
    con.close()

    shutil.copy(CACHE, CACHE + ".bak")
    with open(CACHE, "w") as f:
        json.dump(cache, f, ensure_ascii=False)

    print(f"\nFIXED False->True (real noun in Wiktionary): {len(fixed)}")
    for w in fixed:
        print(f"  + {w}")
    print(f"\nSTILL FALSE (not a German noun in Wiktionary): {len(still)}")
    for w in still:
        print(f"  - {w}")


if __name__ == "__main__":
    main()