"""France Travail : site public candidat.francetravail.fr, sans compte ni identifiants.

Remplace l'API « Offres d'emploi v2 », retirée du catalogue francetravail.io en 2026.
Non officiel : lecture du HTML de la recherche (20 offres par page, les plus récentes d'abord,
offres France Travail + sites partenaires). La description complète vient de la petite API
du site (api-descriptifoffre), lue seulement pour les meilleures pistes, comme pour LinkedIn.
"""
import html
import re
import time

import requests

from ..journal import log
from ..texte import cle_offre, detecter_contrat

RECHERCHE = "https://candidat.francetravail.fr/offres/recherche"
DETAIL = "https://candidat.francetravail.fr/api-descriptifoffre/offre/{id}"
FICHE = "https://candidat.francetravail.fr/offres/recherche/detail/{id}"
EMISSIONS_J = (1, 3, 7, 14, 31)  # filtre « publiée depuis » du site, en jours


def _txt(s: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


def age_s(texte: str):
    """« Publié aujourd'hui / hier / il y a 4 jours » -> secondes ; None si illisible."""
    t = (texte or "").lower()
    if "aujourd" in t:
        return 0
    if "hier" in t:
        return 86400
    m = re.search(r"il y a (\d+) jours?", t)
    if m:
        return int(m.group(1)) * 86400
    m = re.search(r"plus de (\d+) jours", t)
    return int(m.group(1)) * 86400 if m else None


def _contrat(*textes) -> str | None:
    t = " ".join(x or "" for x in textes).lower()
    if "apprentissage" in t or "professionnalisation" in t:
        return "ALT"
    if "intérim" in t or "interim" in t or "travail temporaire" in t:
        return "INTERIM"
    return detecter_contrat(*textes) or None


def analyser_recherche(page: str) -> list:
    offres = []
    for carte in re.split(r'<li data-id-offre="', page or "")[1:]:
        oid = carte.split('"', 1)[0]
        titre = re.search(r'<span class="media-heading-title">(.*?)</span>', carte, re.S)
        sous = re.search(r'<p translate="no" class="subtext">(.*?)</p>', carte, re.S)
        if not (oid and titre and sous):
            continue
        titre = _txt(titre.group(1))
        lieu_m = re.search(r"<span>(.*?)</span>", sous.group(1), re.S)
        lieu = _txt(lieu_m.group(1)) if lieu_m else ""
        ent = _txt(re.sub(r"<span>.*?</span>", "", sous.group(1), flags=re.S)).strip(" -")
        contrat = re.search(r'<p class="contrat">([^<]*)', carte)
        date = re.search(r'<p class="date">(.*?)</p>', carte, re.S)
        resume = re.search(r'<p class="description">(.*?)</p>', carte, re.S)
        age = age_s(_txt(date.group(1))) if date else None
        offres.append({
            "source": "francetravail",
            "source_id": oid,
            "key": cle_offre(ent, titre, lieu),
            "title": titre,
            "company": ent or "Entreprise non précisée",
            "location": lieu,
            "contract": _contrat(titre, contrat.group(1) if contrat else ""),
            "salary": None,
            "url": FICHE.format(id=oid),
            "description": None,  # le résumé de la carte est trop court : la fiche est lue ensuite
            "published": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - age)) if age is not None else None,
            "_age": age,
            "_resume": _txt(resume.group(1)) if resume else "",
        })
    return offres


def analyser_detail(d: dict):
    """Réponse de api-descriptifoffre -> description, contrat, salaire."""
    if not isinstance(d, dict) or not d.get("descriptif"):
        return None
    morceaux = [d["descriptif"]]
    if d.get("descriptionEntreprise"):
        morceaux.append("L'entreprise : " + d["descriptionEntreprise"])
    exp = (d.get("experienceProfil") or {}).get("experience")
    if exp:
        morceaux.append("Expérience : " + exp)
    comp = [c.get("libelleCompetence") for c in (d.get("listeCompetence") or []) if c.get("libelleCompetence")]
    if comp:
        morceaux.append("Compétences : " + ", ".join(comp))
    lang = [x.get("libelleLangue") for x in (d.get("listeLangue") or []) if x.get("libelleLangue")]
    if lang:
        morceaux.append("Langues : " + ", ".join(lang))
    sal = d.get("salaire")
    if sal and not re.search(r"\d", sal):
        sal = None  # « selon profil », « selon convention » : pas un vrai salaire
    elif sal:
        # « Annuel de 42000.0 Euros à 50000.0 Euros » -> « Annuel de 42000 € à 50000 € »
        sal = re.sub(r"(\d+)\.0+\b", r"\1", sal).replace(" Euros", " €")
    return {"description": "\n\n".join(morceaux)[:8000],
            "contract": _contrat(d.get("intituleOffre"), d.get("syntheseContrat")),
            "salary": sal}


class FranceTravailSite:
    nom = "France Travail"
    code = "francetravail"

    def __init__(self, cfg: dict, session=None, dormir=time.sleep):
        self.cfg = cfg
        self.s = session or requests.Session()
        self.s.headers.update({"User-Agent": cfg["user_agent"], "Accept-Language": "fr-FR,fr;q=0.9"})
        self.dormir = dormir
        self._dernier = 0.0
        self.coupe = False

    def _get(self, url, params=None, json_attendu=False):
        if self.coupe:
            return None
        attente = self.cfg.get("delai_s", 3) - (time.time() - self._dernier)
        if attente > 0:
            self.dormir(attente)
        self._dernier = time.time()
        try:
            r = self.s.get(url, params=params, timeout=20,
                           headers={"Accept": "application/json"} if json_attendu else None)
        except requests.RequestException as e:
            log("France Travail :", type(e).__name__)
            return None
        if r.status_code != 200:
            log(f"France Travail : HTTP {r.status_code}")
            if r.status_code in (403, 429):
                self.coupe = True  # le site nous refuse : on arrête pour la nuit
            return None
        try:
            return r.json() if json_attendu else r.text
        except ValueError:
            return None

    def chercher(self, profil: dict, fenetre_s: int) -> list:
        jours = next((j for j in EMISSIONS_J if j * 86400 >= fenetre_s), EMISSIONS_J[-1])
        params = {"motsCles": profil["metier"][:60], "tri": 1, "emission": jours, "offresPartenaires": "true"}
        ville = profil.get("ville") or {}
        if ville.get("insee"):
            params["lieux"] = ville["insee"]
            params["rayon"] = int(profil.get("rayon") or 20)
        elif ville.get("dep"):
            params["lieux"] = ville["dep"] + "D"
        out, vus = [], set()
        for page in range(int(self.cfg.get("pages", 2))):
            params["range"] = f"{page * 20}-{page * 20 + 19}"
            lot = analyser_recherche(self._get(RECHERCHE, dict(params)))
            for o in lot:
                age = o.pop("_age")
                o.pop("_resume")
                if o["source_id"] not in vus and (age is None or age <= fenetre_s):
                    vus.add(o["source_id"])
                    out.append(o)
            if len(lot) < 20:
                break
        return out

    def fiche(self, oid: str):
        return analyser_detail(self._get(DETAIL.format(id=oid), json_attendu=True))
