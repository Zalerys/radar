"""Profilculture : offres des métiers de la culture et des médias, pages publiques, sans compte.

Non officiel : lecture du HTML de la liste (30 offres par page, les plus récentes d'abord), filtrée par
mots-clés et par la région de la ville de l'ami (le site ne cherche pas par rayon : le filtre de
distance de la tournée fait le reste). La fiche (description, rémunération) n'est lue que pour les
meilleures pistes, comme pour LinkedIn.
"""
import html
import re
import time
from datetime import datetime, timezone
from urllib.parse import quote

import requests

from ..journal import log
from ..texte import cle_offre, detecter_contrat, html_vers_texte

LISTE = "https://www.profilculture.com/annonce/index/liste/"
FICHE = "https://www.profilculture.com/annonce/{id}.html"

# régions du site (slug-numéro dans l'adresse) par département
_REGIONS = {
    "auvergne-rhone-alpes-1": "01 03 07 15 26 38 42 43 63 69 73 74",
    "bourgogne-franche-comte-2": "21 25 39 58 70 71 89 90",
    "bretagne-3": "22 29 35 56",
    "centre-val-loire-4": "18 28 36 37 41 45",
    "corse-5": "2A 2B 20",
    "grand-est-6": "08 10 51 52 54 55 57 67 68 88",
    "hauts-france-7": "02 59 60 62 80",
    "ile-france-8": "75 77 78 91 92 93 94 95",
    "normandie-9": "14 27 50 61 76",
    "nouvelle-aquitaine-10": "16 17 19 23 24 33 40 47 64 79 86 87",
    "occitanie-11": "09 11 12 30 31 32 34 46 48 65 66 81 82",
    "pays-loire-12": "44 49 53 72 85",
    "provence-alpes-cote-d-azur-13": "04 05 06 13 83 84",
    "drom-com-14": "971 972 973 974 976",
}
REGION_DEP = {d: r for r, deps in _REGIONS.items() for d in deps.split()}


def region(ville: dict):
    dep = (ville or {}).get("dep") or ((ville or {}).get("cp") or "")[:2]
    return REGION_DEP.get(dep)


def _txt(s: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


def age_s(texte: str, maintenant=None):
    """« 26/11/26 » -> secondes depuis ce jour-là (minuit) ; None si illisible."""
    m = re.fullmatch(r"(\d{2})/(\d{2})/(\d{2})", (texte or "").strip())
    if not m:
        return None
    j = datetime(2000 + int(m.group(3)), int(m.group(2)), int(m.group(1)), tzinfo=timezone.utc)
    return max(0, int((maintenant or time.time()) - j.timestamp()))


def contrat(*textes):
    t = " ".join(x or "" for x in textes).lower()
    if "intermittent" in t or "free-lance" in t or "indépendant" in t:
        return "FREELANCE"
    return detecter_contrat(*textes) or None


def analyser_liste(page: str, maintenant=None) -> list:
    offres = []
    for bloc in (page or "").split('class="link_offre"')[1:]:
        m = re.search(r'href="https://www\.profilculture\.com/annonce/([a-z0-9-]+-(\d+))\.html"', bloc)
        h6 = re.search(r"<h6>(.*?)</h6>", bloc, re.S)
        if not (m and h6):
            continue
        titre = _txt(h6.group(1))
        ent_lieu = re.search(r'class="entity">(.*?)</div>', bloc, re.S)
        smalls = [_txt(s) for s in re.findall(r"<small>(.*?)</small>", ent_lieu.group(1) if ent_lieu else "", re.S)]
        ent = smalls[0] if smalls else ""
        lieu = re.split(r"\s+[–-]\s+", smalls[1])[0] if len(smalls) > 1 else ""
        about = re.search(r'class="about">(.*?)</aside>', bloc, re.S)
        spans = [(cl, _txt(t)) for cl, t in re.findall(r"<span(?: class=\"([^\"]*)\")?>(.*?)</span>",
                                                      about.group(1) if about else "", re.S)]
        libres = [t for cl, t in spans if not cl]  # contrat, début, date de publication (sans classe)
        date = next((t for t in libres if re.fullmatch(r"\d{2}/\d{2}/\d{2}", t)), "")
        texte_contrat = libres[0] if libres and libres[0] != date else ""
        age = age_s(date, maintenant)
        offres.append({
            "source": "profilculture",
            "source_id": m.group(1),
            "key": cle_offre(ent, titre, lieu),
            "title": titre,
            "company": ent or "Entreprise non précisée",
            "location": lieu,
            "contract": contrat(titre, texte_contrat),
            "salary": None,
            "url": FICHE.format(id=m.group(1)),
            "description": None,
            "published": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime((maintenant or time.time()) - age))
            if age is not None else None,
            "_age": age,
        })
    return offres


