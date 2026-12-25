#!/usr/bin/env python3
"""Smoke tests (golden scenarios) for the Artikel-Trainer MVP. Run with the server up."""
import json
import os
import sqlite3
import urllib.error
import urllib.request

BASE = os.environ.get("ARTIKEL_BASE", "http://127.0.0.1:8096")
DB = "data/app.db"
USER = "11111111-2222-4333-8444-555555555555"  # fixed test identity


def req(method, path, body=None):
    r = urllib.request.Request(
        BASE + path, method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Content-Type": "application/json", "X-User-Id": USER})
    with urllib.request.urlopen(r) as resp:
        return json.loads(resp.read())


def raw(path):
    with urllib.request.urlopen(BASE + path) as resp:
        return resp.status, resp.read()


passed = []


def check(name, cond, extra=""):
    passed.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra else ""))


# 1. meta + static
meta = req("GET", "/api/meta")
check("meta: bands", meta["bands"] == ["A1", "A2", "B1", "B2", "C1"])
check("meta: dataset loaded", meta["dataset"]["words"] > 6000, meta["dataset"]["words"])
for p in ["/", "/app.js", "/style.css"]:
    code, body = raw(p)
    check(f"static {p}", code == 200 and len(body) > 500, f"{len(body)}b")

# 2. deterministic rule explanation: folder with a verified -ung word
con = sqlite3.connect(DB)
wid = con.execute("""SELECT wr.word_id FROM word_rules wr JOIN words w ON w.id=wr.word_id
                     WHERE wr.rule_id='ung' AND wr.verified=1 AND w.status='ok'
                       AND w.lemma_key LIKE '%ung'
                     ORDER BY w.freq_rank LIMIT 1""").fetchone()[0]
lemma = con.execute("SELECT lemma FROM words WHERE id=?", (wid,)).fetchone()[0]
con.close()
folder = req("POST", "/api/folders", {"name": "Тест-папка"})
req("POST", f"/api/folders/{folder['id']}/words", {"word_id": wid})
drill = req("POST", "/api/sessions", {"mode": "drill", "folder_id": folder["id"]})
card = req("GET", f"/api/sessions/{drill['session_id']}/next")
check("drill: -ung word served", card["lemma"] == lemma, lemma)
wrong = "der" if card["expected"] != "der" else "das"
fb = req("POST", f"/api/sessions/{drill['session_id']}/answer",
         {"word_id": card["word_id"], "given": wrong, "ms": 100})
check("rule explanation matches word suffix", "-ung" in (fb.get("explanation") or ""),
      (fb.get("explanation") or "")[:60])
check("wrong answer marked incorrect", fb["correct"] is False)
req("POST", f"/api/sessions/{drill['session_id']}/finish", {})

# 3. amb word -> sentence_cloze
bands_words = req("GET", "/api/words?q=Band&limit=10")
band_id = next(w["id"] for w in bands_words if w["lemma"] == "Band" and w["amb"])
req("POST", f"/api/folders/{folder['id']}/words", {"word_id": band_id})
drill2 = req("POST", "/api/sessions", {"mode": "drill", "folder_id": folder["id"], "size": 5})
seen_types = set()
for _ in range(5):
    c = req("GET", f"/api/sessions/{drill2['session_id']}/next")
    if c.get("done"):
        break
    seen_types.add(c["prompt_type"])
    if c["prompt_type"] == "sentence_cloze":
        check("sentence_cloze: blank in prompt", "___" in c["prompt"], c["prompt"][:50])
        check("sentence_cloze: expected article valid", c["expected"] in ("der", "die", "das"))
        req("POST", f"/api/sessions/{drill2['session_id']}/answer",
            {"word_id": c["word_id"], "given": c["expected"], "ms": 100})
    else:
        req("POST", f"/api/sessions/{drill2['session_id']}/answer",
            {"word_id": c["word_id"], "given": "der", "ms": 100})
