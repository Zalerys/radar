"""Communes et distances via geo.api.gouv.fr (gratuit, sans clé).

Sert au questionnaire (choix de la ville) et au filtre de distance : le lieu d'une offre
(« 93000 Bobigny », « Paris 20e - 75 », « 92 - ISSY LES MOULINEAUX », « Montrouge (92) »…) est
converti en coordonnées, mises en cache dans la base pour ne demander chaque lieu qu'une fois.
Un nom porté par plusieurs communes (Saint-Denis, Saint-Ouen…) garde toutes ses communes et on prend
la plus proche de l'ami : les sites ont déjà cherché autour de sa ville.
"""
import math
import re

import requests

from .texte import norm

API = "https://geo.api.gouv.fr/communes"

# lieux trop vagues pour être placés : l'offre reste en lice
_VAGUES = {
    "", "france", "ile de france", "teletravail", "remote", "hybride", "full remote", "a distance",
    "auvergne rhone alpes", "bourgogne franche comte", "bretagne", "centre val de loire", "corse",
    "grand est", "hauts de france", "normandie", "nouvelle aquitaine", "occitanie", "pays de la loire",
    "provence alpes cote d azur", "guadeloupe", "martinique", "guyane", "la reunion", "mayotte",
}
# « Yvelines (78) » : un département seul (Choisir le service public) est vague, pas une commune
# (sinon la recherche par nom tomberait sur Saint-Léger-en-Yvelines). Vienne (38) reste une commune.
_NOMS_DEP = {
    "01": "ain", "02": "aisne", "03": "allier", "04": "alpes de haute provence|alpes hte provence", "05": "hautes alpes",
    "06": "alpes maritimes", "07": "ardeche", "08": "ardennes", "09": "ariege", "10": "aube", "11": "aude",
    "12": "aveyron", "13": "bouches du rhone", "14": "calvados", "15": "cantal", "16": "charente",
    "17": "charente maritime", "18": "cher", "19": "correze", "2A": "corse du sud", "2B": "haute corse",
    "21": "cote d or", "22": "cotes d armor", "23": "creuse", "24": "dordogne", "25": "doubs", "26": "drome",
    "27": "eure", "28": "eure et loir", "29": "finistere", "30": "gard", "31": "haute garonne", "32": "gers",
    "33": "gironde", "34": "herault", "35": "ille et vilaine", "36": "indre", "37": "indre et loire", "38": "isere",
    "39": "jura", "40": "landes", "41": "loir et cher", "42": "loire", "43": "haute loire", "44": "loire atlantique",
    "45": "loiret", "46": "lot", "47": "lot et garonne", "48": "lozere", "49": "maine et loire", "50": "manche",
    "51": "marne", "52": "haute marne", "53": "mayenne", "54": "meurthe et moselle", "55": "meuse", "56": "morbihan",
    "57": "moselle", "58": "nievre", "59": "nord", "60": "oise", "61": "orne", "62": "pas de calais",
    "63": "puy de dome", "64": "pyrenees atlantiques", "65": "hautes pyrenees", "66": "pyrenees orientales",
    "67": "bas rhin", "68": "haut rhin", "69": "rhone", "70": "haute saone", "71": "saone et loire", "72": "sarthe",
    "73": "savoie", "74": "haute savoie", "76": "seine maritime", "77": "seine et marne", "78": "yvelines",
    "79": "deux sevres", "80": "somme", "81": "tarn", "82": "tarn et garonne", "83": "var", "84": "vaucluse",
    "85": "vendee", "86": "vienne", "87": "haute vienne", "88": "vosges", "89": "yonne",
    "90": "territoire de belfort", "91": "essonne", "92": "hauts de seine", "93": "seine saint denis",
    "94": "val de marne", "95": "val d oise",
}


def nom_departement(nom: str, dep: str) -> bool:
    """« Bas Rhin » avec (67), « Alpes Hte Provence » avec (04)… (« Belfort (90) » reste la commune)."""
    return bool(nom) and norm(nom) in _NOMS_DEP.get(dep, "").split("|")


# lieux-dits courants qui ne sont pas des communes
_ALIAS = {"la defense": ("Puteaux", "92"), "ville de paris": ("Paris", "75")}
_DEP = r"(\d{2}|2A|2B|97\d)"


def chercher_communes(nom: str, session=None, limite=4) -> list:
    s = session or requests
    r = s.get(API, params={"nom": nom, "fields": "code,nom,codesPostaux,codeDepartement,population",
                           "boost": "population", "limit": limite}, timeout=10)
    r.raise_for_status()
    out = []
    for c in r.json():
        out.append({
            "nom": c["nom"],
            "insee": c["code"],
            "cp": (c.get("codesPostaux") or [""])[0],
            "dep": c.get("codeDepartement", ""),
        })
    return out


