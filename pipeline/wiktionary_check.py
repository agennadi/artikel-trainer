#!/usr/bin/env python3
"""Offline verification of the word bank against de-wiktionary-sqlite-normalized.

Read-only pass over data/sources/de_wiktionary_normalized.db (970k German
Wiktionary entries, CC-BY-SA 4.0):
  1. presence: is each app.db lemma an actual Wiktionary entry?
  2. gender:   Wiktionary gender (entry tags -> categories -> inflection
               forms) vs app.db gender; flags match / mismatch / ambiguous
  3. plural:   candidate nominative-plural fill for words with empty plural
Writes data/sources/wiktionary_check.json and prints a summary.
Python 3.9+, stdlib only. ASCII-only source (CLT python3.9 crash workaround).
"""
import argparse
import json
import os
import re
import sqlite3
import sys
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
WIK = os.path.join(ROOT, "data", "sources", "de_wiktionary_normalized.db")
APP = os.path.join(ROOT, "data", "app.db")
OUT = os.path.join(ROOT, "data", "sources", "wiktionary_check.json")

CAT_RE = re.compile(r"^Substantiv ([mfn])\b", re.IGNORECASE)
ART_RE = re.compile(r"^(der|die|das)\s")
GEN3 = {"der": "m", "die": "f", "das": "n"}
CHUNK = 500


def cols(con, table):
    return [r[1] for r in con.execute("PRAGMA table_info(%s)" % table)]


