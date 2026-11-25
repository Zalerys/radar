"""Indeed : API GraphQL de l'appli mobile (clé publique de l'appli, sans compte).

Non officiel : la clé peut changer un jour (config indeed.cle). Une requête par intitulé,
offres avec description complète, donc pas de fiche à lire ensuite.
"""
import math
import time

import requests

from ..journal import log
from ..texte import cle_offre, detecter_contrat

URL = "https://apis.indeed.com/graphql"
REQUETE = """query { jobSearch(what: %s, location: {where: %s, radius: %d, radiusUnit: KILOMETERS},
 limit: %d, sort: DATE, filters: { date: { field: "dateOnIndeed", start: "%dd" } }) {
 results { job { key title datePublished employer { name } location { formatted { long } }
 description { text } attributes { label }
 compensation { baseSalary { unitOfWork range { ... on Range { min max } } } } } } } }"""
# libellés d'attributs Indeed -> nos codes de contrat
ATTRIBUTS = {"cdi": "CDI", "cdd": "CDD", "stage": "STAGE", "alternance": "ALT", "apprentissage": "ALT",
             "interim": "INTERIM", "intérim": "INTERIM", "freelance / indépendant": "FREELANCE",
             "indépendant": "FREELANCE", "freelance": "FREELANCE"}
UNITES = {"YEAR": "par an", "MONTH": "par mois", "HOUR": "de l'heure", "DAY": "par jour", "WEEK": "par semaine"}


def _chaine(s: str) -> str:
    """Chaîne GraphQL sûre (guillemets et barres échappés)."""
    return '"' + (s or "").replace("\\", " ").replace('"', " ").replace("\n", " ")[:80] + '"'


def _salaire(c):
    base = (c or {}).get("baseSalary") or {}
    r = base.get("range") or {}
    mini, maxi = r.get("min"), r.get("max")
    if not (mini or maxi):
        return None
    unite = UNITES.get(base.get("unitOfWork") or "", "")
    if mini and maxi and mini != maxi:
        return f"{int(mini)} - {int(maxi)} € {unite}".strip()
    return f"{int(maxi or mini)} € {unite}".strip()


def convertir(job: dict) -> dict:
    titre = job.get("title") or ""
    ent = (job.get("employer") or {}).get("name") or ""
    lieu = ((job.get("location") or {}).get("formatted") or {}).get("long") or ""
    code = None
    for a in job.get("attributes") or []:
        code = ATTRIBUTS.get((a.get("label") or "").strip().lower())
        if code:
            break
    pub = job.get("datePublished")
    return {
        "source": "indeed",
        "source_id": job["key"],
        "key": cle_offre(ent, titre, lieu),
        "title": titre,
        "company": ent or "Entreprise non précisée",
        "location": lieu,
        "contract": detecter_contrat(titre) or code,
        "salary": _salaire(job.get("compensation")),
        "url": f"https://fr.indeed.com/viewjob?jk={job['key']}",
        "description": ((job.get("description") or {}).get("text") or "")[:8000],
        "published": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(pub / 1000)) if pub else None,
    }


class Indeed:
    nom = "Indeed"

    def __init__(self, cfg: dict, session=None):
        self.cfg = cfg
        self.s = session or requests.Session()
        self.coupe = False

    def chercher(self, profil: dict, fenetre_s: int) -> list:
        if self.coupe:
            return []
        jours = max(1, min(14, math.ceil(fenetre_s / 86400)))
        q = REQUETE % (_chaine(profil["metier"]), _chaine(profil["ville"]["nom"]),
                       int(profil.get("rayon") or 20), self.cfg.get("max_resultats", 50), jours)
        try:
            r = self.s.post(URL, json={"query": q}, timeout=30, headers={
                "indeed-api-key": self.cfg["cle"], "indeed-co": "FR", "indeed-locale": "fr-FR",
                "Content-Type": "application/json",
                "User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 16_6_1 like Mac OS X) AppleWebKit/605.1.15 "
                              "(KHTML, like Gecko) Mobile/15E148 Indeed App 193.1"})
        except requests.RequestException as e:
            log("Indeed :", type(e).__name__)
            return []
        if r.status_code != 200:
            log(f"Indeed : HTTP {r.status_code} {r.text[:150]}")
            if r.status_code in (401, 403):
                self.coupe = True  # clé refusée : inutile d'insister cette nuit
            return []
        d = r.json()
        if d.get("errors"):
            log("Indeed :", str(d["errors"])[:200])
        res = ((d.get("data") or {}).get("jobSearch") or {}).get("results") or []
        return [convertir(x["job"]) for x in res if x.get("job", {}).get("key")]
