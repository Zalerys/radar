"""Capture une page de recherche et une fiche LinkedIn (2 requêtes espacées) pour les tests.

Usage : python outils/capturer_linkedin.py "développeur web" Lyon
"""
import sys
import time
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.config import charger_config  # noqa: E402
from app.sources.linkedin import FICHE, RECHERCHE, analyser_fiche, analyser_recherche  # noqa: E402

cfg = charger_config()["linkedin"]
s = requests.Session()
s.headers.update({"User-Agent": cfg["user_agent"], "Accept-Language": "fr-FR,fr;q=0.9"})
dossier = Path(__file__).resolve().parent.parent / "tests" / "fixtures"
dossier.mkdir(parents=True, exist_ok=True)

r = s.get(RECHERCHE, params={"keywords": sys.argv[1], "location": f"{sys.argv[2]}, France", "distance": 10,
                             "f_TPR": "r86400", "start": 0}, timeout=20)
print("recherche", r.status_code, len(r.text))
(dossier / "linkedin_recherche.html").write_text(r.text, encoding="utf-8")
offres = analyser_recherche(r.text)
for o in offres:
    print(" -", o["source_id"], "|", o["title"], "|", o["company"], "|", o["location"], "|", o["salary"], "|", o["published"])
if offres:
    time.sleep(9)
    r = s.get(FICHE.format(id=offres[0]["source_id"]), timeout=20)
    print("fiche", r.status_code, len(r.text))
    (dossier / "linkedin_fiche.html").write_text(r.text, encoding="utf-8")
    f = analyser_fiche(r.text)
    print("type :", f["type_emploi"], "->", f["contract"])
    print(f["description"][:500])
