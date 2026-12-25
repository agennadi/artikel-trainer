#!/usr/bin/env python3
"""Import pipeline: wordhoard.db + german-nouns CSV -> data/app.db.

Implements sections 2/3/4/9 of the architecture doc:
  - frequency filter (freq_rank <= max_rank, default 20000)
  - pluralia tantum exclusion (no singular form in Wiktionary flexion)
  - gender: Wiktionary genus primary, wordhoard fallback, conflicts flagged
  - CEFR bands A1..C1 (wordhoard estimate, C2 folded into C1)
  - rule tagging offline with `verified` = gender matches rule article
  - curated amb words (senses + example sentences) override gender
Python 3.9+, stdlib only.
"""
import argparse
import csv
import json
import os
import re
import sqlite3
from collections import defaultdict
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

GEN3 = {"der": "m", "die": "f", "das": "n"}
ART3 = {"m": "der", "f": "die", "n": "das"}

SCHEMA = """
CREATE TABLE words(
  id INTEGER PRIMARY KEY,
  lemma TEXT NOT NULL,
  lemma_key TEXT NOT NULL UNIQUE,
  gender TEXT NOT NULL,                -- m|f|n|amb
  status TEXT NOT NULL DEFAULT 'ok',   -- ok|excluded
  exclude_reason TEXT,
  freq_rank INTEGER, freq_count INTEGER,
  cefr TEXT,                           -- A1..C1
  plural TEXT,
  conflict INTEGER DEFAULT 0,          -- wiktionary vs wordhoard gender mismatch
  amb_candidate INTEGER DEFAULT 0,     -- wiktionary lists a second gender
  senses_json TEXT,                    -- amb words only
  example_de TEXT, example_ru TEXT,
  user_added INTEGER DEFAULT 0
);
CREATE TABLE rules(
  id TEXT PRIMARY KEY, kind TEXT, pattern TEXT, article TEXT, confidence TEXT,
  exceptions_json TEXT, explanation TEXT
);
CREATE TABLE word_rules(word_id INTEGER, rule_id TEXT, verified INTEGER,
  PRIMARY KEY(word_id, rule_id));
CREATE TABLE cards(
  user_id TEXT, word_id INTEGER, srs_state_json TEXT, due TEXT,
  reps INTEGER DEFAULT 0, lapses INTEGER DEFAULT 0, ease REAL DEFAULT 2.5,
  last_answer TEXT, PRIMARY KEY(user_id, word_id)
);
CREATE TABLE answers(
  id INTEGER PRIMARY KEY, user_id TEXT, word_id INTEGER,
  given_article TEXT, correct INTEGER, ms INTEGER, ts TEXT, session_id INTEGER,
  timed_out INTEGER DEFAULT 0
);
CREATE TABLE sessions(
  id INTEGER PRIMARY KEY, user_id TEXT, started TEXT, ended TEXT,
  size INTEGER, mode TEXT, band_snapshot TEXT, queue_json TEXT, pos INTEGER DEFAULT 0
);
CREATE TABLE folders(
  id INTEGER PRIMARY KEY, user_id TEXT, name TEXT,
  include_in_training INTEGER DEFAULT 1, system INTEGER DEFAULT 0
);
CREATE TABLE folder_words(
  folder_id INTEGER, word_id INTEGER, added_at TEXT, note TEXT,
  stage INTEGER DEFAULT 0, due_session INTEGER,
  PRIMARY KEY(folder_id, word_id)
);
CREATE TABLE user_state(
  user_id TEXT PRIMARY KEY, band TEXT, placement_done INTEGER DEFAULT 0,
  prefs_json TEXT, last_band_change TEXT, session_count INTEGER DEFAULT 0
);
CREATE TABLE dataset_version(
  id INTEGER PRIMARY KEY, imported_at TEXT, source_snapshot TEXT,
  word_count INTEGER, excluded_count INTEGER
);
CREATE INDEX idx_words_status ON words(status);
CREATE INDEX idx_words_rank ON words(freq_rank);
CREATE INDEX idx_answers_user ON answers(user_id, ts);
"""


