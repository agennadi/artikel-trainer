#!/usr/bin/env python3
"""Backend for the German article trainer: REST API + static files.

Stdlib only, Python 3.9+. Implements sections 5/6/7/10 of the architecture doc:
session builder (30% new from band + 70% due), SM-2, adaptive band,
rule explanations (verified rules only), sentence cloze for amb words, folders.

Run:  python3 server.py [--port 8765] [--host 127.0.0.1]
"""
import argparse
import json
import os
import random
import re
import sqlite3
import uuid
from datetime import date, datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs, unquote

ROOT = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(ROOT, "data", "app.db")
WEB_DIR = os.path.join(ROOT, "web")
BANDS = ["A1", "A2", "B1", "B2", "C1"]
ART3 = {"m": "der", "f": "die", "n": "das"}
CONTENT_TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
                 ".css": "text/css; charset=utf-8", ".json": "application/json",
                 ".svg": "image/svg+xml", ".png": "image/png", ".ico": "image/x-icon"}


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def get_db():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    return con


# ---------------------------------------------------------------- user state
def get_user_state(con, uid):
    st = con.execute("SELECT * FROM user_state WHERE user_id=?", (uid,)).fetchone()
    if st is None:
        con.execute("INSERT INTO user_state(user_id, band, prefs_json) VALUES(?,'B1',?)",
                    (uid, json.dumps({"session_size": 10, "input_mode": "auto"})))
        con.commit()
        st = con.execute("SELECT * FROM user_state WHERE user_id=?", (uid,)).fetchone()
    return st


def prefs_of(st):
    try:
        return json.loads(st["prefs_json"] or "{}")
    except ValueError:
        return {}


# ---------------------------------------------------------------- prompts
def build_prompt(con, word, band, turn, prefs):
    """Returns the prompt dict for a word. amb words rotate through their senses
    deterministically by session position (stateless)."""
    base = {"word_id": word["id"], "lemma": word["lemma"], "cefr": word["cefr"],
            "freq_rank": word["freq_rank"]}
    if word["gender"] == "amb":
        senses = json.loads(word["senses_json"])
        sense = senses[turn % len(senses)]
        return dict(base, prompt_type="sentence_cloze",
                    prompt=sense["example"].replace("{ART}", "___"),
                    options=["der", "die", "das"], expected=sense["article"],
                    gloss_ru=sense["gloss_ru"],
                    full_sentence=sense["example"].replace("{ART}", sense["article"]))
    expected = ART3[word["gender"]]
    return dict(base, prompt_type="choice", prompt=f"___ {word['lemma']}",
                options=["der", "die", "das"], expected=expected)


ERROR_FOLDER = "Fehler"
INTERVALS = [2, 4, 8, 16]  # sessions between repetition checks after redemption


def ensure_error_folder(con, uid):
    """System folder for wrong answers; created lazily if missing."""
    row = con.execute("SELECT id FROM folders WHERE user_id=? AND name=?",
                      (uid, ERROR_FOLDER)).fetchone()
    if row:
        return row["id"]
    return con.execute("INSERT INTO folders(user_id, name, system) VALUES(?,?,1)",
                       (uid, ERROR_FOLDER)).lastrowid


def norm_article(given):
    s = (given or "").strip().lower()
    return {"der": "der", "die": "die", "das": "das", "m": "der", "f": "die", "n": "das"}.get(s)


def rule_explanation(con, word_id, lemma_key):
    """Verified rules only, exceptions excluded (architecture doc section 4)."""
    rows = con.execute(
        """SELECT r.id, r.explanation, r.exceptions_json
           FROM word_rules wr JOIN rules r ON r.id = wr.rule_id
           WHERE wr.word_id=? AND wr.verified=1""", (word_id,)).fetchall()
    out = []
    for r in rows:
        try:
            exc = json.loads(r["exceptions_json"] or "[]")
        except ValueError:
            exc = []
        if lemma_key not in exc:
            out.append(r["explanation"])
    return out or None


# ---------------------------------------------------------------- SRS (SM-2)
def sm2_update(q, reps, ease, state):
    interval = state.get("interval", 0)
    if q < 3:
        reps, interval = 0, 1
    else:
        if reps == 0:
            interval = 1
        elif reps == 1:
            interval = 6
        else:
            interval = max(1, round(interval * ease))
        reps += 1
        ease = max(1.3, min(2.8, ease + (0.1 - (5 - q) * (0.08 + (5 - q) * 0.02))))
    due = (date.today() + timedelta(days=interval)).isoformat()
    state = dict(state, interval=interval)
    return reps, ease, interval, due, json.dumps(state)


