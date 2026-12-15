#!/usr/bin/env python3
"""Generate pipeline/clickhouse_load.sql from the Wiktionary SQLite schema.

Emits CREATE TABLE (MergeTree, per-table ORDER BY) + INSERT ... SELECT *
FROM sqlite(...) for every non-empty table, plus a derived analytics table
(nouns: gender/plural/ipa/ru-translation per noun entry).
Run: clickhouse local --path data/clickhouse < pipeline/clickhouse_load.sql
Python 3.9+, stdlib only. ASCII-only source.
"""
import os
import re
import sqlite3

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
WIK = os.path.join(ROOT, "data", "sources", "de_wiktionary_normalized.db")
OUT = os.path.join(HERE, "clickhouse_load.sql")
DB = "wiktionary"

# tables with zero rows: skip
EMPTY = {"antonym_tags", "antonyms", "derived_terms", "raw_glosses",
         "related_terms", "sqlite_sequence"}
# ORDER BY keys for point lookups (entry_id / word / sense_id)
ORDER = {
    "entries": "(word, id)", "tags": "id", "categories": "id", "topics": "id",
    "entry_tags": "entry_id", "entry_categories": "entry_id",
    "senses": "entry_id", "glosses": "sense_id", "forms": "entry_id",
    "form_tags": "form_id", "form_topics": "form_id",
    "translations": "entry_id", "translation_tags": "translation_id",
    "sounds": "entry_id", "sound_tags": "sound_id", "examples": "sense_id",
    "synonyms": "entry_id", "synonym_tags": "synonym_id",
    "synonym_topics": "synonym_id", "sense_tags": "sense_id",
    "sense_topics": "sense_id", "sense_categories": "sense_id",
    "hyphenations": "entry_id",
}
# INTEGER columns holding small/signed values -> Int64 (nullable when possible)
SIGNED = {"gloss_order", "year"}
COL_RE = re.compile(r"^([a-z0-9_]+)\s+(INTEGER|TEXT|REAL|BLOB)(.*)$")


def ch_type(col, typ, notnull):
    if typ == "INTEGER":
        if col in SIGNED:
            return "Nullable(Int64)" if not notnull else "Int64"
        return "UInt64"
    return "String" if notnull else "Nullable(String)"


