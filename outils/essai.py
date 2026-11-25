"""Essai à blanc d'une tournée pour un profil, sans Telegram (base jetable).

Usage : python outils/essai.py "développeur web" Lyon [mots,clés]
Utilise France Travail et Mistral si leurs variables d'environnement sont présentes.
"""
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.config import Secrets, charger_config  # noqa: E402
from app.db import DB  # noqa: E402
from app.geo import chercher_communes  # noqa: E402
from app.sources.francetravail import FranceTravail  # noqa: E402
from app.sources.linkedin import LinkedIn  # noqa: E402
from app.tournee import Tournee, message  # noqa: E402

cfg = charger_config()
cfg["linkedin"]["pages"] = 1
cfg["linkedin"]["fiches_max"] = 3
secrets = Secrets()
ville = chercher_communes(sys.argv[2])[0]
profil = {"metier": sys.argv[1], "ville": ville, "rayon": 20, "contrats": [],
          "salaire": None, "mots": (sys.argv[3].split(",") if len(sys.argv) > 3 else []), "exclus": []}
db = DB(Path(tempfile.mkdtemp()) / "essai.sqlite")
db.user_ou_nouveau(1, "Essai")
db.maj_user(1, invited=1, active=1, profile=profil)
ft = FranceTravail(secrets.ft_id, secrets.ft_secret, cfg["francetravail"]) if secrets.ft_id else None
t = Tournee(db, cfg, secrets, linkedin=LinkedIn(cfg["linkedin"]), francetravail=ft)
t.collecter("essai")
picks = db.picks(1, "essai")
from app.ia import ordre  # noqa: E402
from app.score import classer  # noqa: E402
offres = db.q("SELECT * FROM offers")
for x in classer(offres, profil, "", ordre(secrets, cfg["ia"]), cfg):
    o = db.offre(x["key"])
    print(x["score"], "IA" if x["ia"] else "mots", "|", o["title"], "|", o["company"], "|",
          o["contract"], "|", "desc" if o["description"] else "-", "|", x["why"])
if picks:
    print("\n--- message ---\n" + message({"first_name": "Essai"}, picks))
if os.environ.get("GARDER") is None:
    db._cx.close()