def touch_card(con, word_id, correct, uid):
    c = con.execute("SELECT * FROM cards WHERE user_id=? AND word_id=?", (uid, word_id)).fetchone()
    if c is None:
        reps, ease, interval, due, state_json = sm2_update(5 if correct else 1, 0, 2.5, {})
        con.execute("""INSERT INTO cards(user_id, word_id, srs_state_json, due, reps, lapses, ease, last_answer)
                       VALUES(?,?,?,?,?,?,?,?)""",
                    (uid, word_id, state_json, due, reps, 0 if correct else 1, ease, now_iso()))
    else:
        try:
            state = json.loads(c["srs_state_json"] or "{}")
        except ValueError:
            state = {}
        lapses = c["lapses"] + (0 if correct else 1)
        reps, ease, interval, due, state_json = sm2_update(
            5 if correct else 1, c["reps"], c["ease"], state)
        con.execute("""UPDATE cards SET srs_state_json=?, due=?, reps=?, lapses=?, ease=?, last_answer=?
                       WHERE user_id=? AND word_id=?""",
                    (state_json, due, reps, lapses, ease, now_iso(), uid, word_id))


# ---------------------------------------------------------------- sessions
def build_queue(con, mode, size, folder_id, seed, uid):
    rng = random.Random(seed)
    st = get_user_state(con, uid)
    band = st["band"]
    today = date.today().isoformat()
    if mode == "drill" and folder_id:
        rows = con.execute(
            """SELECT w.id FROM folder_words fw JOIN words w ON w.id=fw.word_id
               WHERE fw.folder_id=? AND w.status='ok'""", (folder_id,)).fetchall()
        queue = [r["id"] for r in rows]
        rng.shuffle(queue)
        return queue[:size], band
    # mistake words (system "Fehler" folder) repeat until answered correctly
    mistakes = []
    err = con.execute("SELECT id FROM folders WHERE user_id=? AND name=?",
                      (uid, ERROR_FOLDER)).fetchone()
    if err:
        count = st["session_count"] or 0
        mistakes = [r["word_id"] for r in con.execute(
            """SELECT fw.word_id FROM folder_words fw JOIN words w ON w.id=fw.word_id
               WHERE fw.folder_id=? AND w.status='ok'
                 AND (fw.stage=0 OR fw.due_session<=?)
               ORDER BY fw.rowid""",
            (err["id"], count)).fetchall()]
    due = [r["word_id"] for r in con.execute(
        """SELECT c.word_id FROM cards c JOIN words w ON w.id=c.word_id
           WHERE c.user_id=? AND c.due<=? AND w.status='ok'
             AND NOT (w.conflict=1 AND w.gender!='amb')
           ORDER BY c.due LIMIT ?""", (uid, today, size)).fetchall()]
    n_new = max(1, round(size * 0.3))
    pool = [r["id"] for r in con.execute(
        """SELECT w.id FROM words w LEFT JOIN cards c ON c.word_id=w.id AND c.user_id=?
           WHERE w.status='ok' AND w.conflict=0 AND c.word_id IS NULL AND w.cefr=?
           ORDER BY w.freq_rank LIMIT 150""", (uid, band)).fetchall()]
    if not pool:  # band exhausted -> fall back to any level
        pool = [r["id"] for r in con.execute(
            """SELECT w.id FROM words w LEFT JOIN cards c ON c.word_id=w.id AND c.user_id=?
               WHERE w.status='ok' AND w.conflict=0 AND c.word_id IS NULL
               ORDER BY w.freq_rank LIMIT 150""", (uid,)).fetchall()]
    new = rng.sample(pool, min(n_new, len(pool)))
    rev = due[:max(0, size - len(new))]
    if len(rev) + len(new) < size:  # due queue short -> top up with more new words
        extra = [w for w in pool if w not in set(new)]
        new += extra[:size - len(rev) - len(new)]
    queue = rev + new
    rng.shuffle(queue)
    mset = set(mistakes)
    queue = mistakes + [w for w in queue if w not in mset]
    return queue[:size], band