check("drill mixes amb sentence prompts", "sentence_cloze" in seen_types, str(seen_types))
req("POST", f"/api/sessions/{drill2['session_id']}/finish", {})

# 4. pluralia tantum excluded
eltern = req("GET", "/api/words?q=Eltern&limit=5")
el = next((w for w in eltern if w["lemma"] == "Eltern"), None)
check("Eltern excluded (plural_only)", el is not None and el["status"] == "excluded",
      el["status"] if el else "not found")
ferien = req("GET", "/api/words?q=Ferien&limit=5")
fe = next((w for w in ferien if w["lemma"] == "Ferien"), None)
check("Ferien excluded (plural_only)", fe is not None and fe["status"] == "excluded")

# 5. frequency filter: no word beyond rank 20000 in the ok bank
con = sqlite3.connect(DB)
mx = con.execute("SELECT MAX(freq_rank) FROM words WHERE status='ok'").fetchone()[0]
con.close()
check("frequency filter rank<=20000", mx is not None and mx <= 20000, f"max={mx}")

# 6. band adaptation: two all-correct sessions of 15 -> B1 -> B2
req("PUT", "/api/user/state", {"band": "B1"})
for sess_i in range(2):
    s = req("POST", "/api/sessions", {"size": 15, "seed": 100 + sess_i})
    for _ in range(15):
        c = req("GET", f"/api/sessions/{s['session_id']}/next")
        if c.get("done"):
            break
        req("POST", f"/api/sessions/{s['session_id']}/answer",
            {"word_id": c["word_id"], "given": c["expected"], "ms": 200})
    fin = req("POST", f"/api/sessions/{s['session_id']}/finish", {})
    if sess_i == 1:
        check("band promoted after 2 perfect sessions",
              fin.get("band_change") and fin["band_change"]["to"] == "B2",
              str(fin.get("band_change")))
meta2 = req("GET", "/api/meta")
check("band persisted", meta2["band"] == "B2", meta2["band"])

# 7. settings round-trip + 3-button prompts + no tip on correct
req("PUT", "/api/user/state", {"prefs": {"session_size": 7}})
meta3 = req("GET", "/api/meta")
check("prefs saved", meta3["prefs"]["session_size"] == 7)
s = req("POST", "/api/sessions", {"size": 3})
c = req("GET", f"/api/sessions/{s['session_id']}/next")
check("prompts are 3-button choice",
      c.get("prompt_type") == "choice" and c.get("options") == ["der", "die", "das"],
      c.get("prompt_type"))
fb7 = req("POST", f"/api/sessions/{s['session_id']}/answer",
          {"word_id": c["word_id"], "given": c["expected"], "ms": 100})
check("no tip on correct answer", "explanation" not in fb7 and "fallback" not in fb7)
req("POST", f"/api/sessions/{s['session_id']}/finish", {})

# 8. stats populated
stats = req("GET", "/api/stats/summary")
check("stats: answers logged", stats["total"] >= 30, stats["total"])
conf = req("GET", "/api/stats/confusion")
check("stats: confusion rows", isinstance(conf, list))
rules = req("GET", "/api/stats/rules")
check("stats: rules progress", len(rules) >= 10, len(rules))

# 9. folder CRUD
req("POST", f"/api/folders/{folder['id']}/words", {"word_id": band_id})  # idempotent
req("DELETE", f"/api/folders/{folder['id']}/words/{wid}")
folders = req("GET", "/api/folders")
tf = next(f for f in folders if f["id"] == folder["id"])
check("folder word removed", tf["n"] == 1, tf["n"])
req("DELETE", f"/api/folders/{folder['id']}")
folders = req("GET", "/api/folders")
check("folder deleted", all(f["id"] != folder["id"] for f in folders))

