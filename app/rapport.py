"""Extrait de contrôle : ce que le bot a retenu et envoyé un jour donné (lecture seule).

Usage dans le conteneur : python -m app.rapport [AAAA-MM-JJ]   (par défaut : aujourd'hui)
Sert au rapport quotidien de R2-D2 (vérification de la pertinence des offres).
"""
import json
import os
import sqlite3
import sys
from datetime import date
from pathlib import Path

LONGUEUR_DESCRIPTION = 700


def extraire(chemin: str, jour: str) -> dict:
    cx = sqlite3.connect(f"file:{chemin}?mode=ro", uri=True)
    cx.row_factory = sqlite3.Row
    amis = []
    for u in cx.execute("SELECT * FROM users WHERE invited = 1 ORDER BY created_at"):
        picks = cx.execute(
            "SELECT p.score, p.why, o.* FROM picks p LEFT JOIN offers o ON o.key = p.key"
            " WHERE p.chat_id = ? AND p.day = ? ORDER BY p.score DESC", (u["chat_id"], jour)).fetchall()
        envoyees = {r["key"] for r in cx.execute(
            "SELECT key FROM sent WHERE chat_id = ? AND date(sent_at, 'unixepoch', 'localtime') = ?",
            (u["chat_id"], jour))}
        amis.append({
            "prenom": u["first_name"] or str(u["chat_id"]),
            "actif": bool(u["active"]),
            "profil": json.loads(u["profile"] or "{}"),
            "offres": [{
                "envoyee": p["key"] in envoyees,
                "note": p["score"], "pourquoi": p["why"],
                "source": p["source"], "titre": p["title"], "entreprise": p["company"],
                "lieu": p["location"], "contrat": p["contract"], "salaire": p["salary"],
                "publiee": p["published"], "lien": p["url"],
                "description": (p["description"] or "")[:LONGUEUR_DESCRIPTION],
            } for p in picks],
        })
    collectees = cx.execute(
        "SELECT source, COUNT(*) n FROM offers WHERE date(fetched_at, 'unixepoch', 'localtime') = ? GROUP BY source",
        (jour,)).fetchall()
    return {"jour": jour, "offres_collectees": {r["source"]: r["n"] for r in collectees}, "amis": amis}


if __name__ == "__main__":
    jour = sys.argv[1] if len(sys.argv) > 1 else date.today().isoformat()
    chemin = Path(os.environ.get("DATA_DIR", "data")) / "offres.sqlite"
    print(json.dumps(extraire(str(chemin), jour), ensure_ascii=False, indent=1))
