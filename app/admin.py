"""Petite API locale pour le dashboard de Gustave : liste des abonnés et bouton Stop.

Publiée seulement sur le Mac (127.0.0.1 dans compose.yaml). Aucune donnée de profil n'en sort :
prénom, rythme d'envoi, état, dates. Les écritures exigent l'en-tête X-R2D2: 1 (comme le dashboard).
"""
import json
import re
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .journal import log
from .texte import FREQUENCES, frequence

MSG_STOP = ("Gustave a mis en pause tes offres du matin. "
            "Tu peux les relancer quand tu veux avec /reprendre.")


def _date(ts):
    return datetime.fromtimestamp(float(ts)).strftime("%Y-%m-%d") if ts else None


def abonnes(db) -> list:
    out = []
    for r in db.q("SELECT chat_id FROM users WHERE invited=1 ORDER BY created_at"):
        u = db.user(r["chat_id"])
        p = u["profile"]
        complet = bool(p.get("metier") and p.get("ville"))
        n = frequence(p)
        if not complet:
            etat = "inscription"
        elif u["active"]:
            etat = "actif"
        else:
            etat = "arrete" if db.get(f"stop_admin:{u['chat_id']}") else "pause"
        out.append({
            "id": u["chat_id"],
            "prenom": u["first_name"] or "Sans prénom",
            "parSemaine": n,
            "jours": FREQUENCES[n][1],
            "etat": etat,  # actif | pause (par l'ami) | arrete (par Gustave) | inscription (profil pas fini)
            "inscritLe": _date(u["created_at"]),
            "dernierEnvoi": db.get(f"premier:{u['chat_id']}"),
            "offresRecues": db.q("SELECT COUNT(*) AS n FROM sent WHERE chat_id=?", (u["chat_id"],))[0]["n"],
        })
    return out


def arreter(db, tg, chat_id) -> bool:
    u = db.user(chat_id)
    if not u or not u["invited"]:
        return False
    deja = not u["active"]
    db.maj_user(chat_id, active=0)
    db.set(f"stop_admin:{chat_id}", "1")
    log(f"Service arrêté par Gustave pour {chat_id}")
    if not deja and tg:
        try:
            tg.envoyer(chat_id, MSG_STOP)
        except Exception as e:
            log("Prévenir l'ami de l'arrêt :", type(e).__name__)
    return True


def _handler(db, tg):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _json(self, code, corps):
            data = json.dumps(corps, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path.rstrip("/") == "/abonnes":
                liste = abonnes(db)
                return self._json(200, {"abonnes": liste,
                                        "actifs": sum(a["etat"] == "actif" for a in liste)})
            if self.path == "/sante":
                return self._json(200, {"ok": True})
            self._json(404, {"erreur": "introuvable"})

        def do_POST(self):
            if self.headers.get("X-R2D2") != "1":
                return self._json(403, {"erreur": "en-tête X-R2D2 manquant"})
            m = re.fullmatch(r"/abonnes/(-?\d+)/stop", self.path)
            if not m:
                return self._json(404, {"erreur": "introuvable"})
            if not arreter(db, tg, int(m.group(1))):
                return self._json(404, {"erreur": "abonné inconnu"})
            self._json(200, {"ok": True})

    return H


def lancer(db, tg, hote="0.0.0.0", port=8080):
    srv = ThreadingHTTPServer((hote, port), _handler(db, tg))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    log(f"API abonnés sur le port {port}")
    return srv