# 10. dataset rule invariants (regression for the word_id shift bug)
import re as _re
con = sqlite3.connect(DB)
bad_g = con.execute("""SELECT COUNT(*) FROM word_rules wr JOIN words w ON w.id=wr.word_id
  JOIN rules r ON r.id=wr.rule_id WHERE wr.verified=1
  AND w.gender != CASE r.article WHEN 'der' THEN 'm' WHEN 'die' THEN 'f' ELSE 'n' END""").fetchone()[0]
bad_p = 0
for pat, key in con.execute("""SELECT r.pattern, w.lemma_key FROM word_rules wr
  JOIN words w ON w.id=wr.word_id JOIN rules r ON r.id=wr.rule_id
  WHERE wr.verified=1 AND r.kind='suffix'"""):
    if not _re.search(pat, key):
        bad_p += 1
szene = [x[0] for x in con.execute("""SELECT r.id FROM word_rules wr JOIN rules r ON r.id=wr.rule_id
  JOIN words w ON w.id=wr.word_id WHERE w.lemma_key='szene' AND wr.verified=1""")]
con.close()
check("verified rules: gender invariant", bad_g == 0, bad_g)
check("verified rules: pattern invariant", bad_p == 0, bad_p)
check("Szene tagged with -e rule (not -er)", szene == ["e_final"], szene)

# 11. error folder: wrong -> auto-added, correct -> removed, repeats next session
con2 = sqlite3.connect(DB)
con2.execute("""DELETE FROM folder_words WHERE folder_id IN
                (SELECT id FROM folders WHERE name='Fehler' AND user_id=?)""", (USER,))
con2.commit()
def in_fehler(word_id):
    return con2.execute("""SELECT COUNT(*) FROM folder_words fw JOIN folders f ON f.id=fw.folder_id
                           WHERE f.name='Fehler' AND f.user_id=? AND fw.word_id=?""", (USER, word_id)).fetchone()[0]
s = req("POST", "/api/sessions", {"size": 3, "seed": 42})
c = req("GET", f"/api/sessions/{s['session_id']}/next")
wrong_a = "das" if c["expected"] != "das" else "der"
req("POST", f"/api/sessions/{s['session_id']}/answer",
    {"word_id": c["word_id"], "given": wrong_a, "ms": 1})
check("wrong answer -> Fehler folder", in_fehler(c["word_id"]) == 1, in_fehler(c["word_id"]))
fin = req("POST", f"/api/sessions/{s['session_id']}/finish", {})
check("finish summary right/total/wrong",
      fin.get("right") == 0 and fin.get("total") == 1 and fin.get("wrong") == 1, fin)
s2 = req("POST", "/api/sessions", {"size": 3, "seed": 43})
c2 = req("GET", f"/api/sessions/{s2['session_id']}/next")
check("mistake repeats first in next session", c2.get("word_id") == c["word_id"],
      (c2.get("word_id"), c["word_id"]))
req("POST", f"/api/sessions/{s2['session_id']}/answer",
    {"word_id": c2["word_id"], "given": c2["expected"], "ms": 1})
st_row = con2.execute("""SELECT stage FROM folder_words fw JOIN folders f ON f.id=fw.folder_id
                         WHERE f.name='Fehler' AND fw.word_id=?""", (c2["word_id"],)).fetchone()
check("correct answer -> redeemed, stage 1 (scheduled repeat)", st_row is not None and st_row[0] == 1, st_row)
req("POST", f"/api/sessions/{s2['session_id']}/finish", {})
con2.close()

# 12. stale session -> 404 с флагом stale (фронтенд сбрасывается на стартовый экран)
try:
    req("GET", "/api/sessions/999999/next")
    check("stale session -> 404", False, "no error raised")
except urllib.error.HTTPError as he:
    body = json.loads(he.read())
    check("stale session -> 404 stale flag", he.code == 404 and body.get("stale") is True, body)

# 13. mistake schedule: redeem -> +2 -> +4 -> +8 -> +16 sessions; wrong resets; graduate
con3 = sqlite3.connect(DB)
con3.execute("""DELETE FROM folder_words WHERE folder_id IN
                (SELECT id FROM folders WHERE name='Fehler' AND user_id=?)""", (USER,))
