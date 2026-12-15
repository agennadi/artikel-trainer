CREATE DATABASE IF NOT EXISTS wiktionary;

CREATE TABLE wiktionary.tags (
  id UInt64,
  tag String
) ENGINE=MergeTree ORDER BY id;
INSERT INTO wiktionary.tags SELECT * FROM sqlite('/Users/valerypetrov/workspace/artikel-trainer/data/sources/de_wiktionary_normalized.db', 'tags');

CREATE TABLE wiktionary.topics (
  id UInt64,
  topic String
) ENGINE=MergeTree ORDER BY id;
INSERT INTO wiktionary.topics SELECT * FROM sqlite('/Users/valerypetrov/workspace/artikel-trainer/data/sources/de_wiktionary_normalized.db', 'topics');

CREATE TABLE wiktionary.categories (
  id UInt64,
  category String
) ENGINE=MergeTree ORDER BY id;
INSERT INTO wiktionary.categories SELECT * FROM sqlite('/Users/valerypetrov/workspace/artikel-trainer/data/sources/de_wiktionary_normalized.db', 'categories');

CREATE TABLE wiktionary.entries (
  id UInt64,
  word String,
  pos Nullable(String),
  pos_title Nullable(String),
  lang_code Nullable(String),
  lang Nullable(String),
  etymology_text Nullable(String)
) ENGINE=MergeTree ORDER BY (word, id);
INSERT INTO wiktionary.entries SELECT * FROM sqlite('/Users/valerypetrov/workspace/artikel-trainer/data/sources/de_wiktionary_normalized.db', 'entries');

CREATE TABLE wiktionary.senses (
  id UInt64,
  entry_id UInt64,
  sense_index Nullable(String),
  alt_of Nullable(String),
  form_of Nullable(String)
) ENGINE=MergeTree ORDER BY entry_id;
INSERT INTO wiktionary.senses SELECT * FROM sqlite('/Users/valerypetrov/workspace/artikel-trainer/data/sources/de_wiktionary_normalized.db', 'senses');

CREATE TABLE wiktionary.glosses (
  id UInt64,
  sense_id UInt64,
  gloss_text String,
  gloss_order Nullable(Int64)
) ENGINE=MergeTree ORDER BY sense_id;
INSERT INTO wiktionary.glosses SELECT * FROM sqlite('/Users/valerypetrov/workspace/artikel-trainer/data/sources/de_wiktionary_normalized.db', 'glosses');

CREATE TABLE wiktionary.sense_tags (
  sense_id UInt64,
  tag_id UInt64
) ENGINE=MergeTree ORDER BY sense_id;
INSERT INTO wiktionary.sense_tags SELECT * FROM sqlite('/Users/valerypetrov/workspace/artikel-trainer/data/sources/de_wiktionary_normalized.db', 'sense_tags');

CREATE TABLE wiktionary.sense_topics (
  sense_id UInt64,
  topic_id UInt64
) ENGINE=MergeTree ORDER BY sense_id;
INSERT INTO wiktionary.sense_topics SELECT * FROM sqlite('/Users/valerypetrov/workspace/artikel-trainer/data/sources/de_wiktionary_normalized.db', 'sense_topics');

CREATE TABLE wiktionary.sense_categories (
  sense_id UInt64,
  category_id UInt64
) ENGINE=MergeTree ORDER BY sense_id;
INSERT INTO wiktionary.sense_categories SELECT * FROM sqlite('/Users/valerypetrov/workspace/artikel-trainer/data/sources/de_wiktionary_normalized.db', 'sense_categories');

CREATE TABLE wiktionary.examples (
  id UInt64,
  sense_id UInt64,
  text Nullable(String),
  ref Nullable(String),
  author Nullable(String),
  title Nullable(String),
  year Nullable(Int64),
  publisher Nullable(String),
  isbn Nullable(String),
  url Nullable(String)
) ENGINE=MergeTree ORDER BY sense_id;
INSERT INTO wiktionary.examples SELECT * FROM sqlite('/Users/valerypetrov/workspace/artikel-trainer/data/sources/de_wiktionary_normalized.db', 'examples');