def update_band(con, uid):
    """Sliding window of last 30 answers; >=85% over >=2 sessions -> up,
    <=60% -> down (architecture doc section 5)."""
    rows = con.execute(
        """SELECT correct, session_id FROM answers WHERE user_id=?
           ORDER BY ts DESC, id DESC LIMIT 30""", (uid,)).fetchall()
    if len(rows) < 30:
        return None
    st0 = get_user_state(con, uid)
    if st0["last_band_change"]:
        n_since = con.execute(
            "SELECT COUNT(*) FROM answers WHERE user_id=? AND ts>?",
            (uid, st0["last_band_change"])).fetchone()[0]
        if n_since < 15:  # hysteresis: >=15 fresh answers between band changes
            return None
    acc = sum(r["correct"] for r in rows) / len(rows)
    n_sessions = len({r["session_id"] for r in rows if r["session_id"] is not None})
    st = get_user_state(con, uid)
    band = st["band"]
    i = BANDS.index(band) if band in BANDS else 2
    new = band
    if acc >= 0.85 and n_sessions >= 2 and i < len(BANDS) - 1:
        new = BANDS[i + 1]
    elif acc <= 0.60 and i > 0:
        new = BANDS[i - 1]
    if new != band:
        con.execute("UPDATE user_state SET band=?, last_band_change=? WHERE user_id=?",
                    (new, now_iso(), uid))
        con.commit()
        return {"from": band, "to": new, "accuracy": round(acc, 2)}
    return None