def load_wik(path):
    """german-nouns CSV -> (entries, name_only).

    entries:   {lemma_key: entry} for common-noun rows (any noun-ish pos).
    name_only: lemmas appearing ONLY under personal-name pos
               (Vorname/Nachname/Künstlername), never as a common noun.
    """
    wik = {}
    name_rows = set()
    noun_rows = set()
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            toks = {t.strip() for t in (row.get("pos") or "").split(",")}
            if "Substantiv" not in toks:
                continue
            key = row["lemma"].lower()
            if toks & {"Vorname", "Nachname", "Künstlername"}:
                name_rows.add(key)   # first/surname/artist-name rows
                continue
            noun_rows.add(key)
            e = wik.setdefault(key, {"lemma": row["lemma"], "genders": set(),
                                     "nom_sg": "", "nom_pl": ""})
            for col in ("genus", "genus 1", "genus 2", "genus 3", "genus 4"):
                g = (row.get(col) or "").strip().lower()[:1]
                if g in ("m", "f", "n"):
                    e["genders"].add(g)
            if not e["nom_sg"]:
                e["nom_sg"] = (row.get("nominativ singular") or "").strip()
            if not e["nom_pl"]:
                e["nom_pl"] = (row.get("nominativ plural") or "").strip()
            if row["lemma"][:1].isupper():
                e["lemma"] = row["lemma"]
    return wik, name_rows - noun_rows


def load_wordhoard(path, max_rank):
    db = sqlite3.connect(path)
    rows = db.execute(
        """SELECT lower(lemma), lemma, gender, frequency_rank, frequency_count, cefr_estimate
           FROM word WHERE lang='de' AND pos='NOUN' AND frequency_rank<=?""",
        (max_rank,)).fetchall()
    pl_forms = {}
    for low, form in db.execute(
            """SELECT lower(w.lemma), wf.form FROM word_form wf
               JOIN word w ON w.id=wf.word_id
               WHERE w.lang='de' AND wf.feature='nom.pl'"""):
        pl_forms.setdefault(low.lower(), form)
    db.close()
    groups = defaultdict(list)
    for r in rows:
        # SQLite lower() is ASCII-only; re-lower in Python so Ä/Ö/Ü keys match the CSV
        groups[r[0].lower()].append(r)
    return groups, pl_forms


def load_cefr_csv(path):
    """Goethe-aligned CEFR levels for nouns: lemma_key -> level (A1..C2).
    Replaces wordhoard's cefr_estimate, which is subtitle-derived garbage
    (marks common words C1, 'Water' C1, 51% of nouns C1)."""
    levels = {}
    if not os.path.exists(path):
        return levels
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row.get("article") in ("der", "die", "das"):
                w = (row.get("word") or "").strip().lower()
                lv = (row.get("level") or "").strip()
                if w and lv:
                    levels[w] = lv
    return levels


def load_wik_report(path):
    """wiktionary_check.json -> (per-word verdicts, plural-fill candidates).

    Produced by pipeline/wiktionary_check.py against
    de-wiktionary-sqlite-normalized (970k entries, CC-BY-SA 4.0). Absent
    file => no Wiktionary gates this run (same pattern as duden_cache)."""
    if not os.path.exists(path):
        return {}, {}
    try:
        with open(path, encoding="utf-8") as f:
            rep = json.load(f)
    except (json.JSONDecodeError, ValueError):
        return {}, {}
    plurals = {}
    for item in rep.get("plural_fill", []):
        plurals.setdefault(item[0].lower(), set()).add(item[1])
    return rep.get("words", {}), plurals


def freq_level(rank):
    """CEFR proxy from wordhoard frequency for words the Goethe CSV misses.
    Calibrated to the CSV: median rank A1~1224, A2~2343, B1~3782, B2~6944,
    C1~15812 — frequency correlates with level, so rank bands map cleanly."""
    if rank < 1800:
        return "A1"
    if rank < 3000:
        return "A2"
    if rank < 5300:
        return "B1"
    if rank < 11000:
        return "B2"
    return "C1"


