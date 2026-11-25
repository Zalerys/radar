"""Appel à l'IA qui note les offres : Mistral ou Claude (API Anthropic).

Ordre choisi par date (config ia.mistral_jusqu_au) : Mistral d'abord jusqu'à cette date, Claude ensuite.
Si le premier échoue (abonnement fini, quota, panne), on essaie l'autre ; sinon repli mots-clés.
"""
import json
import re
from datetime import date

import requests

MISTRAL_URL = "https://api.mistral.ai/v1/chat/completions"
CLAUDE_URL = "https://api.anthropic.com/v1/messages"
NOMS = {"mistral": "Mistral", "claude": "Claude"}


def ordre(secrets, cfg_ia: dict, jour: date = None) -> list:
    """Liste [(fournisseur, clé)] à essayer dans l'ordre, sans les clés absentes."""
    jour = jour or date.today()
    limite = cfg_ia.get("mistral_jusqu_au")
    mistral_dabord = not limite or jour <= date.fromisoformat(limite)
    noms = ["mistral", "claude"] if mistral_dabord else ["claude", "mistral"]
    cles = {"mistral": secrets.mistral, "claude": secrets.anthropic}
    return [(n, cles[n]) for n in noms if cles[n]]


def _json(texte: str) -> dict:
    texte = texte.strip()
    m = re.search(r"\{.*\}", texte, re.S)
    return json.loads(m.group(0) if m else texte)


def demander(fournisseur: str, cle: str, consigne: str, contenu: str, cfg_ia: dict, session=None) -> dict:
    """Envoie la demande et renvoie le JSON de la réponse ; lève une exception en cas d'échec."""
    s = session or requests
    if fournisseur == "mistral":
        r = s.post(MISTRAL_URL, timeout=90, headers={"Authorization": f"Bearer {cle}"}, json={
            "model": cfg_ia["mistral"]["modele"],
            "temperature": 0.2,
            "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": consigne}, {"role": "user", "content": contenu}],
        })
        if r.status_code != 200:
            raise RuntimeError(f"Mistral HTTP {r.status_code}")
        return _json(r.json()["choices"][0]["message"]["content"])
    if fournisseur == "claude":
        r = s.post(CLAUDE_URL, timeout=90,
                   headers={"x-api-key": cle, "anthropic-version": "2023-06-01", "content-type": "application/json"},
                   json={
                       "model": cfg_ia["claude"]["modele"],
                       "max_tokens": 2500,
                       "temperature": 0.2,
                       "system": consigne,
                       "messages": [{"role": "user", "content": contenu}],
                   })
        if r.status_code != 200:
            raise RuntimeError(f"Claude HTTP {r.status_code}")
        texte = "".join(b.get("text", "") for b in r.json().get("content", []) if b.get("type") == "text")
        return _json(texte)
    raise ValueError(fournisseur)
