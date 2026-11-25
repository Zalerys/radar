"""HelloWork : page publique de recherche (24 offres, les plus récentes d'abord), sans compte.

Non officiel : lecture du HTML. La fiche (description complète, JSON-LD JobPosting) n'est lue
que pour les meilleures pistes, comme pour LinkedIn.
"""
import html
import json
import re
import time

import requests

from ..journal import log
from ..texte import cle_offre, detecter_contrat, html_vers_texte

RECHERCHE = "https://www.hellowork.com/fr-fr/emploi/recherche.html"
FICHE = "https://www.hellowork.com/fr-fr/emplois/{id}.html"
UNITES_S = {"minute": 60, "heure": 3600, "jour": 86400, "semaine": 7 * 86400, "mois": 30 * 86400}


def _txt(s: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


def _champ(carte: str, cy: str) -> str:
    m = re.search(r'data-cy="' + cy + r'"[^>]*>(.*?)</div>', carte, re.S)
    return _txt(m.group(1)) if m else ""


def age_s(texte: str):
    """« il y a 14 heures » -> secondes ; None si illisible."""
    t = (texte or "").lower()
    if "instant" in t or "aujourd" in t:
        return 0
    if "hier" in t:
        return 86400
    m = re.search(r"il y a (\d+) (minute|heure|jour|semaine|mois)", t)
    return int(m.group(1)) * UNITES_S[m.group(2)] if m else None


def analyser_recherche(page: str) -> list:
    offres = []
    for carte in (page or "").split('data-cy="serpCard"')[1:]:
        m = re.search(r'href="/fr-fr/emplois/(\d+)\.html"', carte)
        h3 = re.search(r"<h3[^>]*>(.*?)</h3>", carte, re.S)
        if not (m and h3):
            continue
        spans = [_txt(s) for s in re.findall(r"<span[^>]*>(.*?)</span>", h3.group(1), re.S)]
        titre = spans[0] if spans else _txt(h3.group(1))
        ent = spans[1] if len(spans) > 1 else ""
        if "anonyme" in ent.lower():
            ent = ""
        lieu = _champ(carte, "localisationCard")
        contrat = _champ(carte, "contractCard")
        age = age_s(_txt(carte))
        offres.append({
            "source": "hellowork",
            "source_id": m.group(1),
            "key": cle_offre(ent, titre, lieu),
            "title": titre,
            "company": ent or "Entreprise non précisée",
            "location": lieu,
            "contract": detecter_contrat(titre, contrat) or None,
            "salary": None,
            "url": FICHE.format(id=m.group(1)),
            "description": None,
            "published": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - age)) if age is not None else None,
            "_age": age,
        })
    return offres


def analyser_fiche(page: str):
    for bloc in re.findall(r"<script[^>]*>(.*?)</script>", page or "", re.S):
        if '"JobPosting"' not in bloc:
            continue
        try:
            d = json.loads(bloc.strip(), strict=False)
        except ValueError:
            continue
        if isinstance(d, dict) and d.get("@type") == "JobPosting":
            sal = None
            v = ((d.get("baseSalary") or {}).get("value") or {})
            if v.get("minValue") or v.get("maxValue"):
                sal = f"{v.get('minValue') or ''} - {v.get('maxValue') or ''} € {v.get('unitText') or ''}".strip(" -")
            return {"description": html_vers_texte(d.get("description") or "")[:8000],
                    "contract": detecter_contrat(str(d.get("employmentType") or "")) or None, "salary": sal}
    return None


class HelloWork:
    nom = "HelloWork"

    def __init__(self, cfg: dict, session=None, dormir=time.sleep):
        self.cfg = cfg
        self.s = session or requests.Session()
        self.s.headers.update({"User-Agent": cfg["user_agent"], "Accept-Language": "fr-FR,fr;q=0.9"})
        self.dormir = dormir
        self._dernier = 0.0
        self.coupe = False

    def _get(self, url, params=None):
        if self.coupe:
            return None
        attente = self.cfg.get("delai_s", 4) - (time.time() - self._dernier)
        if attente > 0:
            self.dormir(attente)
        self._dernier = time.time()
        try:
            r = self.s.get(url, params=params, timeout=20)
        except requests.RequestException as e:
            log("HelloWork :", type(e).__name__)
            return None
        if r.status_code != 200:
            log(f"HelloWork : HTTP {r.status_code}")
            if r.status_code in (403, 429):
                self.coupe = True
            return None
        return r.text

    def chercher(self, profil: dict, fenetre_s: int) -> list:
        page = self._get(RECHERCHE, {"k": profil["metier"][:80], "l": profil["ville"]["nom"],
                                     "ray": int(profil.get("rayon") or 20), "st": "date"})
        out = []
        for o in analyser_recherche(page):
            age = o.pop("_age")
            if age is None or age <= fenetre_s:
                out.append(o)
        return out

    def fiche(self, jid: str):
        page = self._get(FICHE.format(id=jid))
        return analyser_fiche(page) if page else None
