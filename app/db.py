"""Base SQLite : amis, offres, sélections du jour, offres déjà envoyées, marqueurs de tâches."""
import json
import os
import sqlite3
import threading
import time

from .texte import reponse_negative
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
  chat_id INTEGER PRIMARY KEY,
  first_name TEXT,
  username TEXT,
  invited INTEGER NOT NULL DEFAULT 0,
  tries INTEGER NOT NULL DEFAULT 0,
  step TEXT,
  profile TEXT NOT NULL DEFAULT '{}',
  active INTEGER NOT NULL DEFAULT 0,
  created_at REAL,
  updated_at REAL
);
CREATE TABLE IF NOT EXISTS offers (
  key TEXT PRIMARY KEY,
  source TEXT NOT NULL,
  source_id TEXT NOT NULL,
  title TEXT, company TEXT, location TEXT, contract TEXT, salary TEXT,
  url TEXT, description TEXT, published TEXT,
  fetched_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS offer_search (
  key TEXT NOT NULL, search_key TEXT NOT NULL, seen_at REAL NOT NULL,
  PRIMARY KEY (key, search_key)
);
CREATE TABLE IF NOT EXISTS picks (
  chat_id INTEGER NOT NULL, day TEXT NOT NULL, key TEXT NOT NULL,
  score INTEGER NOT NULL, why TEXT,
  PRIMARY KEY (chat_id, day, key)
);
CREATE TABLE IF NOT EXISTS sent (
  chat_id INTEGER NOT NULL, key TEXT NOT NULL, sent_at REAL NOT NULL,
  PRIMARY KEY (chat_id, key)
);
CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT);
"""


class DB:
    def __init__(self, chemin):
        self.chemin = str(chemin)
        if self.chemin != ":memory:":
            Path(self.chemin).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._cx = sqlite3.connect(self.chemin, check_same_thread=False)
        self._cx.row_factory = sqlite3.Row
        with self._lock:
            self._cx.execute("PRAGMA journal_mode=WAL")
            self._cx.executescript(SCHEMA)
            self._cx.commit()

    def q(self, sql, args=()):
        with self._lock:
            return [dict(r) for r in self._cx.execute(sql, args).fetchall()]

    def x(self, sql, args=()):
        with self._lock:
            cur = self._cx.execute(sql, args)
            self._cx.commit()
            return cur.rowcount

    # --- amis ---
    def user(self, chat_id):
        rows = self.q("SELECT * FROM users WHERE chat_id=?", (chat_id,))
        if not rows:
            return None
        u = rows[0]
        u["profile"] = json.loads(u["profile"] or "{}")
        # anciens profils : « Non » / « Normalement non » répondu à une liste = liste vide
        for champ in ("autres", "mots", "exclus"):
            liste = u["profile"].get(champ)
            if isinstance(liste, list):
                u["profile"][champ] = [x for x in liste if not reponse_negative(x)]
        return u

    def user_ou_nouveau(self, chat_id, first_name="", username=""):
        u = self.user(chat_id)
        if u:
            return u
        now = time.time()
        self.x("INSERT INTO users(chat_id, first_name, username, created_at, updated_at) VALUES (?,?,?,?,?)",
               (chat_id, first_name, username, now, now))
        return self.user(chat_id)

    def maj_user(self, chat_id, **champs):
        if "profile" in champs:
            champs["profile"] = json.dumps(champs["profile"], ensure_ascii=False)
        champs["updated_at"] = time.time()
        cols = ", ".join(f"{k}=?" for k in champs)
        self.x(f"UPDATE users SET {cols} WHERE chat_id=?", (*champs.values(), chat_id))

    def supprimer_user(self, chat_id):
        for t in ("users", "picks", "sent"):
            self.x(f"DELETE FROM {t} WHERE chat_id=?", (chat_id,))
        for k in ("premier", "tri:fin", "stop_admin"):
            self.x("DELETE FROM kv WHERE k=?", (f"{k}:{chat_id}",))

    def amis_actifs(self):
        out = []
        for u in self.q("SELECT chat_id FROM users WHERE active=1 AND invited=1"):
            out.append(self.user(u["chat_id"]))
        return out

    def nouveaux(self):
        """Amis au profil complet qui n'ont encore reçu aucun message du matin (servis dès le lendemain).
        Un ami à plusieurs villes n'en fait pas partie : même son premier message attend le jour d'une de ses villes."""
        from .texte import plusieurs_villes
        return [u for u in self.amis_actifs()
                if u["profile"].get("metier") and u["profile"].get("ville") and self.get(f"premier:{u['chat_id']}") is None
                and not plusieurs_villes(u["profile"])]

    # --- offres ---
    def enregistrer_offre(self, o: dict, search_key: str):
        now = time.time()
        with self._lock:
            ex = self._cx.execute("SELECT description FROM offers WHERE key=?", (o["key"],)).fetchone()
            if ex is None:
                self._cx.execute(
                    "INSERT INTO offers(key, source, source_id, title, company, location, contract, salary, url, description, published, fetched_at)"
                    " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    (o["key"], o["source"], o["source_id"], o.get("title"), o.get("company"), o.get("location"),
                     o.get("contract"), o.get("salary"), o.get("url"), o.get("description"), o.get("published"), now))
            elif o.get("description") and not ex["description"]:
                self._cx.execute("UPDATE offers SET description=?, contract=COALESCE(?, contract),"
                                 " salary=COALESCE(salary, ?) WHERE key=?",
                                 (o["description"], o.get("contract"), o.get("salary"), o["key"]))
            self._cx.execute("INSERT OR REPLACE INTO offer_search(key, search_key, seen_at) VALUES (?,?,?)",
                             (o["key"], search_key, now))
            self._cx.commit()

    def offre(self, key):
        r = self.q("SELECT * FROM offers WHERE key=?", (key,))
        return r[0] if r else None

    def existe_source(self, source, source_id):
        return bool(self.q("SELECT 1 FROM offers WHERE source=? AND source_id=? AND description IS NOT NULL AND description<>''",
                           (source, source_id)))

    def candidats(self, chat_id, search_key, depuis):
        """Offres vues par une recherche (ou une liste de recherches : une par ville de l'ami), sans doublon."""
        cles = [search_key] if isinstance(search_key, str) else list(search_key)
        marques = ",".join("?" * len(cles))
        return self.q(
            "SELECT DISTINCT o.* FROM offers o JOIN offer_search s ON s.key=o.key"
            f" WHERE s.search_key IN ({marques}) AND s.seen_at>=?"
            " AND o.key NOT IN (SELECT key FROM sent WHERE chat_id=?)",
            (*cles, depuis, chat_id))

    def cles_envoyees(self, chat_id) -> list:
        """Historique complet (jamais purgé) des annonces déjà envoyées à cet ami."""
        return [r["key"] for r in self.q("SELECT key FROM sent WHERE chat_id=?", (chat_id,))]

    def purger(self, avant):
        self.x("DELETE FROM offer_search WHERE seen_at<?", (avant,))
        self.x("DELETE FROM offers WHERE fetched_at<? AND key NOT IN (SELECT key FROM offer_search)", (avant,))

    # --- sélections et envois ---
    def poser_picks(self, chat_id, day, picks):
        self.x("DELETE FROM picks WHERE chat_id=? AND day=?", (chat_id, day))
        for p in picks:
            self.x("INSERT OR REPLACE INTO picks(chat_id, day, key, score, why) VALUES (?,?,?,?,?)",
                   (chat_id, day, p["key"], int(p["score"]), p.get("why", "")))

    def picks(self, chat_id, day):
        return self.q(
            "SELECT p.score, p.why, o.* FROM picks p JOIN offers o ON o.key=p.key"
            " WHERE p.chat_id=? AND p.day=? AND p.key NOT IN (SELECT key FROM sent WHERE chat_id=?)"
            " ORDER BY p.score DESC", (chat_id, day, chat_id))

    def marquer_envoyee(self, chat_id, key):
        self.x("INSERT OR IGNORE INTO sent(chat_id, key, sent_at) VALUES (?,?,?)", (chat_id, key, time.time()))

    def deja_envoyee(self, chat_id, key):
        return bool(self.q("SELECT 1 FROM sent WHERE chat_id=? AND key=?", (chat_id, key)))

    # --- marqueurs ---
    def get(self, k, defaut=None):
        r = self.q("SELECT v FROM kv WHERE k=?", (k,))
        return r[0]["v"] if r else defaut

    def set(self, k, v):
        self.x("INSERT OR REPLACE INTO kv(k, v) VALUES (?,?)", (k, str(v)))


def ouvrir():
    dossier = Path(os.environ.get("DATA_DIR", Path(__file__).resolve().parent.parent / "data"))
    return DB(dossier / "offres.sqlite")