def analyser_fiche(page: str):
    sections = re.findall(r'<h4 class="(desc_poste|desc_profil|desc_ets)">(.*?)</h4>(.*?)</section>', page or "", re.S)
    if not sections:
        return None
    ordre = {"desc_poste": 0, "desc_profil": 1, "desc_ets": 2}
    parties = [f"{_txt(t)}\n{html_vers_texte(corps).strip()}" for cl, t, corps in sorted(sections, key=lambda s: ordre[s[0]])]
    rem = re.search(r'<h4 class="renum">.*?</h4>(.*?)</section>', page, re.S)
    sal = _txt(rem.group(1)) if rem else None
    if sal and not re.search(r"\d", sal):
        sal = None
    ctr = re.search(r'<span class="contract">(.*?)</span>', page, re.S)
    return {"description": "\n\n".join(parties)[:8000], "contract": contrat(_txt(ctr.group(1)) if ctr else ""),
            "salary": sal[:120] if sal else None}


class Profilculture:
    nom = "Profilculture"
    code = "profilculture"
    culture = True  # interrogé seulement pour un profil de la culture (texte.profil_culture)

    def __init__(self, cfg: dict, session=None, dormir=time.sleep):
        self.cfg = cfg
        self.s = session or requests.Session()
        self.s.headers.update({"User-Agent": cfg["user_agent"], "Accept-Language": "fr-FR,fr;q=0.9"})
        self.dormir = dormir
        self._dernier = 0.0
        self.coupe = False

    def _get(self, url):
        if self.coupe:
            return None
        attente = self.cfg.get("delai_s", 3) - (time.time() - self._dernier)
        if attente > 0:
            self.dormir(attente)
        self._dernier = time.time()
        try:
            r = self.s.get(url, timeout=20)
        except requests.RequestException as e:
            log("Profilculture :", type(e).__name__)
            return None
        if r.status_code != 200:
            log(f"Profilculture : HTTP {r.status_code}")
            if r.status_code in (403, 429):
                self.coupe = True
            return None
        return r.text

    @staticmethod
    def adresse(profil: dict, page: int = 1) -> str:
        p = ["motcle/" + quote(re.sub(r"\s+", "-", profil["metier"].strip()[:60]))]
        reg = region(profil.get("ville") or {})
        if reg:
            p.append("region/" + reg)
        if page > 1:
            p.append(f"page/{page}")
        return LISTE + "/".join(p)

    def chercher(self, profil: dict, fenetre_s: int) -> list:
        out, vus = [], set()
        # la liste est datée au jour : marge d'un jour pour ne rien perdre (l'historique évite les doublons)
        limite = fenetre_s + 86400
        for page in range(1, int(self.cfg.get("pages", 2)) + 1):
            lot = analyser_liste(self._get(self.adresse(profil, page)) or "")
            trop_vieilles = 0
            for o in lot:
                age = o.pop("_age")
                if age is not None and age > limite:
                    trop_vieilles += 1
                    continue
                if o["source_id"] not in vus:
                    vus.add(o["source_id"])
                    out.append(o)
            if len(lot) < 30 or trop_vieilles:
                break
        return out

    def fiche(self, jid: str):
        page = self._get(FICHE.format(id=jid))
        return analyser_fiche(page) if page else None