con3.execute("UPDATE user_state SET session_count=0 WHERE user_id=?", (USER,))
con3.commit()
def queue_of(sid):
    return json.loads(con3.execute("SELECT queue_json FROM sessions WHERE id=?", (sid,)).fetchone()[0])
def stage_of(word_id):
    return con3.execute("""SELECT stage, due_session FROM folder_words fw JOIN folders f ON f.id=fw.folder_id
                          WHERE f.name='Fehler' AND f.user_id=? AND fw.word_id=?""", (USER, word_id)).fetchone()
def answer_wrong_or_right(sess, word_id, right):
    c = req("GET", f"/api/sessions/{sess}/next")
    assert c["word_id"] == word_id, (c["word_id"], word_id)
    given = c["expected"] if right else ("das" if c["expected"] != "das" else "der")
    req("POST", f"/api/sessions/{sess}/answer", {"word_id": word_id, "given": given, "ms": 1})
    return c
# session 1 (count=1): wrong -> redemption (stage 0)
s1 = req("POST", "/api/sessions", {"size": 3, "seed": 1})
c1 = req("GET", f"/api/sessions/{s1['session_id']}/next")
w = c1["word_id"]
req("POST", f"/api/sessions/{s1['session_id']}/answer",
    {"word_id": w, "given": "das" if c1["expected"] != "das" else "der", "ms": 1})
stg = stage_of(w)
check("wrong -> Fehler stage 0", stg is not None and stg[0] == 0 and stg[1] is None, stg)
# session 2 (count=2): appears first (redemption), right -> stage 1, due = 2+2 = 4
s2 = req("POST", "/api/sessions", {"size": 3, "seed": 2})
check("redemption word in next session queue", w in queue_of(s2["session_id"]))
answer_wrong_or_right(s2["session_id"], w, right=True)
stg = stage_of(w)
check("redeemed -> stage 1, due=count+2", stg[0] == 1 and stg[1] == 4, stg)
# session 3 (count=3): not due yet; session 4 (count=4): due, right -> stage 2, due = 4+4 = 8
s3 = req("POST", "/api/sessions", {"size": 3, "seed": 3})
check("not due at count 3", w not in queue_of(s3["session_id"]))
s4 = req("POST", "/api/sessions", {"size": 3, "seed": 4})
check("due at count 4", w in queue_of(s4["session_id"]))
answer_wrong_or_right(s4["session_id"], w, right=True)
stg = stage_of(w)
check("check 1 passed -> stage 2, due=4+4=8", stg[0] == 2 and stg[1] == 8, stg)
# wrong at a check -> reset to stage 0 (repayment from scratch)
con3.execute("""UPDATE folder_words SET due_session=5
                WHERE folder_id IN (SELECT id FROM folders WHERE name='Fehler' AND user_id=?)
                  AND word_id=?""", (USER, w))
con3.commit()
s5 = req("POST", "/api/sessions", {"size": 3, "seed": 5})
answer_wrong_or_right(s5["session_id"], w, right=False)
stg = stage_of(w)
check("wrong at check -> reset to stage 0", stg[0] == 0 and stg[1] is None, stg)
# graduate: stage 4 + right -> removed from Fehler
con3.execute("""UPDATE folder_words SET stage=4, due_session=6
                WHERE folder_id IN (SELECT id FROM folders WHERE name='Fehler' AND user_id=?)
                  AND word_id=?""", (USER, w))
con3.commit()
s6 = req("POST", "/api/sessions", {"size": 3, "seed": 6})
answer_wrong_or_right(s6["session_id"], w, right=True)
check("graduated after stage 4 correct -> removed", stage_of(w) is None, stage_of(w))
con3.close()

bad = [n for n, ok in passed if not ok]
print(f"\n{len(passed) - len(bad)}/{len(passed)} passed" + (f"; FAILED: {bad}" if bad else ""))
raise SystemExit(1 if bad else 0)