CREATE TABLE wiktionary.translations (
  id UInt64,
  entry_id UInt64,
  lang String,
  lang_code Nullable(String),
  word String,
  sense_text Nullable(String),
  sense_index Nullable(String),
  roman Nullable(String)
) ENGINE=MergeTree ORDER BY entry_id;
INSERT INTO wiktionary.translations SELECT * FROM sqlite('/Users/valerypetrov/workspace/artikel-trainer/data/sources/de_wiktionary_normalized.db', 'translations');

CREATE TABLE wiktionary.translation_tags (
  translation_id UInt64,
  tag_id UInt64
) ENGINE=MergeTree ORDER BY translation_id;
INSERT INTO wiktionary.translation_tags SELECT * FROM sqlite('/Users/valerypetrov/workspace/artikel-trainer/data/sources/de_wiktionary_normalized.db', 'translation_tags');

CREATE TABLE wiktionary.sounds (
  id UInt64,
  entry_id UInt64,
  ipa Nullable(String),
  audio Nullable(String),
  mp3_url Nullable(String),
  ogg_url Nullable(String),
  rhymes Nullable(String)
) ENGINE=MergeTree ORDER BY entry_id;
INSERT INTO wiktionary.sounds SELECT * FROM sqlite('/Users/valerypetrov/workspace/artikel-trainer/data/sources/de_wiktionary_normalized.db', 'sounds');

CREATE TABLE wiktionary.sound_tags (
  sound_id UInt64,
  tag_id UInt64
) ENGINE=MergeTree ORDER BY sound_id;
INSERT INTO wiktionary.sound_tags SELECT * FROM sqlite('/Users/valerypetrov/workspace/artikel-trainer/data/sources/de_wiktionary_normalized.db', 'sound_tags');

CREATE TABLE wiktionary.forms (
  id UInt64,
  entry_id UInt64,
  form_text String,
  sense_index Nullable(String)
) ENGINE=MergeTree ORDER BY entry_id;
INSERT INTO wiktionary.forms SELECT * FROM sqlite('/Users/valerypetrov/workspace/artikel-trainer/data/sources/de_wiktionary_normalized.db', 'forms');

CREATE TABLE wiktionary.form_tags (
  form_id UInt64,
  tag_id UInt64
) ENGINE=MergeTree ORDER BY form_id;
INSERT INTO wiktionary.form_tags SELECT * FROM sqlite('/Users/valerypetrov/workspace/artikel-trainer/data/sources/de_wiktionary_normalized.db', 'form_tags');

CREATE TABLE wiktionary.form_topics (
  form_id UInt64,
  topic_id UInt64
) ENGINE=MergeTree ORDER BY form_id;
INSERT INTO wiktionary.form_topics SELECT * FROM sqlite('/Users/valerypetrov/workspace/artikel-trainer/data/sources/de_wiktionary_normalized.db', 'form_topics');

CREATE TABLE wiktionary.synonyms (
  id UInt64,
  entry_id UInt64,
  synonym_word String,
  sense_index Nullable(String)
) ENGINE=MergeTree ORDER BY entry_id;
INSERT INTO wiktionary.synonyms SELECT * FROM sqlite('/Users/valerypetrov/workspace/artikel-trainer/data/sources/de_wiktionary_normalized.db', 'synonyms');

CREATE TABLE wiktionary.synonym_tags (
  synonym_id UInt64,
  tag_id UInt64
) ENGINE=MergeTree ORDER BY synonym_id;
INSERT INTO wiktionary.synonym_tags SELECT * FROM sqlite('/Users/valerypetrov/workspace/artikel-trainer/data/sources/de_wiktionary_normalized.db', 'synonym_tags');

CREATE TABLE wiktionary.synonym_topics (
  synonym_id UInt64,
  topic_id UInt64
) ENGINE=MergeTree ORDER BY synonym_id;
INSERT INTO wiktionary.synonym_topics SELECT * FROM sqlite('/Users/valerypetrov/workspace/artikel-trainer/data/sources/de_wiktionary_normalized.db', 'synonym_topics');