# ---------------------------------------------------------------- handlers
class Handler(BaseHTTPRequestHandler):
    server_version = "ArtikelTrainer/0.1"

    # -- helpers
    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False)
        if isinstance(body, str):
            body = body.encode("utf-8")
        data = body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _json(self):
        length = int(self.headers.get("Content-Length") or 0)
        if not length:
            return {}
        try:
            return json.loads(self.rfile.read(length).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return None

    def log_message(self, format, *args):
        pass  # keep test output readable

    def _route(self, method):
        parsed = urlparse(self.path)
        path, qs = parsed.path, parse_qs(parsed.query)
        try:
            uid = str(uuid.UUID(self.headers.get("X-User-Id") or ""))
        except ValueError:
            return self._send(400, {"error": "missing or invalid X-User-Id header"})
        con = get_db()
        try:
            return self._dispatch(method, path, qs, con, uid)
        except FileNotFoundError:
            self._send(404, {"error": "not found"})
        except ValueError as e:
            self._send(400, {"error": str(e)})
        finally:
            con.close()

    def _dispatch(self, method, path, qs, con, uid):
        m = method
        # ---- meta / user state
        if m == "GET" and path == "/api/meta":
            ver = con.execute("SELECT * FROM dataset_version ORDER BY id DESC LIMIT 1").fetchone()
            st = get_user_state(con, uid)
            return self._send(200, {
                "bands": BANDS, "band": st["band"], "prefs": prefs_of(st),
                "dataset": {"imported_at": ver["imported_at"] if ver else None,
                            "words": ver["word_count"] if ver else 0}})
        if m == "GET" and path == "/api/user/state":
            st = get_user_state(con, uid)
            return self._send(200, {"band": st["band"], "prefs": prefs_of(st),
                                    "last_band_change": st["last_band_change"]})
        if m == "PUT" and path == "/api/user/state":
            body = self._json()
            if body is None:
                raise ValueError("bad json")
            st = get_user_state(con, uid)
            prefs = prefs_of(st)
            if "band" in body:
                if body["band"] not in BANDS:
                    raise ValueError("unknown band")
                con.execute("UPDATE user_state SET band=? WHERE user_id=?", (body["band"], uid))
            if "prefs" in body and isinstance(body["prefs"], dict):
                prefs.update(body["prefs"])
                con.execute("UPDATE user_state SET prefs_json=? WHERE user_id=?",
                            (json.dumps(prefs), uid))
            con.commit()
            st = get_user_state(con, uid)
            return self._send(200, {"band": st["band"], "prefs": prefs_of(st)})

        # ---- sessions
        if m == "POST" and path == "/api/sessions":
            body = self._json() or {}
            mode = body.get("mode", "mixed")
            if mode == "timed":
                tier = body.get("tier", "standard")
                if tier not in ("relaxed", "standard", "challenge"):
                    raise ValueError("unknown timed tier")
                mode = f"timed:{tier}"
            st = get_user_state(con, uid)
            size = int(body.get("size") or prefs_of(st).get("session_size") or 10)
            folder_id = body.get("folder_id")
            seed = body.get("seed")
            if seed is None:
                seed = random.randrange(10 ** 9)
            con.execute("UPDATE user_state SET session_count=session_count+1 WHERE user_id=?",
                        (uid,))
            con.commit()
            queue, band = build_queue(con, mode, size, folder_id, seed, uid)
            if not queue:
                return self._send(200, {"session_id": None, "size": 0,
                                        "message": "нет слов для тренировки"})
            cur = con.execute(
                """INSERT INTO sessions(user_id, started, size, mode, band_snapshot, queue_json, pos)
                   VALUES(?,?,?,?,?,?,0)""",
                (uid, now_iso(), len(queue), mode, band, json.dumps(queue)))
            con.commit()
            return self._send(200, {"session_id": cur.lastrowid, "size": len(queue), "band": band})
        sm = re.match(r"^/api/sessions/(\d+)(/next|/answer|/finish)?$", path)
        if sm:
            sid = int(sm.group(1))
            action = sm.group(2) or ""
            sess = con.execute("SELECT * FROM sessions WHERE id=?", (sid,)).fetchone()
            if sess is None:
                return self._send(404, {"error": "session not found", "stale": True})
            queue = json.loads(sess["queue_json"] or "[]")
            pos = sess["pos"]
            st = get_user_state(con, uid)
            prefs = prefs_of(st)
            if action == "/next" and m == "GET":
                if pos >= len(queue):
                    return self._send(200, {"done": True, "pos": pos, "total": len(queue)})
                word = con.execute("SELECT * FROM words WHERE id=?", (queue[pos],)).fetchone()
                prompt = build_prompt(con, word, st["band"], pos, prefs)
                return self._send(200, dict(prompt, done=False, pos=pos, total=len(queue)))
            if action == "/answer" and m == "POST":
                body = self._json()
                if body is None:
                    raise ValueError("bad json")
                if pos >= len(queue):
                    return self._send(200, {"done": True})
                word = con.execute("SELECT * FROM words WHERE id=?", (queue[pos],)).fetchone()
                prompt = build_prompt(con, word, st["band"], pos, prefs)
                timed_out = bool(body.get("timed_out"))
                given = None if timed_out else norm_article(body.get("given"))
                correct = (not timed_out) and given == prompt["expected"]
                ms = int(body.get("ms") or 0)
                con.execute(
                    """INSERT INTO answers(user_id, word_id, given_article, correct, ms, ts, session_id, timed_out)
                       VALUES(?,?,?,?,?,?,?,?)""",
                    (uid, word["id"], given, 1 if correct else 0, ms, now_iso(), sid, 1 if timed_out else 0))
                touch_card(con, word["id"], correct, uid)
                fid = ensure_error_folder(con, uid)
                if not correct:  # wrong -> (re)enter redemption phase: stage 0, appears until right
                    con.execute("""INSERT OR IGNORE INTO folder_words(folder_id, word_id, added_at, note)
                                   VALUES(?,?,?,?)""", (fid, word["id"], now_iso(), "auto"))
                    con.execute("UPDATE folder_words SET stage=0, due_session=NULL"
                                " WHERE folder_id=? AND word_id=?", (fid, word["id"]))
                else:  # right -> advance the 2/4/8/16-session schedule, or graduate after stage 4
                    row = con.execute("SELECT stage FROM folder_words WHERE folder_id=? AND word_id=?",
                                      (fid, word["id"])).fetchone()
                    if row:
                        stage = row["stage"] or 0
                        count = st["session_count"] or 0
                        if stage >= 4:  # passed all four checks -> graduated
                            con.execute("DELETE FROM folder_words WHERE folder_id=? AND word_id=?",
                                        (fid, word["id"]))
                        else:
                            con.execute("""UPDATE folder_words SET stage=?, due_session=?
                                           WHERE folder_id=? AND word_id=?""",
                                        (stage + 1, count + INTERVALS[stage], fid, word["id"]))
                explanations = rule_explanation(con, word["id"], word["lemma_key"])
                pos += 1
                con.execute("UPDATE sessions SET pos=? WHERE id=?", (pos, sid))
                done = pos >= len(queue)
                if done:
                    con.execute("UPDATE sessions SET ended=? WHERE id=?", (now_iso(), sid))
                con.commit()
                feedback = {"correct": correct, "expected": prompt["expected"],
                            "lemma": word["lemma"],
                            "pos": pos, "total": len(queue), "done": done}
                if not correct and explanations:  # tip only on mistake AND only if a rule applies
                    feedback["explanation"] = explanations[0]
                if prompt["prompt_type"] == "sentence_cloze":
                    feedback["gloss_ru"] = prompt.get("gloss_ru")
                    feedback["full_sentence"] = prompt.get("full_sentence")
                return self._send(200, feedback)
            if action == "/finish" and m == "POST":
                if not sess["ended"]:
                    con.execute("UPDATE sessions SET ended=? WHERE id=?", (now_iso(), sid))
                row = con.execute("""SELECT COUNT(*) AS total, SUM(correct) AS right_n,
                                            SUM(timed_out) AS timeouts
                                     FROM answers WHERE session_id=?""", (sid,)).fetchone()
                total = row["total"] or 0
                right = row["right_n"] or 0
                band_change = update_band(con, uid)
                con.commit()
                return self._send(200, {"done": True, "band_change": band_change,
                                        "right": right, "total": total,
                                        "wrong": total - right, "timeouts": row["timeouts"] or 0})

        # ---- words
        if m == "GET" and path == "/api/words":
            q = (qs.get("q", [""])[0] or "").strip().lower()
            limit = min(int(qs.get("limit", ["50"])[0]), 200)
            folder_id = qs.get("folder_id", [None])[0]
            rows_sql = """SELECT w.* FROM words w"""
            where, params = [], []
            if not folder_id:
                # global search: hide only garbage (noise/names); keep real-but-excluded
                # words (plural_only, conflict, …) so they remain findable for folders
                where.append("(w.exclude_reason IS NULL OR w.exclude_reason NOT IN ('noise','name'))")
            if folder_id:
                rows_sql += """ JOIN folder_words fw ON fw.word_id=w.id AND fw.folder_id=?"""
                params.append(int(folder_id))
            if q:
                where.append("w.lemma_key LIKE ?")
                params.append(f"%{q}%")
            if where:
                rows_sql += " WHERE " + " AND ".join(where)
            rows_sql += " ORDER BY w.status='ok' DESC, w.freq_rank LIMIT ?"
            params.append(limit)
            rows = con.execute(rows_sql, params).fetchall()
            out = []
            for w in rows:
                n_rules = con.execute(
                    """SELECT COUNT(*) FROM word_rules WHERE word_id=? AND verified=1""",
                    (w["id"],)).fetchone()[0]
                out.append({"id": w["id"], "lemma": w["lemma"], "gender": w["gender"],
                            "status": w["status"], "conflict": w["conflict"],
                            "freq_rank": w["freq_rank"], "cefr": w["cefr"],
                            "plural": w["plural"], "rules": n_rules,
                            "amb": bool(w["senses_json"])})
            return self._send(200, out)

        # ---- folders
        if path == "/api/folders":
            if m == "GET":
                rows = con.execute(
                    """SELECT f.*, (SELECT COUNT(*) FROM folder_words fw WHERE fw.folder_id=f.id) AS n
                       FROM folders f WHERE f.user_id=? ORDER BY f.id""", (uid,)).fetchall()
                return self._send(200, [dict(r) for r in rows])
            if m == "POST":
                body = self._json() or {}
                name = (body.get("name") or "").strip()
                if not name:
                    raise ValueError("name required")
                cur = con.execute("INSERT INTO folders(user_id, name) VALUES(?,?)", (uid, name))
                con.commit()
                return self._send(200, {"id": cur.lastrowid, "name": name,
                                        "include_in_training": 1, "n": 0})
        fm = re.match(r"^/api/folders/(\d+)$", path)
        if fm and m == "DELETE":
            fid = int(fm.group(1))
            con.execute("DELETE FROM folder_words WHERE folder_id=?", (fid,))
            con.execute("DELETE FROM folders WHERE id=? AND user_id=?", (fid, uid))
            con.commit()
            return self._send(200, {"ok": True})
        fw = re.match(r"^/api/folders/(\d+)/words(?:/(\d+))?$", path)
        if fw:
            fid, word_id = int(fw.group(1)), fw.group(2)
            if m == "POST":
                body = self._json() or {}
                wid = int(body.get("word_id") or 0)
                note = body.get("note")
                con.execute("""INSERT OR IGNORE INTO folder_words(folder_id, word_id, added_at, note)
                               VALUES(?,?,?,?)""", (fid, wid, now_iso(), note))
                con.commit()
                return self._send(200, {"ok": True})
            if m == "DELETE" and word_id:
                con.execute("DELETE FROM folder_words WHERE folder_id=? AND word_id=?",
                            (fid, int(word_id)))
                con.commit()
                return self._send(200, {"ok": True})

        # ---- stats
        if m == "GET" and path == "/api/stats/summary":
            tot = con.execute("SELECT COUNT(*), SUM(correct) FROM answers WHERE user_id=?",
                              (uid,)).fetchone()
            last30 = con.execute("SELECT correct FROM answers WHERE user_id=? ORDER BY ts DESC, id DESC LIMIT 30",
                                 (uid,)).fetchall()
            per_gender = con.execute(
                """SELECT w.gender, COUNT(*) n, SUM(a.correct) ok FROM answers a
                   JOIN words w ON w.id=a.word_id WHERE a.user_id=? GROUP BY w.gender""",
                (uid,)).fetchall()
            learned = con.execute(
                """SELECT COUNT(*) FROM cards WHERE user_id=? AND reps>=3""", (uid,)).fetchone()[0]
            bank = con.execute("SELECT COUNT(*) FROM words WHERE status='ok'").fetchone()[0]
            st = get_user_state(con, uid)
            return self._send(200, {
                "total": tot[0] or 0, "correct": tot[1] or 0,
                "accuracy": round((tot[1] or 0) / tot[0], 3) if tot[0] else None,
                "accuracy_last30": round(sum(r["correct"] for r in last30) / len(last30), 3) if last30 else None,
                "per_gender": {r["gender"]: {"n": r["n"], "ok": r["ok"]} for r in per_gender},
                "learned_cards": learned, "bank_size": bank, "band": st["band"]})
        if m == "GET" and path == "/api/stats/confusion":
            rows = con.execute(
                """SELECT w.gender expected, a.given_article given, COUNT(*) n
                   FROM answers a JOIN words w ON w.id=a.word_id
                   WHERE a.user_id=? AND w.gender!='amb' GROUP BY 1,2""", (uid,)).fetchall()
            return self._send(200, [{"expected": ART3.get(r["expected"], r["expected"]),
                                     "given": r["given"], "n": r["n"]} for r in rows])
        if m == "GET" and path == "/api/stats/rules":
            rows = con.execute(
                """SELECT r.id, r.explanation, COUNT(DISTINCT wr.word_id) total,
                          COUNT(a.id) answers, SUM(a.correct) ok
                   FROM rules r JOIN word_rules wr ON wr.rule_id=r.id AND wr.verified=1
                   LEFT JOIN answers a ON a.word_id=wr.word_id AND a.user_id=?
                   GROUP BY r.id ORDER BY total DESC""", (uid,)).fetchall()
            return self._send(200, [dict(r) for r in rows])

        raise FileNotFoundError

    # -- HTTP verbs
    def do_GET(self):
        self._handle_or_static("GET")

    def do_POST(self):
        self._route("POST")

    def do_PUT(self):
        self._route("PUT")

    def do_DELETE(self):
        self._route("DELETE")

    def _handle_or_static(self, method):
        if self.path.startswith("/api/"):
            return self._route(method)
        # static files
        rel = unquote(self.path)
        if rel == "/":
            rel = "/index.html"
        fpath = os.path.normpath(os.path.join(WEB_DIR, rel.lstrip("/")))
        if not fpath.startswith(WEB_DIR) or not os.path.isfile(fpath):
            return self._send(404, {"error": "not found"})
        ext = os.path.splitext(fpath)[1]
        with open(fpath, "rb") as f:
            self._send(200, f.read(), CONTENT_TYPES.get(ext, "application/octet-stream"))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--host", default="127.0.0.1")
    args = ap.parse_args()
    srv = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"artikel-trainer on http://{args.host}:{args.port}")
    srv.serve_forever()


if __name__ == "__main__":
    main()