def contains_known_word(key, bank_keys):
    """Duden 404s both garbage (Lebeau) and real productive compounds
    (Sternenflotte, Rettungskapsel). Keep a 404 word if it contains another
    bank lemma (len>=4) — i.e. it is built from known German parts."""
    for k in bank_keys:
        if len(k) >= 4 and k != key and k in key:
            return True
    return False


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sources", default=os.path.join(ROOT, "data", "sources"))
    ap.add_argument("--out", default=os.path.join(ROOT, "data", "app.db"))
    ap.add_argument("--max-rank", type=int, default=20000)
    args = ap.parse_args()

    wik, name_only = load_wik(os.path.join(args.sources, "nouns.csv"))
    groups, pl_forms = load_wordhoard(os.path.join(args.sources, "wordhoard.db"), args.max_rank)
    # plural -> singular lemma map: catches plural forms leaking in as standalone words
    plurals = {}
    for k, e in wik.items():
        if e["nom_pl"]:
            plurals.setdefault(e["nom_pl"].lower(), k)
    bank_keys = set(groups.keys())

    with open(os.path.join(HERE, "rules.json"), encoding="utf-8") as f:
        rules = json.load(f)
    with open(os.path.join(HERE, "amb_words.json"), encoding="utf-8") as f:
        amb = {e["lemma"].lower(): e for e in json.load(f)}
    gender_fixes = {}
    gfix_path = os.path.join(HERE, "gender_overrides.json")
    if os.path.exists(gfix_path):
        with open(gfix_path, encoding="utf-8") as f:
            gender_fixes = json.load(f)
    blacklist = set()
    bl_path = os.path.join(HERE, "archaic_blacklist.txt")
    if os.path.exists(bl_path):
        with open(bl_path, encoding="utf-8") as f:
            blacklist = {l.strip().lower() for l in f if l.strip() and not l.startswith("#")}
    noise = set()
    noise_path = os.path.join(HERE, "noise_blacklist.txt")
    if os.path.exists(noise_path):
        with open(noise_path, encoding="utf-8") as f:
            noise = {l.strip().lower() for l in f if l.strip() and not l.startswith("#")}
    # CEFR: Goethe-aligned CSV where available, frequency proxy otherwise
    csv_levels = load_cefr_csv(os.path.join(args.sources, "german_vocab_a1_c2.csv"))
    # Duden cross-reference cache {lemma_key: true|false|null}; false => not in Duden
    duden = {}
    duden_path = os.path.join(args.sources, "duden_cache.json")
    if os.path.exists(duden_path):
        try:
            with open(duden_path, encoding="utf-8") as f:
                duden = json.load(f)
        except (json.JSONDecodeError, ValueError):
            duden = {}  # concurrent writer mid-flush; treat as empty this run
    # curated re-admission: real German words the Duden search endpoint 404s
    # on (endpoint quirk, live-verified 2026-12); see pipeline/duden_ok.json
    duden_ok = set()
    duden_ok_path = os.path.join(HERE, "duden_ok.json")
    if os.path.exists(duden_ok_path):
        with open(duden_ok_path, encoding="utf-8") as f:
            duden_ok = set(json.load(f))
    # full-Wiktionary verification report (see load_wik_report)
    wik_words, wik_plural = load_wik_report(
        os.path.join(args.sources, "wiktionary_check.json"))

    for r in rules:
        r["re"] = re.compile(r["pattern"])

    if os.path.exists(args.out):
        os.remove(args.out)
    con = sqlite3.connect(args.out)
    con.executescript(SCHEMA)

    stats = defaultdict(int)
    rule_counts = defaultdict(int)
    report = {"der_chen": [], "der_in": [], "das_ling": [], "conflicts": []}
    word_rows, wr_rows = [], []
    wid = 0

    for key, rows in groups.items():
        # merge duplicate surface rows: best (lowest) rank wins
        rows.sort(key=lambda r: r[3])
        _, lemma_raw, _, rank, count, cefr = rows[0]
        wh_gender = GEN3.get(next((r[2] for r in rows if r[2]), "") or "")
        w = wik.get(key)

        # display lemma: prefer capitalized (Wiktionary form)
        lemma = lemma_raw
        if w and w["lemma"][:1].isupper():
            lemma = w["lemma"]
        elif lemma[:1].islower():
            lemma = lemma[:1].upper() + lemma[1:]

        plural = (w["nom_pl"] if w else "") or pl_forms.get(key, "") or None

        stats["total"] += 1
        wid += 1  # matches words.id (rowid): EVERY row consumes an id, incl. excluded
        # --- exclusions ---
        if key in blacklist:
            stats["excl_archaic"] += 1
            word_rows.append((lemma, key, wh_gender or "?", "excluded", "archaic",
                              rank, count, cefr, plural, 0, 0, None))
            continue
        if key in noise:
            stats["excl_noise"] += 1
            word_rows.append((lemma, key, wh_gender or "?", "excluded", "noise",
                              rank, count, cefr, plural, 0, 0, None))
            continue
        if key in name_only:
            stats["excl_name"] += 1
            word_rows.append((lemma, key, wh_gender or "?", "excluded", "name",
                              rank, count, cefr, plural, 0, 0, None))
            continue
        # Duden cross-reference: 404 = no dedicated entry. Real compounds also 404,
        # so keep words built from a known bank lemma; drop the rest as non-words.
        if duden.get(key) is False and key not in duden_ok \
                and not contains_known_word(key, bank_keys):
            stats["excl_not_in_duden"] += 1
            word_rows.append((lemma, key, wh_gender or "?", "excluded", "not_in_duden",
                              rank, count, cefr, plural, 0, 0, None))
            continue
        # full-Wiktionary cross-check: a word absent from the 970k-entry dump
        # is an artifact unless Duden confirms it or it is a productive
        # compound of known bank lemmas (same guard as the Duden 404 gate)
        wr = wik_words.get(key) or {}
        wr_verdict = wr.get("verdict", "")
        wr_genders = wr.get("genders", [])
        if wr_verdict == "not_in_wiktionary" and duden.get(key) is not True \
                and key not in duden_ok \
                and not contains_known_word(key, bank_keys):
            stats["excl_not_in_wik"] += 1
            word_rows.append((lemma, key, wh_gender or "?", "excluded", "not_in_wik",
                              rank, count, cefr, plural, 0, 0, None))
            continue
        if wr_verdict == "name_only_in_wik":
            stats["excl_wik_name"] += 1
            word_rows.append((lemma, key, wh_gender or "?", "excluded", "wik_name_only",
                              rank, count, cefr, plural, 0, 0, None))
            continue
        gender = None
        conflict = 0
        rescued = False
        # single-variant wiktionary gender is authoritative; multi-variant rows
        # (sense/register variants in the CSV) are noise -> prefer wordhoard + flag
        wik_g = next(iter(w["genders"])) if w and len(w["genders"]) == 1 else ""
        if wik_g in ("m", "f", "n"):
            gender = wik_g
            if wh_gender and wh_gender != wik_g:
                conflict = 1
                report["conflicts"].append((lemma, wh_gender, wik_g))
        elif wh_gender:
            gender = wh_gender
        elif len(wr_genders) == 1:
            # rescue: full Wiktionary supplies a gender neither nouns.csv nor
            # wordhoard had (e.g. die Leute, der Zauberstab)
            gender = wr_genders[0]
            rescued = True
            stats["wik_gender_rescue"] += 1
        if wr_verdict == "mismatch" and not rescued:
            # bank gender contradicts the full Wiktionary dump: flag for
            # review, keep current value (fixes land via amb_words)
            conflict = 1
            report["conflicts"].append((lemma, gender, "/".join(wr_genders)))
        if not gender:
            stats["excl_no_gender"] += 1
            word_rows.append((lemma, key, "?", "excluded", "no_gender",
                              rank, count, cefr, plural, 0, 0, None))
            continue
        # pluralia tantum: wiktionary has plural but no singular
        if w and not w["nom_sg"] and w["nom_pl"]:
            stats["excl_plural_only"] += 1
            word_rows.append((lemma, key, gender, "excluded", "plural_only",
                              rank, count, cefr, plural, conflict, 0, None))
            continue
        # plural form leaking in as a standalone lemma; its singular is in the bank too
        sing = plurals.get(key)
        if sing and sing != key and sing in bank_keys:
            stats["excl_plural_frag"] += 1
            word_rows.append((lemma, key, gender, "excluded", "plural_fragment",
                              rank, count, cefr, plural, conflict, 0, None))
            continue
        if conflict:
            stats["conflict_flagged"] += 1

        # amb override (curated senses win over everything)
        senses_json = None
        if key in amb:
            gender = "amb"
            conflict = 0  # curated override wins
            senses_json = json.dumps(amb[key]["senses"], ensure_ascii=False)
            stats["amb"] += 1

        # curated single-gender fixes (de-wiktionary mismatches, hand-resolved)
        if key in gender_fixes and gender != "amb":
            gender = gender_fixes[key]
            conflict = 0  # curated fix wins
            stats["gender_fix"] += 1

        # plural fill from the full Wiktionary: only when exactly one
        # unambiguous candidate exists and it differs from the lemma itself
        if not plural and key in wik_plural:
            cands = wik_plural[key]
            if len(cands) == 1:
                form = next(iter(cands))
                if form.lower() != key:
                    plural = form
                    stats["wik_plural_fill"] += 1

        # CEFR level: Goethe CSV where available, else frequency proxy (calibrated)
        lv = csv_levels.get(key)
        if lv is None:
            lv = freq_level(rank)
        band = "C1" if lv == "C2" else lv
        amb_cand = 1 if (w and len(w["genders"]) >= 2) else 0
        stats["amb_candidate"] += amb_cand
        word_rows.append((lemma, key, gender, "ok", None, rank, count, band,
                          plural, conflict, amb_cand, senses_json))

        if gender != "amb":
            for r in rules:
                if not r["re"].search(key):
                    continue
                exc = key in r.get("exceptions", [])
                verified = 1 if (gender == GEN3[r["article"]] and not exc) else 0
                wr_rows.append((wid, r["id"], verified))
                if verified:
                    rule_counts[r["id"]] += 1
                # collect suspicious words for the report
                if r["id"] == "chen" and gender == "m":
                    report["der_chen"].append(lemma)
                if r["id"] == "in_fem" and gender == "m":
                    report["der_in"].append(lemma)
                if r["id"] == "ling_end" and gender == "n":
                    report["das_ling"].append(lemma)

    con.executemany(
        """INSERT INTO words(lemma, lemma_key, gender, status, exclude_reason,
           freq_rank, freq_count, cefr, plural, conflict, amb_candidate, senses_json)
           VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""", word_rows)
    con.executemany("INSERT INTO rules(id,kind,pattern,article,confidence,exceptions_json,explanation)"
                    " VALUES(?,?,?,?,?,?,?)",
                    [(r["id"], r["kind"], r["pattern"], r["article"], r["confidence"],
                      json.dumps(r.get("exceptions", [])), r["explanation"]) for r in rules])
    con.executemany("INSERT INTO word_rules(word_id, rule_id, verified) VALUES(?,?,?)", wr_rows)
    con.execute("""INSERT INTO folders(user_id, name, system)
                   SELECT '00000000-0000-4000-8000-000000000001', 'Fehler', 1
                   WHERE NOT EXISTS (SELECT 1 FROM folders WHERE user_id='00000000-0000-4000-8000-000000000001' AND name='Fehler')""")
    con.execute("INSERT INTO user_state(user_id, band, placement_done, prefs_json)"
                " VALUES('00000000-0000-4000-8000-000000000001', 'B1', 0, ?)",
                (json.dumps({"session_size": 10, "input_mode": "auto"}),))
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    ok_count = con.execute("SELECT COUNT(*) FROM words WHERE status='ok'").fetchone()[0]
    con.execute("""INSERT INTO dataset_version(imported_at, source_snapshot, word_count, excluded_count)
                   VALUES(?,?,?,?)""",
                (now, f"wordhoard v0.1.0 + german-nouns master + de-wiktionary-normalized, max_rank={args.max_rank}",
                 ok_count,
                 stats["excl_archaic"] + stats["excl_no_gender"] + stats["excl_plural_only"]
                 + stats["excl_noise"] + stats["excl_name"] + stats["excl_plural_frag"]
                 + stats["excl_not_in_duden"] + stats["excl_not_in_wik"]
                 + stats["excl_wik_name"]))
    con.commit()

    print("=== import stats ===")
    for k in ("total", "excl_archaic", "excl_noise", "excl_name", "excl_no_gender",
              "excl_plural_only", "excl_plural_frag", "excl_not_in_duden",
              "excl_not_in_wik", "excl_wik_name", "wik_gender_rescue",
              "wik_plural_fill", "gender_fix", "conflict_flagged", "amb",
              "amb_candidate"):
        print(f"{k}: {stats[k]}")
    ok = con.execute("SELECT COUNT(*) FROM words WHERE status='ok'").fetchone()[0]
    print("kept (status=ok):", ok)
    print("=== verified rule hits ===")
    for rid, n in sorted(rule_counts.items(), key=lambda x: -x[1]):
        print(f"{rid}: {n}")
    print("=== suspicious (rule says X, data says Y) ===")
    print("der-chen:", report["der_chen"][:10])
    print("der-in:", report["der_in"][:10])
    print("das-ling:", report["das_ling"][:10])
    print("gender conflicts:", report["conflicts"][:20])
    con.close()


if __name__ == "__main__":
    main()