CREATE TABLE wiktionary.entry_categories (
  entry_id UInt64,
  category_id UInt64
) ENGINE=MergeTree ORDER BY entry_id;
INSERT INTO wiktionary.entry_categories SELECT * FROM sqlite('/Users/valerypetrov/workspace/artikel-trainer/data/sources/de_wiktionary_normalized.db', 'entry_categories');

CREATE TABLE wiktionary.entry_tags (
  entry_id UInt64,
  tag_id UInt64
) ENGINE=MergeTree ORDER BY entry_id;
INSERT INTO wiktionary.entry_tags SELECT * FROM sqlite('/Users/valerypetrov/workspace/artikel-trainer/data/sources/de_wiktionary_normalized.db', 'entry_tags');

CREATE TABLE wiktionary.hyphenations (
  id UInt64,
  entry_id UInt64,
  hyphenation String
) ENGINE=MergeTree ORDER BY entry_id;
INSERT INTO wiktionary.hyphenations SELECT * FROM sqlite('/Users/valerypetrov/workspace/artikel-trainer/data/sources/de_wiktionary_normalized.db', 'hyphenations');


CREATE TABLE wiktionary.nouns (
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

INSERT INTO wiktionary.nouns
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
FROM wiktionary.entries e
INNER JOIN (
  SELECT ec.entry_id AS eid, groupUniqArray(gm.g) AS genders
  FROM wiktionary.entry_categories ec
  INNER JOIN (
    SELECT cat_id, arrayJoin(genders_arr) AS g FROM (
      SELECT id AS cat_id, ['m'] AS genders_arr
        FROM wiktionary.categories WHERE category = 'Substantiv m (Deutsch)'
      UNION ALL
      SELECT id, ['f'] FROM wiktionary.categories
        WHERE category = 'Substantiv f (Deutsch)'
      UNION ALL
      SELECT id, ['n'] FROM wiktionary.categories
        WHERE category = 'Substantiv n (Deutsch)'
      UNION ALL
      SELECT id, ['m', 'f', 'n'] FROM wiktionary.categories
        WHERE category = 'Substantiv drei Genera (Deutsch)'
      UNION ALL
      SELECT id, ['m', 'f', 'n'] FROM wiktionary.categories
        WHERE category = 'Substantiv zwei Genera (Deutsch)'
    )
  ) gm ON gm.cat_id = ec.category_id
  GROUP BY ec.entry_id
) g ON g.eid = e.id
LEFT JOIN (
  SELECT f.entry_id AS eid, any(f.form_text) AS form_text
  FROM wiktionary.forms f
  INNER JOIN (
    SELECT ft.form_id AS fid
    FROM wiktionary.form_tags ft
    INNER JOIN wiktionary.tags t ON t.id = ft.tag_id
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
  FROM wiktionary.sounds
  GROUP BY entry_id
) sn ON sn.eid = e.id
LEFT JOIN (
  SELECT entry_id AS eid, any(word) AS word
  FROM wiktionary.translations
  WHERE lang_code = 'ru'
  GROUP BY entry_id
) ru ON ru.eid = e.id
LEFT JOIN (
  SELECT s.entry_id AS eid, any(g.gloss_text) AS gloss_text
  FROM wiktionary.senses s
  INNER JOIN wiktionary.glosses g ON g.sense_id = s.id
  WHERE g.gloss_text != ''
  GROUP BY s.entry_id
) gl ON gl.eid = e.id
LEFT JOIN (
  SELECT entry_id AS eid, count() AS n
  FROM wiktionary.senses
  GROUP BY entry_id
) ns ON ns.eid = e.id
WHERE e.lang_code = 'de' AND e.pos = 'noun';

CREATE VIEW wiktionary.noun_gender_stats AS
SELECT gender, count() AS n FROM wiktionary.nouns GROUP BY gender;