def main():
    con = sqlite3.connect("file:" + WIK + "?mode=ro", uri=True)
    ddl = dict(con.execute(
        "SELECT name, sql FROM sqlite_master WHERE type='table' "
        "AND name NOT LIKE 'sqlite_%'"))
    counts = {n: con.execute('SELECT COUNT(*) FROM "%s"' % n).fetchone()[0]
              for n in ddl}
    out = ["CREATE DATABASE IF NOT EXISTS %s;" % DB, ""]
    n_tables = 0
    for name, sql in ddl.items():
        if name in EMPTY or counts.get(name, 0) == 0:
            continue
        body = sql[sql.index("(") + 1: sql.rindex(")")]
        coldefs = []
        for line in body.splitlines():
            line = line.strip().rstrip(",")
            m = COL_RE.match(line)
            if not m:
                continue  # PRIMARY KEY / FOREIGN KEY / constraint lines
            col, typ, rest = m.groups()
            notnull = "NOT NULL" in rest
            if col == "id" and "AUTOINCREMENT" in rest.upper():
                coldefs.append("id UInt64")
            else:
                coldefs.append("%s %s" % (col, ch_type(col, typ, notnull)))
        order = ORDER.get(name, "tuple()")
        out.append("CREATE TABLE %s.%s (\n  %s\n) ENGINE=MergeTree ORDER BY %s;"
                   % (DB, name, ",\n  ".join(coldefs), order))
        out.append("INSERT INTO %s.%s SELECT * FROM sqlite('%s', '%s');"
                   % (DB, name, WIK, name))
        out.append("")
        n_tables += 1

    # --- derived: nouns (gender + plural + ipa + ru translation per noun) ---
    # gender sources: 'Substantiv m/f/n (Deutsch)' categories; 'drei/zwei
    # Genera' categories mark ambiguous-gender nouns (-> 'amb').
    out.append("""
CREATE TABLE {db}.nouns (
  entry_id UInt64,
  word String,
  word_key String,
  genders Array(String),
  gender String,              -- m|f|n|amb (amb = multi-gender entry)
  plural String,              -- nominative plural form text (incl. article)
  ipa String,
  audio String,
  ru_translation String,
  gloss_first String,
  n_senses UInt64
) ENGINE=MergeTree ORDER BY word_key;

INSERT INTO {db}.nouns
SELECT
  e.id,
  e.word,
  lower(e.word),
  g.genders,
  if(length(g.genders) = 1, g.genders[1], 'amb'),
  if(pl.form_text != '', pl.form_text, ''),
  if(sn.ipa IS NULL, '', sn.ipa),
  if(sn.audio IS NULL, '', sn.audio),
  if(ru.word IS NULL, '', ru.word),
  if(gl.gloss_text IS NULL, '', gl.gloss_text),
  if(ns.n IS NULL, 0, ns.n)
FROM {db}.entries e
INNER JOIN (
  SELECT ec.entry_id AS eid, groupUniqArray(gm.g) AS genders
  FROM {db}.entry_categories ec
  INNER JOIN (
    SELECT cat_id, arrayJoin(genders_arr) AS g FROM (
      SELECT id AS cat_id, ['m'] AS genders_arr
        FROM {db}.categories WHERE category = 'Substantiv m (Deutsch)'
      UNION ALL
      SELECT id, ['f'] FROM {db}.categories
        WHERE category = 'Substantiv f (Deutsch)'
      UNION ALL
      SELECT id, ['n'] FROM {db}.categories
        WHERE category = 'Substantiv n (Deutsch)'
      UNION ALL
      SELECT id, ['m', 'f', 'n'] FROM {db}.categories
        WHERE category = 'Substantiv drei Genera (Deutsch)'
      UNION ALL
      SELECT id, ['m', 'f', 'n'] FROM {db}.categories
        WHERE category = 'Substantiv zwei Genera (Deutsch)'
    )
  ) gm ON gm.cat_id = ec.category_id
  GROUP BY ec.entry_id
) g ON g.eid = e.id
LEFT JOIN (
  SELECT f.entry_id AS eid, any(f.form_text) AS form_text
  FROM {db}.forms f
  INNER JOIN (
    SELECT ft.form_id AS fid
    FROM {db}.form_tags ft
    INNER JOIN {db}.tags t ON t.id = ft.tag_id
    WHERE t.tag IN ('nominative', 'plural')
    GROUP BY ft.form_id
    HAVING countDistinct(t.tag) = 2
  ) np ON np.fid = f.id
  GROUP BY f.entry_id
) pl ON pl.eid = e.id
LEFT JOIN (
  SELECT entry_id AS eid,
         anyIf(ipa, ipa IS NOT NULL) AS ipa,
         anyIf(audio, audio IS NOT NULL) AS audio
  FROM {db}.sounds
  GROUP BY entry_id
) sn ON sn.eid = e.id
LEFT JOIN (
  SELECT entry_id AS eid, any(word) AS word
  FROM {db}.translations
  WHERE lang_code = 'ru'
  GROUP BY entry_id
) ru ON ru.eid = e.id
LEFT JOIN (
  SELECT s.entry_id AS eid, any(g.gloss_text) AS gloss_text
  FROM {db}.senses s
  INNER JOIN {db}.glosses g ON g.sense_id = s.id
  WHERE g.gloss_text != ''
  GROUP BY s.entry_id
) gl ON gl.eid = e.id
LEFT JOIN (
  SELECT entry_id AS eid, count() AS n
  FROM {db}.senses
  GROUP BY entry_id
) ns ON ns.eid = e.id
WHERE e.lang_code = 'de' AND e.pos = 'noun';

CREATE VIEW {db}.noun_gender_stats AS
SELECT gender, count() AS n FROM {db}.nouns GROUP BY gender;
""".format(db=DB))

    with open(OUT, "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")
    print("wrote %s: %d raw tables + nouns" % (OUT, n_tables))


if __name__ == "__main__":
    main()