def chunks(seq, n):
    for i in range(0, len(seq), n):
        yield seq[i:i + n]


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--limit", type=int, default=0, help="check only first N bank words")
    args = ap.parse_args()

    if not os.path.exists(WIK):
        sys.exit("missing " + WIK)
    con = sqlite3.connect("file:" + WIK + "?mode=ro", uri=True)
    tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    print("tables:", sorted(tables))
    for t in ("entries", "tags", "entry_tags", "categories", "entry_categories",
              "forms", "form_tags"):
        if t in tables:
            print("  %s: %s" % (t, cols(con, t)))
    for r in con.execute("SELECT * FROM entries LIMIT 2"):
        print("  sample entry:", r)

    # --- load bank from app.db ---
    app = sqlite3.connect(APP)
    bank = app.execute(
        "SELECT lemma, lemma_key, gender, status, exclude_reason, plural "
        "FROM words ORDER BY status, freq_rank").fetchall()
    if args.limit:
        bank = bank[:args.limit]

    # --- load all entries: lower(word) -> [(id, word, pos)] ---
    has_lang = "lang" in cols(con, "entries")
    q = "SELECT id, word, pos" + (", lang" if has_lang else "") + " FROM entries"
    entries = defaultdict(list)
    for row in con.execute(q):
        if has_lang and row[3] not in ("Deutsch", "de"):
            continue
        entries[row[1].lower()].append((row[0], row[1], row[2]))
    print("entries loaded:", sum(len(v) for v in entries.values()))

    tag_names = dict(con.execute("SELECT id, tag FROM tags"))
    cat_names = {}
    cat_col = "category" if "category" in cols(con, "categories") else (
        "name" if "name" in cols(con, "categories") else cols(con, "categories")[1])
    for r in con.execute("SELECT id, %s FROM categories" % cat_col):
        cat_names[r[0]] = r[1]
    # name-entry categories: surnames/fore names/proper nouns are not common
    # nouns; their 'die Mann'/'der Herr' forms must not pollute gender data
    NAME_PREFIXES = ("Nachname", "Vorname", "Eigenname", "Markenname",
                     "Ortsname", "Straßenname", "Künstlername", "Firmenname")
    name_cat_ids = {cid for cid, cn in cat_names.items()
                    if cn and cn.startswith(NAME_PREFIXES)}

    report = {}
    mismatches, not_found, amb_words, non_noun = [], [], [], []
    stats = defaultdict(int)
    plural_fill = []

    bank_ids = []  # (lemma, key, gender, status, reason, plural, wik_id, wik_word)
    for lemma, key, gender, status, reason, plural in bank:
        hits = entries.get(key)
        if not hits:
            stats["not_in_wik_" + status] += 1
            not_found.append((lemma, status, reason, gender))
            bank_ids.append((lemma, key, gender, status, reason, plural, None, None))
            continue
        stats["found_" + status] += 1
        # prefer noun entries; keep all ids for tag lookups
        noun_hits = [h for h in hits if (h[2] or "").lower() in ("noun", "substantiv", "n")]
        use = noun_hits or hits
        if not noun_hits:
            non_noun.append((lemma, status, [h[2] for h in hits]))
        for wik_id, wik_word, _pos in use:
            bank_ids.append((lemma, key, gender, status, reason, plural, wik_id, wik_word))

    # --- gender via categories (primary source) ---
    # NOTE: entry_tags gender (masculine/feminine/neuter) is NOT used: those
    # tags sit on place-name / form-of entries (e.g. 'Welt' the place has a
    # 'neuter' tag) and pollute common-noun gender. Categories are clean.
    id2gender = {}
    all_ids = sorted({b[6] for b in bank_ids if b[6]})
    # which bank entries are name entries? An entry is a name entry only if
    # it carries a name category AND no 'Substantiv m/f/n' category --
    # dual-classed words (Galaxis: Substantiv f + Eigenname) stay common nouns.
    name_entry_ids = set()
    name_hits, gender_hits = set(), set()
    SUBST_G = ("Substantiv m (", "Substantiv f (", "Substantiv n (")
    ec0 = cols(con, "entry_categories")
    ec0_e = "entry_id" if "entry_id" in ec0 else ec0[1]
    ec0_c = "category_id" if "category_id" in ec0 else ec0[2]
    for chunk in chunks(all_ids, CHUNK):
        q = "SELECT %s, %s FROM entry_categories WHERE %s IN (%s)" % (
            ec0_e, ec0_c, ec0_e, ",".join("?" * len(chunk)))
        for eid, cid in con.execute(q, chunk):
            if cid in name_cat_ids:
                name_hits.add(eid)
            if (cat_names.get(cid) or "").startswith(SUBST_G):
                gender_hits.add(eid)
    name_entry_ids = name_hits - gender_hits

    # --- gender via categories (for entries without Substantiv m/f/n) ---
    need = [i for i in all_ids if i not in id2gender]
    ec_cols = cols(con, "entry_categories")
    ec_entry = "entry_id" if "entry_id" in ec_cols else ec_cols[1]
    ec_cat = "category_id" if "category_id" in ec_cols else ec_cols[2]
    for chunk in chunks(need, CHUNK):
        q = "SELECT %s, %s FROM entry_categories WHERE %s IN (%s)" % (
            ec_entry, ec_cat, ec_entry, ",".join("?" * len(chunk)))
        for eid, cid in con.execute(q, chunk):
            m = CAT_RE.match(cat_names.get(cid, "") or "")
            if m:
                id2gender.setdefault(eid, set()).add(m.group(1))

    # --- gender via inflection forms (last resort): article-prefixed nom.sg ---
    need = [i for i in all_ids if i not in id2gender]
    form_cols = cols(con, "forms")
    f_id = "id" if "id" in form_cols else form_cols[1]
    f_text = "form_text" if "form_text" in form_cols else form_cols[2]
    f_entry = "entry_id" if "entry_id" in form_cols else form_cols[3]
    ft_cols = cols(con, "form_tags")
    ft_form = "form_id" if "form_id" in ft_cols else ft_cols[1]
    ft_tag = "tag_id" if "tag_id" in ft_cols else ft_cols[2]
    for chunk in chunks(need, CHUNK):
        q = ("SELECT f.%s, f.%s, ft.%s FROM form_tags ft JOIN forms f ON f.%s=ft.%s "
             "WHERE f.%s IN (%s)" % (f_entry, f_text, ft_tag, f_id, ft_form,
                                     f_entry, ",".join("?" * len(chunk))))
        for eid, ftext, tid in con.execute(q, chunk):
            tag = tag_names.get(tid, "")
            if tag not in ("nominative", "singular"):
                continue
            m = ART_RE.match(ftext or "")
            if m:
                id2gender.setdefault(eid, set()).add(GEN3[m.group(1)])

    # --- assemble per-lemma verdict ---
    by_lemma = defaultdict(list)
    for b in bank_ids:
        by_lemma[(b[0], b[1])].append(b)
    for (lemma, key), rows in by_lemma.items():
        status = rows[0][3]
        verdict = None
        if rows[0][6] is None:
            verdict = "not_in_wiktionary"
        else:
            common = [r for r in rows if r[6] not in name_entry_ids]
            if not common:
                verdict = "name_only_in_wik"  # only surname/forename entries
            else:
                genders = set()
                for r in common:
                    genders |= id2gender.get(r[6], set())
                if not genders:
                    verdict = "no_gender_in_wik"
                elif len(genders) > 1:
                    verdict = "ambiguous"
                    amb_words.append((lemma, sorted(genders), rows[0][2]))
                elif rows[0][2] in genders:
                    verdict = "match"
                else:
                    verdict = "mismatch"
                    mismatches.append((lemma, rows[0][2], sorted(genders), status))
        stats["verdict_" + verdict + "_" + status] += 1
        report[lemma.lower()] = {
            "lemma": lemma, "key": key, "bank_gender": rows[0][2],
            "status": status, "wik": rows[0][7], "genders": sorted(genders),
            "verdict": verdict}

    # --- plural fill candidates for ok words with empty plural ---
    plur_rows = [(b[0], b[6]) for b in bank_ids
                 if b[3] == "ok" and not b[5] and b[6] is not None]
    seen = set()
    for lemma, eid in plur_rows:
        if eid in seen:
            continue
        seen.add(eid)
        q = ("SELECT f.%s, ft.%s FROM form_tags ft JOIN forms f ON f.%s=ft.%s "
             "WHERE f.%s=? " % (f_text, ft_tag, f_id, ft_form, f_entry))
        tags = defaultdict(set)
        for ftext, tid in con.execute(q, (eid,)):
            tags[ftext].add(tag_names.get(tid, ""))
        for ftext, ts in tags.items():
            if "nominative" in ts and "plural" in ts and ftext and " " in ftext:
                plural_fill.append((lemma, ftext.split(" ", 1)[1]))
                break
    stats["plural_fill_candidates"] = len(plural_fill)

    out = {"stats": dict(stats), "mismatches": mismatches, "not_found": not_found,
           "ambiguous": amb_words, "non_noun": non_noun,
           "plural_fill": plural_fill[:2000], "words": report}
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print("=== summary ===")
    for k in sorted(stats):
        print(" %s: %d" % (k, stats[k]))
    print("mismatches (bank vs wiktionary):")
    for m in mismatches[:30]:
        print("  ", m)
    print("not found in wiktionary (first 40):")
    for nf in not_found[:40]:
        print("  ", nf)
    print("plural fill candidates:", len(plural_fill), plural_fill[:10])
    print("report ->", OUT)


if __name__ == "__main__":
    main()