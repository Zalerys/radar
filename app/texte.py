"""Outils de texte : normalisation, clé de dédoublonnage, contrat, salaire, HTML."""
import html
import re
import unicodedata

CONTRATS = {
    "CDI": "CDI",
    "CDD": "CDD",
    "ALT": "Alternance",
    "STAGE": "Stage",
    "FREELANCE": "Freelance",
    "INTERIM": "Intérim",
}

NIVEAUX = {
    "debutant": "Débutant (0-2 ans)",
    "confirme": "Confirmé (3-5 ans)",
    "senior": "Senior (6 ans et +)",
}
ANGLAIS = {
    "aucun": "Pas d'anglais",
    "scolaire": "Scolaire",
    "courant": "Courant",
    "bilingue": "Bilingue",
}
FREQUENCES = {  # envois par semaine -> jours (0 = lundi), texte
    5: ([0, 1, 2, 3, 4], "Tous les jours de semaine"),
    3: ([0, 2, 4], "Lundi, mercredi et vendredi"),
    2: ([0, 3], "Lundi et jeudi"),
    1: ([0], "Le lundi"),
}


def frequence(p: dict) -> int:
    f = p.get("frequence")
    return f if f in FREQUENCES else 5


def jours_ami(p: dict) -> list:
    return FREQUENCES[frequence(p)][0]


AUTRES_MAX = 2  # intitulés en plus du métier (chacun coûte une recherche France Travail)

MOTS_VIDES = {"de", "du", "des", "la", "le", "les", "et", "en", "a", "au", "aux", "un", "une", "pour", "d", "l",
              "h", "f", "hf", "fh", "x", "cdi", "cdd", "the", "and", "of"}


def sans_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s or "") if unicodedata.category(c) != "Mn")


def norm(s: str) -> str:
    s = sans_accents(s or "").lower()
    s = re.sub(r"\((?:h|f|x)\s*/\s*(?:h|f|x)(?:\s*/\s*(?:h|f|x))?\)", " ", s)
    s = re.sub(r"\b(?:h|f)\s*/\s*(?:h|f)\b", " ", s)
    s = re.sub(r"[^a-z0-9+#]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def mots(s: str) -> list:
    return [m for m in norm(s).split() if m not in MOTS_VIDES and len(m) > 1]


def ville_courte(lieu: str) -> str:
    """« 69 - Lyon 3e », « Lyon, Auvergne-Rhône-Alpes, France » -> « lyon »."""
    s = re.sub(r"^\s*\d{2,3}\s*-\s*", "", lieu or "")
    s = s.split(",")[0]
    s = norm(s)
    s = re.sub(r"\b\d+(?:er|e|eme)?\b", " ", s)
    s = re.sub(r"\barrondissement\b", " ", s)
    parts = s.split()
    return parts[0] if parts else ""


def cle_offre(entreprise: str, titre: str, lieu: str) -> str:
    ent = re.sub(r"\b(sas|sasu|sa|sarl|group|groupe|france)\b", " ", norm(entreprise))
    ent = re.sub(r"\s+", " ", ent).strip()
    return f"{ent}|{' '.join(mots(titre))}|{ville_courte(lieu)}"


_DETECT = [
    ("ALT", r"\b(alternance|alternant|alternante|apprenti|apprentie|apprentissage|contrat pro(?:fessionnalisation)?|work[- ]study)\b"),
    ("STAGE", r"\b(stage|stagiaire|internship|intern)\b"),
    ("FREELANCE", r"\b(freelance|free-lance|independant|portage salarial)\b"),
    ("INTERIM", r"\b(interim|interimaire)\b"),
    ("CDD", r"\bcdd\b"),
    ("CDI", r"\bcdi\b"),
]


def detecter_contrat(*textes) -> str:
    t = sans_accents(" ".join(x or "" for x in textes)).lower()
    for code, motif in _DETECT:
        if re.search(motif, t):
            return code
    return ""


def salaire_max_k(s: str):
    """Plus grand montant annuel en k€ trouvé dans un libellé de salaire, sinon None."""
    if not s:
        return None
    t = sans_accents(s).lower().replace("\u202f", " ").replace("\xa0", " ")
    mensuel = bool(re.search(r"mensuel|/\s*mois|par mois", t)) and "annuel" not in t
    horaire = bool(re.search(r"horaire|/\s*h\b|de l'heure", t))
    valeurs = []
    for m in re.finditer(r"(\d{1,3}(?:[ .]\d{3})+|\d+(?:[.,]\d+)?)\s*(k)?", t):
        brut = m.group(1).replace(" ", "")
        if re.fullmatch(r"\d{1,3}(?:\.\d{3})+", brut):
            brut = brut.replace(".", "")
        try:
            v = float(brut.replace(",", "."))
        except ValueError:
            continue
        if m.group(2):
            v *= 1000
        valeurs.append(v)
    if not valeurs:
        return None
    v = max(valeurs)
    if horaire and v < 500:
        v = v * 1607
    elif mensuel or v < 12000 and v > 900:
        v = v * 12
    if v < 5000:
        return None
    return round(v / 1000)


def echapper(s: str) -> str:
    return html.escape(s or "", quote=False)


def html_vers_texte(s: str) -> str:
    s = re.sub(r"(?i)<br\s*/?>|</p>|</li>|</div>|</h\d>", "\n", s or "")
    s = re.sub(r"(?i)<li[^>]*>", "• ", s)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s)
    s = re.sub(r"[ \t\r\f\v]+", " ", s)
    s = re.sub(r"\n\s*\n+", "\n", s)
    return s.strip()


def intitules(p: dict) -> list:
    """Métier + autres intitulés du profil, sans doublon, métier en premier."""
    out, vus = [], set()
    for t in [p.get("metier")] + list(p.get("autres") or [])[:AUTRES_MAX]:
        n = norm(t or "")
        if n and n not in vus:
            vus.add(n)
            out.append((t or "").strip())
    return out


def liste_mots(s: str) -> list:
    out = []
    for p in re.split(r"[,;\n]+", s or ""):
        p = p.strip()
        if p and p not in out:
            out.append(p[:40])
    return out[:15]
