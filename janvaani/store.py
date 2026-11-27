"""SQLite storage for registered complaints."""
import json
import random
import sqlite3
import string
import time
from contextlib import contextmanager

SCHEMA = """CREATE TABLE IF NOT EXISTS complaints(
  id INTEGER PRIMARY KEY AUTOINCREMENT, ref TEXT UNIQUE, created REAL, source TEXT, language TEXT,
  transcript TEXT, english_text TEXT, category TEXT, confidence REAL, scores TEXT, department TEXT,
  priority TEXT, summary TEXT, location TEXT, letter TEXT, enrich_source TEXT, engine TEXT, status TEXT)"""


class Store:
    def __init__(self, path):
        self.path = str(path)
        with self._c() as c:
            c.execute(SCHEMA)

    @contextmanager
    def _c(self):
        c = sqlite3.connect(self.path, timeout=30)
        c.row_factory = sqlite3.Row
        try:
            yield c
            c.commit()
        finally:
            c.close()

    @staticmethod
    def _row(r):
        d = dict(r)
        d["scores"] = json.loads(d["scores"] or "[]")
        return d

    def add(self, rec):
        ref = "JV-" + time.strftime("%y%m%d") + "-" + "".join(random.choices(string.digits, k=4))
        rec = dict(rec, ref=ref, created=time.time(), status="Registered", scores=json.dumps(rec["scores"]))
        cols = ",".join(rec)
        with self._c() as c:
            cur = c.execute(f"INSERT INTO complaints({cols}) VALUES({','.join('?' * len(rec))})", list(rec.values()))
            return self.get(cur.lastrowid, c)

    def get(self, cid, conn=None):
        if conn is None:
            with self._c() as c:
                return self.get(cid, c)
        r = conn.execute("SELECT * FROM complaints WHERE id=?", (cid,)).fetchone()
        return self._row(r) if r else None

    def list(self, status=None, category=None, limit=200):
        q, args = "SELECT * FROM complaints WHERE 1=1", []
        if status:
            q += " AND status=?"; args.append(status)
        if category:
            q += " AND category=?"; args.append(category)
        q += " ORDER BY id DESC LIMIT ?"; args.append(limit)
        with self._c() as c:
            return [self._row(r) for r in c.execute(q, args).fetchall()]

    def set_status(self, cid, status):
        with self._c() as c:
            c.execute("UPDATE complaints SET status=? WHERE id=?", (status, cid))
            return self.get(cid, c)

    def stats(self):
        with self._c() as c:
            def grp(col):
                return {r[0] or "unknown": r[1] for r in c.execute(f"SELECT {col}, COUNT(*) FROM complaints GROUP BY {col}")}
            total = c.execute("SELECT COUNT(*) FROM complaints").fetchone()[0]
            return {"total": total, "by_category": grp("category"), "by_priority": grp("priority"),
                    "by_status": grp("status"), "by_language": grp("language")}
