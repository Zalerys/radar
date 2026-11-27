"""Choisir le service public (choisirleservicepublic.gouv.fr) : offres des trois fonctions publiques
(État, territoriale, hospitalière), site officiel, pages publiques, sans compte.

Liste HTML de la recherche par mots-clés, filtrée par département(s) et par date de publication
(48 h / 7 / 14 jours), 20 offres par page, triées par pertinence. La liste ne donne que le département :
le lieu affiché « Yvelines (78) » est jugé vague par le filtre de distance (l'offre reste), « Paris (75) »
est une commune. La fiche (JSON-LD JobPosting : description, employeur) n'est lue que pour les meilleures
pistes.
"""
import html
import json
import re
import time
import unicodedata
from datetime import datetime, timezone
from urllib.parse import quote

import requests

from ..journal import log
from ..texte import cle_offre, html_vers_texte, mots

BASE = "https://choisirleservicepublic.gouv.fr"
LISTE = BASE + "/nos-offres/filtres/mot-cles/{mc}/localisation/{loc}/date-de-publication/{periode}/"
PAR_PAGE = 20

# code département -> identifiant de localisation du site (lu dans le formulaire de recherche, 27/11/2026)
LOCALISATION = {
    "01": 330, "02": 317, "03": 243, "04": 324, "05": 327, "06": 325, "07": 331, "08": 264, "09": 302, "10": 265,
    "11": 290, "12": 303, "13": 326, "14": 247, "15": 244, "16": 320, "17": 321, "18": 258, "19": 295, "2A": 268,
    "2B": 269, "21": 250, "22": 254, "23": 296, "24": 238, "25": 277, "26": 332, "27": 280, "28": 259, "29": 255,
    "30": 291, "31": 305, "32": 304, "33": 239, "34": 292, "35": 256, "36": 260, "37": 261, "38": 334, "39": 279,
    "40": 240, "41": 262, "42": 335, "43": 245, "44": 312, "45": 263, "46": 307, "47": 241, "48": 293, "49": 313,
    "50": 248, "51": 267, "52": 266, "53": 314, "54": 298, "55": 299, "56": 257, "57": 300, "58": 251, "59": 310,
    "60": 318, "61": 249, "62": 311, "63": 246, "64": 242, "65": 306, "66": 294, "67": 236, "68": 237, "69": 336,
    "70": 278, "71": 252, "72": 315, "73": 337, "74": 333, "75": 284, "76": 281, "77": 285, "78": 289, "79": 322,
    "80": 319, "81": 308, "82": 309, "83": 328, "84": 329, "85": 316, "86": 323, "87": 297, "88": 301, "89": 253,
    "90": 276, "91": 282, "92": 283, "93": 286, "94": 287, "95": 288, "971": 270, "972": 272, "973": 271,
    "974": 274, "976": 273,
}
# Paris et la petite couronne : une ville de l'une cherche dans les quatre (le filtre de distance trie)
PETITE_COURONNE = ("75", "92", "93", "94")
MOIS = {m: i for i, m in enumerate(("janvier", "fevrier", "mars", "avril", "mai", "juin", "juillet", "aout",
                                    "septembre", "octobre", "novembre", "decembre"), 1)}
# « Employeur » parfois réduit à une catégorie : le vrai nom est alors à la fin du titre (« … - Mairie du Vésinet »)
_GENERIQUE = re.compile(r"^(communes|conseils?|intercommunal|etablissements?|centres? hospitaliers|syndicats?|"
                        r"autres|groupements?|offices?)\b", re.I)


