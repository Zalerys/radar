"""Emploi Culture Grand Est : offres de la culture en région Grand Est (site WordPress, sans compte).

Flux RSS public de la recherche (`?feed=job_feed&search_keywords=…`) : titre, structure, lieu,
contrat, date et description complète d'un coup, donc pas de fiche à lire. Le site ne couvre que le
Grand Est : on ne l'interroge que pour une ville de cette région.
"""
import re
import time
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime

import requests

from ..journal import log
from ..texte import cle_offre, detecter_contrat, html_vers_texte

FLUX = "https://emploiculturegrandest.fr/"
DEPS_GRAND_EST = {"08", "10", "51", "52", "54", "55", "57", "67", "68", "88"}
_NS = {"content": "http://purl.org/rss/1.0/modules/content/", "job_listing": "https://emploiculturegrandest.fr"}


def en_grand_est(ville: dict) -> bool:
    v = ville or {}
    return (v.get("dep") or (v.get("cp") or "")[:2]) in DEPS_GRAND_EST


def lieu_court(texte: str) -> str:
    """« 5, rue du Général de Gaulle 67205 Oberhausbergen » -> « 67205 Oberhausbergen »."""
    t = re.sub(r"\s+", " ", texte or "").strip()
    m = re.search(r"\b(\d{5})\s+([^\d,]+)$", t)
    return f"{m.group(1)} {m.group(2).strip()}" if m else t


def contrat(job_type: str):
    t = (job_type or "").lower()
    if "cddu" in t:
        return "CDD"
    return detecter_contrat(job_type) or None


def analyser_flux(xml: str, maintenant=None) -> list:
    try:
        racine = ET.fromstring((xml or "").strip())
    except ET.ParseError:
        return []
    offres = []
    for it in racine.iter("item"):
        titre = (it.findtext("title") or "").strip()
        lien = (it.findtext("link") or "").strip()
        m = re.search(r"[?&]p=(\d+)", it.findtext("guid") or "") or re.search(r"/poste/([^/]+)/?$", lien)
        if not (titre and lien and m):
            continue
        ent = (it.findtext("job_listing:company", namespaces=_NS) or "").strip()
        lieu = lieu_court(it.findtext("job_listing:location", namespaces=_NS) or "")
        desc = html_vers_texte(it.findtext("content:encoded", namespaces=_NS) or it.findtext("description") or "")
        try:
            pub = parsedate_to_datetime(it.findtext("pubDate") or "")
            age = max(0, int((maintenant or time.time()) - pub.timestamp()))
            published = pub.strftime("%Y-%m-%dT%H:%M:%SZ")
        except (TypeError, ValueError):
            age, published = None, None
        offres.append({
            "source": "emploiculture_ge",
            "source_id": m.group(1),
            "key": cle_offre(ent, titre, lieu),
            "title": titre,
            "company": ent or "Entreprise non précisée",
            "location": lieu,
            "contract": contrat(it.findtext("job_listing:job_type", namespaces=_NS) or ""),
            "salary": None,
            "url": lien,
            "description": desc.strip()[:8000] or None,
            "published": published,
            "_age": age,
        })
    return offres


class EmploiCultureGE:
    nom = "Emploi Culture Grand Est"
    code = "emploiculture_ge"
    culture = True  # interrogé seulement pour un profil de la culture (texte.profil_culture)

    def __init__(self, cfg: dict, session=None):
        self.cfg = cfg
        self.s = session or requests.Session()
        self.s.headers.update({"User-Agent": cfg["user_agent"], "Accept-Language": "fr-FR,fr;q=0.9"})
        self.coupe = False

    def chercher(self, profil: dict, fenetre_s: int) -> list:
        if self.coupe or not en_grand_est(profil.get("ville") or {}):
            return []
        params = {"feed": "job_feed", "search_keywords": profil["metier"][:80],
                  "posts_per_page": int(self.cfg.get("max_resultats", 50))}
        try:
            r = self.s.get(FLUX, params=params, timeout=20)
        except requests.RequestException as e:
            log("Emploi Culture Grand Est :", type(e).__name__)
            return []
        if r.status_code != 200:
            log(f"Emploi Culture Grand Est : HTTP {r.status_code}")
            if r.status_code in (403, 429):
                self.coupe = True
            return []
        out = []
        for o in analyser_flux(r.text):
            age = o.pop("_age")
            if age is None or age <= fenetre_s:
                out.append(o)
        return out
