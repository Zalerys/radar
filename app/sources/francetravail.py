"""France Travail : API « Offres d'emploi v2 » (francetravail.io), identifiants client OAuth2."""
import time
from datetime import datetime, timedelta, timezone

import requests

from ..journal import log
from ..texte import cle_offre, detecter_contrat

JETON = "https://entreprise.francetravail.fr/connexion/oauth2/access_token"
RECHERCHE = "https://api.francetravail.io/partenaire/offresdemploi/v2/offres/search"
SCOPE = "api_offresdemploiv2 o2dsoffre"
# nos codes -> typeContrat France Travail
TYPES = {"CDI": "CDI", "CDD": "CDD", "INTERIM": "MIS", "FREELANCE": "LIB"}
INVERSE = {"CDI": "CDI", "CDD": "CDD", "MIS": "INTERIM", "LIB": "FREELANCE", "SAI": "CDD"}


def convertir(r: dict) -> dict:
    ent = (r.get("entreprise") or {}).get("nom") or ""
    lieu = (r.get("lieuTravail") or {}).get("libelle") or ""
    titre = r.get("intitule") or ""
    nature = (r.get("natureContrat") or "").lower()
    code = None
    if r.get("alternance") or "apprentissage" in nature or "professionnalisation" in nature:
        code = "ALT"
    else:
        code = INVERSE.get(r.get("typeContrat") or "") or detecter_contrat(titre) or None
    sal = (r.get("salaire") or {}).get("libelle") or (r.get("salaire") or {}).get("commentaire")
    url = (r.get("origineOffre") or {}).get("urlOrigine") or \
        f"https://candidat.francetravail.fr/offres/recherche/detail/{r['id']}"
    return {
        "source": "francetravail",
        "source_id": str(r["id"]),
        "key": cle_offre(ent, titre, lieu),
        "title": titre,
        "company": ent or "Entreprise non précisée",
        "location": lieu,
        "contract": code,
        "salary": sal,
        "url": url,
        "description": (r.get("description") or "")[:8000],
        "published": r.get("dateCreation"),
    }


def _iso(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class FranceTravail:
    def __init__(self, client_id, secret, cfg, session=None):
        self.id = client_id
        self.secret = secret
        self.cfg = cfg
        self.s = session or requests.Session()
        self._jeton = None
        self._expire = 0

    def jeton(self):
        if self._jeton and time.time() < self._expire - 60:
            return self._jeton
        # espaces ou retours à la ligne collés avec les identifiants : retirés
        ident, secret = (self.id or "").strip(), (self.secret or "").strip()
        for scope in (SCOPE, "api_offresdemploiv2"):  # 2e essai sans o2dsoffre si ce scope est refusé
            r = self.s.post(JETON, params={"realm": "/partenaire"},
                            data={"grant_type": "client_credentials", "client_id": ident,
                                  "client_secret": secret, "scope": scope}, timeout=20)
            if r.status_code == 200 or "scope" not in r.text:
                break
        if r.status_code != 200:
            # la réponse ne contient jamais les identifiants, seulement le code d'erreur (invalid_client…)
            try:
                raison = r.json().get("error_description") or r.json().get("error") or ""
            except ValueError:
                raison = r.text[:120]
            raise RuntimeError(f"jeton refusé (HTTP {r.status_code}) {raison}".strip())
        d = r.json()
        self._jeton = d["access_token"]
        self._expire = time.time() + int(d.get("expires_in", 1400))
        return self._jeton

    def chercher(self, profil: dict, fenetre_s: int) -> list:
        fin = datetime.now(timezone.utc)
        debut = fin - timedelta(seconds=fenetre_s)
        params = {
            "motsCles": profil["metier"][:60],
            "minCreationDate": _iso(debut),
            "maxCreationDate": _iso(fin),
            "range": f"0-{min(self.cfg['max_resultats'], 150) - 1}",
            "sort": 1,
        }
        ville = profil["ville"]
        if ville.get("insee"):
            params["commune"] = ville["insee"]
            params["distance"] = profil.get("rayon") or 20
        contrats = profil.get("contrats") or []
        if contrats and "ALT" not in contrats and "STAGE" not in contrats:
            types = [TYPES[c] for c in contrats if c in TYPES]
            if types:
                params["typeContrat"] = ",".join(types)
        if contrats == ["ALT"]:
            params["natureContrat"] = "E2,FS"
        r = self._appel(params)
        if r is not None and r.status_code == 400 and "commune" in params:
            # certaines communes (arrondissements…) ne passent pas : repli sur le département
            log("France Travail : commune refusée, repli sur le département", ville.get("dep"))
            params.pop("commune")
            params.pop("distance")
            if ville.get("dep"):
                params["departement"] = ville["dep"]
            r = self._appel(params)
        if r is None or r.status_code == 204:
            return []
        if r.status_code not in (200, 206):
            log(f"France Travail : HTTP {r.status_code} {r.text[:200]}")
            return []
        return [convertir(x) for x in r.json().get("resultats", [])]

    def _appel(self, params):
        for essai in range(3):
            try:
                r = self.s.get(RECHERCHE, params=params, timeout=30,
                               headers={"Authorization": f"Bearer {self.jeton()}", "Accept": "application/json"})
            except requests.RequestException as e:
                log("France Travail :", type(e).__name__)
                return None
            if r.status_code == 429:
                time.sleep(2 + essai * 3)
                continue
            if r.status_code == 401:
                self._jeton = None
                continue
            return r
        return None
