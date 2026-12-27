"""Appel à l'IA qui note les offres : modèle local sur la tour (Ollama), Mistral ou Claude (API Anthropic).

Ordre : la tour d'abord (gratuit, rien ne sort de la maison) si elle répond ; puis, selon la date
(config ia.mistral_jusqu_au), Mistral avant Claude jusqu'à cette date, Claude avant Mistral ensuite.
Si l'un échoue, on essaie le suivant ; sinon repli mots-clés.
"""
import json
import re
import time
from datetime import date
from typing import Optional

import requests

MISTRAL_URL = "https://api.mistral.ai/v1/chat/completions"
CLAUDE_URL = "https://api.anthropic.com/v1/messages"
NOMS = {"local": "la tour (Ollama)", "mistral": "Mistral", "claude": "Claude"}


def ordre(secrets, cfg_ia: dict, jour: Optional[date] = None) -> list:
    """Liste [(fournisseur, clé ou adresse)] à essayer dans l'ordre, sans ceux qui manquent."""
    jour = jour or date.today()
    limite = cfg_ia.get("mistral_jusqu_au")
    mistral_dabord = not limite or jour <= date.fromisoformat(limite)
    distants = ["mistral", "claude"] if mistral_dabord else ["claude", "mistral"]
    cles = {"local": (cfg_ia.get("local") or {}).get("url", ""), "mistral": secrets.mistral,
            "claude": secrets.anthropic}
    return [(n, cles[n]) for n in ["local"] + distants if cles[n]]


def joignable(url: str, attente_max_s: int = 0, pas_s: int = 60, session=None) -> bool:
    """Attend que l'Ollama de la tour réponde (elle vient peut-être de s'allumer)."""
    s = session or requests
    fin = time.time() + attente_max_s
    while True:
        try:
            if s.get(url.rstrip("/") + "/api/version", timeout=8).status_code == 200:
                return True
        except requests.RequestException:
            pass
        if time.time() + pas_s > fin:
            return False
        time.sleep(pas_s)


def _json(texte: str) -> dict:
    texte = re.sub(r"<think>.*?</think>", "", texte, flags=re.S).strip()  # bloc de réflexion (Qwen)
    m = re.search(r"\{.*\}", texte, re.S)
    return json.loads(m.group(0) if m else texte)


def demander(fournisseur: str, cle: str, consigne: str, contenu: str, cfg_ia: dict, session=None) -> dict:
    """Envoie la demande et renvoie le JSON de la réponse ; lève une exception en cas d'échec."""
    s = session or requests
    if fournisseur == "local":
        r = s.post(cle.rstrip("/") + "/api/chat", timeout=cfg_ia["local"].get("delai_s", 300), json={
            "model": cfg_ia["local"]["modele"],
            "stream": False,
            "format": "json",
            "think": False,  # Qwen3.x réfléchit par défaut : inutile ici, et ça rallonge chaque appel
            "keep_alive": "10m",
            "options": {"temperature": 0.2, "num_ctx": 16384},
            "messages": [{"role": "system", "content": consigne}, {"role": "user", "content": contenu}],
        })
        if r.status_code != 200:
            raise RuntimeError(f"Ollama HTTP {r.status_code}")
        return _json(r.json()["message"]["content"])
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