def analyser_lieu(texte: str):
    """(nom de commune, code postal, département) lus dans le lieu d'une offre, ou None si trop vague."""
    t = (texte or "").strip()
    cp = re.search(r"\b(\d{5})\b", t)
    dep = (re.search(rf"\({_DEP}\)", t) or re.search(rf"^{_DEP}\s*-\s", t) or re.search(rf"\s-\s*{_DEP}$", t))
    nom = re.sub(r"\b\d{5}\b", " ", t)
    nom = re.sub(rf"\({_DEP}\)|^{_DEP}\s*-\s|\s-\s*{_DEP}$", " ", nom)
    nom = re.sub(r",\s*(France|Île-de-France|Ile-de-France)\b.*$", "", nom, flags=re.I)
    nom = re.sub(r"\b\d{1,2}\s*(e|er|ème|eme)\b(\s+arrondissement)?", " ", nom, flags=re.I)
    nom = re.sub(r"\barrondissement\b|\bcedex\b.*$", " ", nom, flags=re.I)
    nom = re.sub(r"\s+", " ", nom).strip(" ,-")
    n = norm(nom)
    if n in _ALIAS:
        return _ALIAS[n][0], "", _ALIAS[n][1]
    if dep and nom_departement(nom, dep.group(1)):
        return None
    if n in _VAGUES or "region" in n or "peripherie" in n or "metropol" in n:
        return None
    return nom, cp.group(1) if cp else "", dep.group(1) if dep else ""


def distance_km(a, b) -> float:
    (la1, lo1), (la2, lo2) = a, b
    p1, p2 = math.radians(la1), math.radians(la2)
    dp, dl = p2 - p1, math.radians(lo2 - lo1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(h))


def _centre(c: dict):
    co = (c.get("centre") or {}).get("coordinates")
    return (co[1], co[0]) if co else None


class Lieux:
    """Coordonnées des communes, en cache dans la table kv (clé geo:…, valeur « lat,lon;lat,lon » ou vide)."""

    def __init__(self, db, session=None):
        self.db = db
        self.s = session or requests

    def _cache(self, cle, calcul) -> list:
        v = self.db.get(cle)
        if v is None:
            try:
                points = calcul()
            except (requests.RequestException, ValueError, KeyError):
                return []  # panne passagère : rien en cache, on réessaiera
            v = ";".join(f"{la:.5f},{lo:.5f}" for la, lo in points)
            self.db.set(cle, v)
        return [tuple(float(x) for x in p.split(",")) for p in v.split(";") if p]

    def _communes(self, params) -> list:
        r = self.s.get(API, params={"fields": "nom,centre", "boost": "population", "limit": 20, **params}, timeout=10)
        r.raise_for_status()
        return r.json()

    def commune(self, insee: str) -> list:
        def calcul():
            r = self.s.get(f"{API}/{insee}", params={"fields": "centre"}, timeout=10)
            c = _centre(r.json()) if r.status_code == 200 else None
            return [c] if c else []
        return self._cache(f"geo:insee:{insee}", calcul) if insee else []

    def lieu(self, texte: str) -> list:
        """Centres des communes qui peuvent correspondre au lieu (vide si inconnu ou trop vague)."""
        a = analyser_lieu(texte)
        if not a:
            return []
        nom, cp, dep = a

        def calcul():
            filtre = {"codeDepartement": dep} if dep else {}
            res = self._communes({"codePostal": cp, **filtre}) if cp else []
            if cp and nom:  # plusieurs communes pour un code postal : celles dont le nom colle
                res = [c for c in res if norm(c["nom"]) == norm(nom)] or res
            if not res and nom:  # pas de code postal, ou code CEDEX inconnu
                trouves = self._communes({"nom": nom, **filtre})
                # nom exact ou complété (Saint-Ouen -> Saint-Ouen-sur-Seine), toutes les homonymes ; à défaut, la plus peuplée du département donné
                res = [c for c in trouves if (norm(c["nom"]) + " ").startswith(norm(nom) + " ")] or (trouves[:1] if dep else [])
            return [p for p in map(_centre, res) if p]
        return self._cache(f"geo:lieu:{norm(texte)}", calcul)

    def distance(self, texte: str, insee: str):
        """Distance en km entre le lieu de l'offre et la commune de l'ami, None si inconnue."""
        points, ami = self.lieu(texte), self.commune(insee)
        if not (points and ami):
            return None
        return round(min(distance_km(p, ami[0]) for p in points))
