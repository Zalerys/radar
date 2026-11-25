"""Recherche de commune via geo.api.gouv.fr (gratuit, sans clé)."""
import requests


def chercher_communes(nom: str, session=None, limite=4) -> list:
    s = session or requests
    r = s.get("https://geo.api.gouv.fr/communes",
              params={"nom": nom, "fields": "code,nom,codesPostaux,codeDepartement,population",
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