def _txt(s: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


def _sans_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


# mots trop généraux pour dire qu'un titre parle du même métier
_GENERAUX = {"responsable", "chef", "cheffe", "charge", "chargee", "assistant", "assistante", "adjoint", "adjointe",
             "agent", "directeur", "directrice", "mission", "poste", "service"}


def racines(s: str) -> set:
    return {m[:6] for m in mots(s) if m not in _GENERAUX and len(m) > 2}


def proche(titre: str, metier: str) -> bool:
    """La recherche du site est très large (« visuel merchandising » remonte des infirmiers) : on garde les
    titres qui partagent au moins un mot utile avec l'intitulé (« culturel » / « culturelle »)."""
    r = racines(metier)
    return not r or bool(r & racines(titre))


def separer_employeur(titre: str, employeur: str):
    """« Agent d'accueil - Mairie de St Florentin » avec un employeur réduit à « Communes »."""
    if (not employeur or _GENERIQUE.match(_sans_accents(employeur))) and " - " in titre:
        debut, fin = titre.rsplit(" - ", 1)
        if not re.search(r"\b[hf]\s*/\s*[hf]\b|\(|\)", fin, re.I) and len(fin.split()) <= 7:
            return debut, fin
    return titre, employeur


def departements(ville: dict) -> list:
    v = ville or {}
    dep = v.get("dep") or (v.get("cp") or "")[:2]
    if dep in PETITE_COURONNE:
        return list(PETITE_COURONNE)
    return [dep] if dep in LOCALISATION else []


def periode(fenetre_s: int) -> str:
    if fenetre_s <= 48 * 3600:
        return "dernieres_48_heures"
    return "7_derniers_jours" if fenetre_s <= 7 * 86400 else "14_derniers_jours"


def date_en_ligne(texte: str):
    """« En ligne depuis le 23 novembre 2026 » -> horodatage (minuit UTC), None si illisible."""
    m = re.search(r"(\d{1,2})\s+([a-zéû]+)\s+(\d{4})", _sans_accents(texte or "").lower())
    if not (m and m.group(2) in MOIS):
        return None
    return datetime(int(m.group(3)), MOIS[m.group(2)], int(m.group(1)), tzinfo=timezone.utc).timestamp()


def analyser_liste(page: str, maintenant=None) -> list:
    offres = []
    for carte in (page or "").split('class="fr-card__title"')[1:]:
        m = re.search(r'href="https://choisirleservicepublic\.gouv\.fr/offre-emploi/([^"/]+)/"[^>]*>(.*?)</a>', carte, re.S)
        if not m:
            continue
        slug, titre = m.group(1), _txt(m.group(2))
        champ = {_txt(k).rstrip(" :"): _txt(v) for k, v in
                 re.findall(r'<span class="sr-only">([^<]*)</span>(.*?)</li>', carte, re.S)}
        titre, employeur = separer_employeur(titre, champ.get("Employeur", ""))
        lieu = champ.get("Localisation", "")
        if re.fullmatch(r"Paris \(75\)", lieu):
            lieu = "Paris"
        d = re.search(r"En ligne depuis le [^<]+", carte)
        t = date_en_ligne(d.group(0)) if d else None
        ref = re.search(r"reference-([A-Za-z0-9_-]+)$", slug)
        offres.append({
            "source": "servicepublic",
            "source_id": slug,
            "key": cle_offre(employeur, titre, lieu),
            "title": titre.strip(),
            "company": employeur.strip() or "Fonction publique",
            "location": lieu,
            "contract": None,  # titulaires et/ou contractuels : précisé dans la fiche
            "salary": None,
            "url": f"{BASE}/offre-emploi/{slug}/",
            "description": None,
            "published": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t)) if t else None,
            "_age": max(0, int((maintenant or time.time()) - t)) if t else None,
            "_ref": ref.group(1) if ref else slug,
        })
    return offres


def analyser_fiche(page: str):
    for bloc in re.findall(r'<script type="application/ld\+json"[^>]*>(.*?)</script>', page or "", re.S):
        if "JobPosting" not in bloc:
            continue
        try:
            d = json.loads(bloc)
        except ValueError:
            continue
        desc = html_vers_texte(html.unescape(d.get("Description") or d.get("description") or "")).strip()
        if not desc:
            return None
        texte = _txt(page)
        nature = re.search(r"Nature de l.emploi (.{0,80}?) Expérience", texte)
        rem = re.search(r"Rémunération (?:Fourchette indicative pour les contractuels )?(.{0,120}?) (?:Catégorie|Management)", texte)
        sal = rem.group(1).strip() if rem and re.search(r"\d", rem.group(1)) else None
        en_tete = f"{nature.group(1).strip()}\n\n" if nature else ""
        return {"description": (en_tete + desc)[:8000], "contract": None, "salary": sal}
    return None


class ServicePublic:
    nom = "Choisir le service public"
    code = "servicepublic"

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
        r = None
        for essai in range(2):  # le site est parfois lent : un second essai après un délai dépassé
            try:
                r = self.s.get(url, timeout=30)
                break
            except requests.Timeout:
                log("Choisir le service public : délai dépassé" + (", nouvel essai" if not essai else ""))
            except requests.RequestException as e:
                log("Choisir le service public :", type(e).__name__)
                return None
        if r is None:
            return None
        if r.status_code == 404:  # aucune offre pour ces filtres
            return ""
        if r.status_code != 200:
            log(f"Choisir le service public : HTTP {r.status_code}")
            if r.status_code in (403, 429):
                self.coupe = True
            return None
        return r.text

    @staticmethod
    def adresse(profil: dict, fenetre_s: int, page: int = 1):
        deps = departements(profil.get("ville") or {})
        if not deps:
            return None
        mc = quote(profil["metier"].strip()[:80])
        url = LISTE.format(mc=mc, loc="-".join(str(LOCALISATION[d]) for d in deps), periode=periode(fenetre_s))
        return url + (f"page/{page}/" if page > 1 else "")

    def chercher(self, profil: dict, fenetre_s: int) -> list:
        out, vus = [], set()
        limite = fenetre_s + 86400  # dates au jour près : un jour de marge (l'historique évite les doublons)
        for page in range(1, int(self.cfg.get("pages", 3)) + 1):
            url = self.adresse(profil, fenetre_s, page)
            if not url:
                return []
            lot = analyser_liste(self._get(url) or "")
            for o in lot:
                age = o.pop("_age")
                ref = o.pop("_ref")
                if (age is not None and age > limite) or ref in vus or not proche(o["title"], profil["metier"]):
                    continue
                vus.add(ref)
                out.append(o)
            if len(lot) < PAR_PAGE:
                break
        return out

    def fiche(self, slug: str):
        page = self._get(f"{BASE}/offre-emploi/{slug}/")
        return analyser_fiche(page) if page else None
