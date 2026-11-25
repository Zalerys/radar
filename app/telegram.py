"""Client minimal de l'API Bot Telegram (long polling)."""
import json
import time

import requests


class TelegramErreur(Exception):
    def __init__(self, code, description):
        super().__init__(f"{code} {description}")
        self.code = code
        self.description = description


class Telegram:
    def __init__(self, jeton: str, session=None):
        self._base = f"https://api.telegram.org/bot{jeton}"
        self._fichiers = f"https://api.telegram.org/file/bot{jeton}"
        self.s = session or requests.Session()

    def appel(self, methode, _delai=30, **params):
        corps = {k: (json.dumps(v) if isinstance(v, (dict, list)) else v) for k, v in params.items() if v is not None}
        for essai in range(3):
            try:
                r = self.s.post(f"{self._base}/{methode}", data=corps, timeout=_delai)
            except requests.RequestException as e:
                if essai == 2:
                    raise TelegramErreur(0, type(e).__name__)
                time.sleep(3)
                continue
            data = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
            if data.get("ok"):
                return data["result"]
            code = data.get("error_code", r.status_code)
            if code == 429:
                time.sleep(int(data.get("parameters", {}).get("retry_after", 5)) + 1)
                continue
            raise TelegramErreur(code, data.get("description", ""))
        raise TelegramErreur(429, "Too Many Requests")

    def updates(self, offset, attente=50):
        return self.appel("getUpdates", _delai=attente + 15, offset=offset, timeout=attente,
                          allowed_updates=["message", "callback_query"])

    def envoyer(self, chat_id, texte, boutons=None):
        return self.appel("sendMessage", chat_id=chat_id, text=texte, parse_mode="HTML",
                          disable_web_page_preview=True,
                          reply_markup={"inline_keyboard": boutons} if boutons else None)

    def modifier(self, chat_id, message_id, texte, boutons=None):
        try:
            return self.appel("editMessageText", chat_id=chat_id, message_id=message_id, text=texte,
                              parse_mode="HTML", disable_web_page_preview=True,
                              reply_markup={"inline_keyboard": boutons} if boutons else None)
        except TelegramErreur as e:
            if "not modified" in e.description:
                return None
            raise

    def repondre_bouton(self, callback_id, texte=None):
        try:
            self.appel("answerCallbackQuery", callback_query_id=callback_id, text=texte)
        except TelegramErreur:
            pass

    def telecharger(self, file_id, max_octets=5_000_000) -> bytes:
        info = self.appel("getFile", file_id=file_id)
        if info.get("file_size", 0) > max_octets:
            raise TelegramErreur(413, "fichier trop gros")
        r = self.s.get(f"{self._fichiers}/{info['file_path']}", timeout=60)
        r.raise_for_status()
        return r.content

    def commandes(self, liste):
        self.appel("setMyCommands", commands=[{"command": c, "description": d} for c, d in liste])
