"""Conversation Telegram : code d'invitation, questionnaire de profil, commandes."""
import hmac
import re

from .journal import log
from .telegram import TelegramErreur
from .texte import (ANGLAIS, AUTRES_MAX, CONTRATS, FREQUENCES, LIEUX_MAX, NIVEAUX, echapper, frequence, lire_langues,
                    repartir_metiers, reponse_negative,
                    liste_mots, texte_langues, texte_lieux, JOURS, jours_lieux, plusieurs_villes, texte_rythme)

RAYONS = [10, 20, 30, 50, 100]
ESSAIS_MAX = 5
ORDRE = ["metier", "autres", "ville", "rayon", "lieux", "contrats", "niveau", "salaire", "mots", "exclus", "anglais",
         "langues", "frequence"]
TEXTE_LIBRE = ("metier", "autres", "ville", "lieu_ville", "salaire", "mots", "exclus", "langues")
A_BOUTONS = ("rayon", "lieux", "lieu_rayon", "jour", "lieu_jour", "contrats", "niveau", "anglais", "frequence")
LIBELLES = {
    "metier": "Métier",
    "autres": "Autres noms",
    "niveau": "Niveau",
    "anglais": "Anglais",
    "langues": "Autres langues",
    "ville": "Ville",
    "rayon": "Rayon",
    "lieux": "Autres villes",
    "contrats": "Contrat",
    "salaire": "Salaire min.",
    "mots": "Mots-clés",
    "exclus": "À éviter",
    "frequence": "Rythme",
}
COMMANDES = [
    ("profil", "Voir ou modifier mon profil"),
    ("stop", "Ne plus recevoir d'offres"),
    ("reprendre", "Recevoir à nouveau les offres"),
    ("supprimer", "Effacer toutes mes données"),
    ("aide", "Comment ça marche"),
]


def code_valide(propose: str, attendu: str) -> bool:
    a = (propose or "").strip().lower().encode()
    b = (attendu or "").strip().lower().encode()
    return bool(b) and hmac.compare_digest(a, b)


def _rythme_phrase(p: dict) -> str:
    """Fin de phrase « …, lundi, mercredi et vendredi » ou « …, Paris le lundi, Lyon le mercredi »."""
    return texte_rythme(p) if plusieurs_villes(p) else texte_rythme(p).lower()


def _meme_ville(a: dict, b: dict) -> bool:
    if a.get("insee") and b.get("insee"):
        return a["insee"] == b["insee"]
    return bool(a.get("nom")) and (a.get("nom") or "").strip().lower() == (b.get("nom") or "").strip().lower()


def resume_profil(p: dict) -> str:
    def val(champ):
        v = p.get(champ)
        if champ == "ville":
            return echapper(v["nom"]) if v else "—"
        if champ == "rayon":
            return f"{v} km" if v else "—"
        if champ == "lieux":
            return echapper(", ".join(f"{v.get('nom')} ({r} km)" for v, r, _ in jours_lieux(p)[1:])) if v else "—"
        if champ == "contrats":
            return ", ".join(CONTRATS[c] for c in v) if v else "tous"
        if champ == "salaire":
            return f"{v} k€ brut/an" if v else "non précisé"
        if champ in ("mots", "exclus", "autres"):
            return echapper(", ".join(v)) if v else "—"
        if champ == "niveau":
            return NIVEAUX.get(v or "", "peu importe")
        if champ == "anglais":
            return ANGLAIS.get(v or "", "—")
        if champ == "langues":
            return echapper(texte_langues(v)) if v else "—"
        if champ == "frequence":
            if plusieurs_villes(p):
                return echapper(texte_rythme(p))
            n = frequence(p)
            return f"{n} fois par semaine ({FREQUENCES[n][1].lower()})" if n > 1 else "1 fois par semaine (le lundi)"
        return echapper(v) if v else "—"
    return "\n".join(f"<b>{LIBELLES[c]}</b> : {val(c)}" for c in ORDRE)


class Bot:
    def __init__(self, tg, db, secrets):
        self.tg = tg
        self.db = db
        self.code = secrets.code
        self.geo = None  # fonction de recherche de commune (injectée pour les tests)

    # ------------------------------------------------------------ entrée
    def traiter(self, upd: dict):
        try:
            if "callback_query" in upd:
                self._bouton(upd["callback_query"])
            elif "message" in upd:
                self._message(upd["message"])
        except TelegramErreur as e:
            log("Telegram :", e)
        except Exception as e:  # une erreur sur un message ne doit pas arrêter le bot
            log("Erreur en traitant un message :", type(e).__name__, e)

    def _message(self, m: dict):
        chat = m.get("chat", {})
        if chat.get("type") != "private":
            return
        cid = chat["id"]
        de = m.get("from", {})
        u = self.db.user_ou_nouveau(cid, de.get("first_name", ""), de.get("username", ""))
        texte = (m.get("text") or "").strip()

        if not u["invited"]:
            self._invitation(u, texte)
            return

        if texte.startswith("/"):
            cmd = texte.split()[0][1:].split("@")[0].lower()
            return self._commande(u, cmd)

        if not texte and any(k in m for k in ("document", "photo", "voice", "audio", "video", "sticker")):
            return self._envoyer(cid, "Je ne lis que les messages texte et les boutons 🙂")

        etape = u["step"] or ""
        if etape.startswith("ville_choix"):
            etape = "ville"
        elif etape == "lieu_choix":
            etape = "lieu_ville"
        if etape in TEXTE_LIBRE:
            return self._reponse(u, etape, texte)
        if etape in A_BOUTONS:
            return self._envoyer(cid, "Utilise les boutons du message ci-dessus 🙂")
        self._envoyer(cid, "Je ne comprends que les commandes : /profil, /stop, /reprendre, /supprimer, /aide.")

    # ------------------------------------------------------------ invitation
    def _invitation(self, u, texte):
        cid = u["chat_id"]
        if u["tries"] >= ESSAIS_MAX:
            return
        propose = texte
        if texte.startswith("/start"):
            propose = texte[len("/start"):].strip()
            if not propose:
                return self._envoyer(cid, "Bonjour 👋 Ce bot est réservé aux amis de Gustave. Envoie-moi ton code d'invitation.")
        if code_valide(propose, self.code):
            self.db.maj_user(cid, invited=1, tries=0)
            log(f"Nouvel ami invité : {cid}")
            self._envoyer(cid, "Code bon ✅ Le matin vers 8 h, au rythme que tu choisiras, je t'enverrai les offres d'emploi "
                               "qui collent le mieux à ton profil. Quelques questions pour le remplir :")
            self._demander(cid, "metier", suite=True)
        else:
            self.db.maj_user(cid, tries=u["tries"] + 1)
            if u["tries"] + 1 < ESSAIS_MAX:
                self._envoyer(cid, "Code incorrect.")

    # ------------------------------------------------------------ commandes
    def _commande(self, u, cmd):
        cid = u["chat_id"]
        complet = bool(u["profile"].get("metier") and u["profile"].get("ville"))
        if cmd == "start":
            if complet:
                return self._afficher_profil(u)
            return self._demander(cid, "metier", suite=True)
        if cmd == "profil":
            if not complet:
                return self._demander(cid, ORDRE[0], suite=True)
            return self._afficher_profil(u)
        if cmd == "stop":
            self.db.maj_user(cid, active=0)
            return self._envoyer(cid, "C'est noté, je ne t'envoie plus rien. /reprendre pour relancer, "
                                      "/supprimer pour effacer tes données.")
        if cmd == "reprendre":
            if not complet:
                return self._demander(cid, ORDRE[0], suite=True)
            self.db.maj_user(cid, active=1)
            self.db.x("DELETE FROM kv WHERE k=?", (f"stop_admin:{cid}",))
            return self._envoyer(cid, "C'est reparti : prochaines offres vers 8 h, "
                                      + echapper(_rythme_phrase(u["profile"])) + ".")
        if cmd == "supprimer":
            return self._envoyer(cid, "Effacer ton profil et l'historique des offres ?",
                                 [[{"text": "Oui, tout effacer", "callback_data": "del:oui"},
                                   {"text": "Non", "callback_data": "del:non"}]])
        if cmd == "aide":
            return self._envoyer(cid, "Le matin vers 8 h, au rythme choisi dans /profil, je t'envoie de 3 à 5 nouvelles offres "
                                      "(LinkedIn, Indeed, Welcome to the Jungle, HelloWork, France Travail, Profilculture, Emploi Culture Grand Est, Choisir le service public, Station F) triées selon ton profil, avec la raison du choix. "
                                      "Si rien ne colle, juste un petit « Rien pour toi ce matin ».\n\n"
                                      "/profil voir ou modifier ton profil\n/stop arrêter\n/reprendre relancer\n"
                                      "/supprimer tout effacer")
        self._envoyer(cid, "Commande inconnue. /aide pour la liste.")

    def _afficher_profil(self, u):
        p = u["profile"]
        etat = "✅ actif" if u["active"] else "⏸ en pause (/reprendre)"
        boutons, ligne = [], []
        for c in ORDRE:
            ligne.append({"text": LIBELLES[c], "callback_data": f"edit:{c}"})
            if len(ligne) == 3:
                boutons.append(ligne)
                ligne = []
        if ligne:
            boutons.append(ligne)
        self._envoyer(u["chat_id"], f"<b>Ton profil</b> ({etat})\n\n{resume_profil(p)}\n\n"
                                    "Touche un champ pour le modifier.", boutons)

    # ------------------------------------------------------------ questions
    def _demander(self, cid, champ, suite):
        """Pose la question d'un champ. suite=True : on enchaîne sur le champ suivant ensuite."""
        u = self.db.user(cid)
        p = u["profile"]
        p["_suite"] = suite
        self.db.maj_user(cid, step=champ, profile=p)
        passer = [[{"text": "Passer", "callback_data": f"skip:{champ}"}]]
        if champ == "metier":
            self._envoyer(cid, "Quel <b>métier</b> ou poste cherches-tu ? (ex. « développeur web », « comptable »)")
        elif champ == "autres":
            self._envoyer(cid, f"Ce métier s'annonce-t-il sous <b>d'autres noms</b> ? Jusqu'à {AUTRES_MAX}, séparés par "
                               "une virgule (ex. « intégrateur web, développeur front »). Je les chercherai aussi.",
                          passer)
        elif champ == "niveau":
            self._envoyer(cid, "Ton <b>niveau d'expérience</b> dans ce métier ?",
                          [[{"text": t, "callback_data": f"niv:{c}"}] for c, t in NIVEAUX.items()]
                          + [[{"text": "Peu importe", "callback_data": "niv:x"}]])
        elif champ == "anglais":
            self._envoyer(cid, "Ton <b>niveau d'anglais</b> ? (pour écarter les offres qui en demandent plus)",
                          [[{"text": t, "callback_data": f"ang:{c}"} for c, t in list(ANGLAIS.items())[:2]],
                           [{"text": t, "callback_data": f"ang:{c}"} for c, t in list(ANGLAIS.items())[2:]]])
        elif champ == "langues":
            self._envoyer(cid, "Tu parles <b>d'autres langues</b> (en plus du français et de l'anglais) ? "
                               "Avec ton niveau, séparées par des virgules (ex. « espagnol courant, allemand scolaire »).",
                          passer)
        elif champ == "ville":
            self._envoyer(cid, "Dans quelle <b>ville</b> ?")
        elif champ == "rayon":
            self._envoyer(cid, "Jusqu'à quelle <b>distance</b> de cette ville ?",
                          [[{"text": f"{r} km", "callback_data": f"rayon:{r}"} for r in RAYONS]])
        elif champ == "lieux":
            lieux = p.get("lieux") or []
            boutons = []
            if len(lieux) < LIEUX_MAX:
                boutons.append([{"text": "➕ Ajouter une ville", "callback_data": "lx:add"}])
            if lieux:
                boutons.append([{"text": "Retirer les autres villes", "callback_data": "lx:vider"}])
            boutons.append([{"text": "C'est tout" if lieux else "Non, juste celle-là", "callback_data": "lx:ok"}])
            deja = f"\nPour l'instant : {echapper(texte_lieux(p))}." if p.get("ville") else ""
            self._envoyer(cid, f"Veux-tu aussi chercher <b>dans d'autres villes</b> ? (jusqu'à {LIEUX_MAX} en plus, "
                               f"chacune avec sa distance){deja}", boutons)
        elif champ == "lieu_ville":
            self._envoyer(cid, "Quelle <b>autre ville</b> ?")
        elif champ == "lieu_rayon":
            nom = echapper(((p.get("_lieu") or {}).get("nom")) or "cette ville")
            self._envoyer(cid, f"Jusqu'à quelle <b>distance</b> de {nom} ?",
                          [[{"text": f"{r} km", "callback_data": f"lrayon:{r}"} for r in RAYONS]])
        elif champ == "jour":
            nom = echapper((p.get("ville") or {}).get("nom") or "ta ville")
            self._envoyer(cid, "Avec plusieurs villes, chaque ville a <b>son jour</b> : je cherche et je t'envoie "
                               f"les offres d'une ville le jour choisi pour elle.\nQuel jour pour <b>{nom}</b> ?",
                          [[{"text": JOURS[j].capitalize(), "callback_data": f"jr:{j}"} for j in range(len(JOURS))]])
        elif champ == "lieu_jour":
            nom = echapper(((p.get("_lieu") or {}).get("nom")) or "cette ville")
            pris = {j for _, _, j in jours_lieux(p)}
            self._envoyer(cid, f"Quel <b>jour</b> pour {nom} ?",
                          [[{"text": JOURS[j].capitalize(), "callback_data": f"lj:{j}"}
                            for j in range(len(JOURS)) if j not in pris]])
        elif champ == "contrats":
            self.db.maj_user(cid, profile={**p, "_choix": list(p.get("contrats") or [])})
            self._envoyer(cid, "Quels <b>contrats</b> ? Coche puis valide (rien de coché = tous).",
                          self._boutons_contrats(p.get("contrats") or []))
        elif champ == "salaire":
            self._envoyer(cid, "<b>Salaire minimum</b> en k€ brut par an ? (ex. 35)", passer)
        elif champ == "mots":
            self._envoyer(cid, "<b>Mots-clés</b> qui comptent pour toi, séparés par des virgules "
                               "(compétences, outils, secteur, télétravail…)", passer)
        elif champ == "exclus":
            self._envoyer(cid, "Des mots à <b>éviter</b> ? (ex. « commercial, nuit »)", passer)
        elif champ == "frequence":
            if plusieurs_villes(p):  # le rythme vient des jours des villes
                if not suite:
                    self._envoyer(cid, f"Avec plusieurs villes, le rythme suit leurs jours : "
                                       f"{echapper(texte_rythme(p))}. Change-les dans « Autres villes ».")
                return self._fin_champ(cid, p, "frequence")
            self._envoyer(cid, "Dernière question : <b>combien de fois par semaine</b> veux-tu recevoir des offres ?\n"
                               "Moins souvent = les offres des jours sautés sont regroupées.",
                          [[{"text": f"{n} × — {t}", "callback_data": f"frq:{n}"}] for n, (_, t) in FREQUENCES.items()])

    def _boutons_contrats(self, choix):
        codes = list(CONTRATS)
        lignes = []
        for i in range(0, len(codes), 3):
            lignes.append([{"text": ("✅ " if c in choix else "") + CONTRATS[c], "callback_data": f"ct:{c}"}
                           for c in codes[i:i + 3]])
        lignes.append([{"text": "Valider", "callback_data": "ct:ok"}])
        return lignes

    def _reponse(self, u, champ, texte):
        cid = u["chat_id"]
        p = u["profile"]
        if not texte:
            return self._envoyer(cid, "Réponds par un message texte.")
        if champ == "metier":
            if len(texte) < 2:
                return self._envoyer(cid, "Un peu plus précis ?")
            # plusieurs métiers d'un coup (« chef de projet, chargé de communication… ») : le 1er devient
            # le métier, les suivants passent en tête des « autres noms » (chacun est cherché à part)
            p["metier"], p["autres"] = repartir_metiers(texte, p.get("autres"))
        elif champ == "ville":
            return self._ville(u, texte)
        elif champ == "lieu_ville":
            return self._ville(u, texte, autre=True)
        elif champ == "salaire":
            m = re.search(r"\d+(?:[.,]\d+)?", texte.replace(" ", ""))
            if not m:
                return self._envoyer(cid, "Donne un nombre en k€ (ex. 35), ou touche Passer.")
            v = float(m.group().replace(",", "."))
            if v >= 1000:
                v = v / 1000
            if v < 5 or v > 500:
                return self._envoyer(cid, "Ça me paraît étrange : donne un montant annuel en k€ (ex. 35).")
            p["salaire"] = int(round(v))
        elif champ in ("mots", "exclus"):
            p[champ] = [] if reponse_negative(texte) else liste_mots(texte)  # « Non » = rien à noter
        elif champ == "autres":
            p["autres"] = [] if reponse_negative(texte) else \
                [t[:80] for t in liste_mots(texte) if len(t) >= 2][:AUTRES_MAX]
        elif champ == "langues":
            langues, inconnues = lire_langues(texte)
            if inconnues:
                return self._envoyer(cid, f"Je ne reconnais pas « {echapper(inconnues[0][:40])} ». Écris le nom de la "
                                          "langue puis le niveau (scolaire, courant, bilingue), ou touche Passer.")
            p["langues"] = dict(list(langues.items())[:6])
        self._fin_champ(cid, p, champ)

    def _ville(self, u, texte, autre=False):
        """Ville principale (autre=False) ou une des autres villes de recherche (autre=True)."""
        cid = u["chat_id"]
        try:
            trouvees = self.geo(texte) if self.geo else []
        except Exception as e:
            log("geo.api.gouv.fr :", type(e).__name__)
            trouvees = None
        if trouvees is None:
            p = u["profile"]
            v = {"nom": texte[:60], "insee": "", "cp": "", "dep": ""}
            if autre:
                return self._garder_lieu(cid, p, v)
            p["ville"] = v
            return self._fin_champ(cid, p, "ville")
        if not trouvees:
            return self._envoyer(cid, "Je ne trouve pas cette commune. Essaie l'orthographe exacte (ex. « Lyon »).")
        p = u["profile"]
        p["_villes"] = trouvees
        self.db.maj_user(cid, profile=p, step="lieu_choix" if autre else "ville_choix")
        if len(trouvees) == 1:
            return self._choisir_ville(cid, 0)
        boutons = [[{"text": f"{v['nom']} ({v['dep']})", "callback_data": f"ville:{i}"}] for i, v in enumerate(trouvees)]
        self._envoyer(cid, "Laquelle ?", boutons)

    def _choisir_ville(self, cid, i):
        u = self.db.user(cid)
        p = u["profile"]
        autre = u["step"] == "lieu_choix"
        villes = p.pop("_villes", None) or []
        if i >= len(villes):
            return self._demander(cid, "lieu_ville" if autre else "ville", p.get("_suite", True))
        if autre:
            return self._garder_lieu(cid, p, villes[i])
        p["ville"] = villes[i]
        self._fin_champ(cid, p, "ville")

    def _garder_lieu(self, cid, p, ville):
        """Autre ville choisie : on refuse un doublon, sinon on demande sa distance."""
        deja = [p.get("ville") or {}] + [l.get("ville") or {} for l in p.get("lieux") or []]
        if any(_meme_ville(ville, d) for d in deja):
            self.db.maj_user(cid, profile=p)
            self._envoyer(cid, f"{echapper(ville['nom'])} est déjà dans ta recherche.")
            return self._demander(cid, "lieux", p.get("_suite", True))
        p["_lieu"] = ville
        self.db.maj_user(cid, profile=p)
        self._demander(cid, "lieu_rayon", p.get("_suite", True))

    def _fin_champ(self, cid, p, champ):
        suite = p.get("_suite", True)
        self.db.maj_user(cid, profile=p)
        if suite and champ != ORDRE[-1]:
            return self._demander(cid, ORDRE[ORDRE.index(champ) + 1], suite=True)
        self._terminer(cid)

    def _terminer(self, cid):
        u = self.db.user(cid)
        premiere = bool(u["profile"].get("_suite", True))
        p = {k: v for k, v in u["profile"].items() if not k.startswith("_")}
        if premiere:
            self.db.maj_user(cid, profile=p, step=None, active=1)
            if plusieurs_villes(p):  # chaque ville son jour, dès le premier envoi
                intro = ("Profil enregistré ✅ Tes offres arriveront vers 8 h, chaque ville son jour : "
                         + echapper(texte_rythme(p)).replace(" le ", " chaque ") + ".")
            else:
                intro = ("Profil enregistré ✅ Premières offres demain matin vers 8 h, puis "
                         + echapper(_rythme_phrase(p)).replace("le lundi", "chaque lundi") + ".")
        else:
            self.db.maj_user(cid, profile=p, step=None)
            intro = "Profil mis à jour ✅" + ("" if u["active"] else " (envois en pause : /reprendre)")
        self._envoyer(cid, f"{intro}\n\n{resume_profil(p)}\n\n/profil pour modifier, /stop pour arrêter.")

    # ------------------------------------------------------------ boutons
    def _bouton(self, cq):
        msg = cq.get("message") or {}
        cid = msg.get("chat", {}).get("id")
        data = cq.get("data", "")
        self.tg.repondre_bouton(cq["id"])
        u = self.db.user(cid) if cid else None
        if not u or not u["invited"]:
            return
        genre, _, val = data.partition(":")
        p = u["profile"]
        if genre == "edit" and val in ORDRE:
            return self._demander(cid, val, suite=False)
        if genre == "skip" and u["step"] == val:
            if val == "salaire":
                p["salaire"] = None
            elif val in ("mots", "exclus", "autres"):
                p[val] = []
            elif val == "langues":
                p["langues"] = {}
            return self._fin_champ(cid, p, val)
        if genre == "rayon" and u["step"] == "rayon" and val.isdigit():
            p["rayon"] = int(val)
            return self._fin_champ(cid, p, "rayon")
        if genre == "niv" and u["step"] == "niveau" and (val in NIVEAUX or val == "x"):
            p["niveau"] = val if val in NIVEAUX else None
            return self._fin_champ(cid, p, "niveau")
        if genre == "ang" and u["step"] == "anglais" and val in ANGLAIS:
            p["anglais"] = val
            return self._fin_champ(cid, p, "anglais")
        if genre == "frq" and u["step"] == "frequence" and val.isdigit() and int(val) in FREQUENCES:
            p["frequence"] = int(val)
            return self._fin_champ(cid, p, "frequence")
        if genre == "ville" and u["step"] in ("ville_choix", "lieu_choix") and val.isdigit():
            return self._choisir_ville(cid, int(val))
        if genre == "lx" and u["step"] == "lieux":
            if val == "add" and len(p.get("lieux") or []) < LIEUX_MAX:
                # première autre ville : d'abord le jour de la ville principale
                demande = p.get("lieux") or isinstance(p.get("jour"), int)
                return self._demander(cid, "lieu_ville" if demande else "jour", p.get("_suite", True))
            if val == "vider":
                p["lieux"] = []
                p.pop("jour", None)  # le jour de la ville principale sera redemandé
                self.db.maj_user(cid, profile=p)
                return self._demander(cid, "lieux", p.get("_suite", True))
            if val == "ok":
                p["lieux"] = list(p.get("lieux") or [])
                return self._fin_champ(cid, p, "lieux")
        if genre == "jr" and u["step"] == "jour" and val.isdigit() and int(val) < len(JOURS):
            p["jour"] = int(val)
            self.db.maj_user(cid, profile=p)
            return self._demander(cid, "lieu_ville", p.get("_suite", True))
        if genre == "lrayon" and u["step"] == "lieu_rayon" and val.isdigit() and p.get("_lieu"):
            p["_lieu_rayon"] = int(val)
            self.db.maj_user(cid, profile=p)
            return self._demander(cid, "lieu_jour", p.get("_suite", True))
        if genre == "lj" and u["step"] == "lieu_jour" and val.isdigit() and p.get("_lieu"):
            j = int(val)
            if j >= len(JOURS) or j in {x for _, _, x in jours_lieux(p)}:
                return self._demander(cid, "lieu_jour", p.get("_suite", True))
            p["lieux"] = list(p.get("lieux") or []) + [{"ville": p.pop("_lieu"), "rayon": p.pop("_lieu_rayon", 20),
                                                        "jour": j}]
            if len(p["lieux"]) >= LIEUX_MAX:  # plus de place : question suivante
                return self._fin_champ(cid, p, "lieux")
            self.db.maj_user(cid, profile=p)
            return self._demander(cid, "lieux", p.get("_suite", True))
        if genre == "ct" and u["step"] == "contrats":
            choix = list(p.get("_choix") or [])
            if val == "ok":
                p["contrats"] = [c for c in CONTRATS if c in choix]
                p.pop("_choix", None)
                return self._fin_champ(cid, p, "contrats")
            if val in CONTRATS:
                choix.remove(val) if val in choix else choix.append(val)
                p["_choix"] = choix
                self.db.maj_user(cid, profile=p)
                return self.tg.modifier(cid, msg["message_id"],
                                        "Quels <b>contrats</b> ? Coche puis valide (rien de coché = tous).",
                                        self._boutons_contrats(choix))
        if genre == "del":
            if val == "oui":
                self.db.supprimer_user(cid)
                log(f"Ami supprimé : {cid}")
                return self.tg.modifier(cid, msg["message_id"], "Tout est effacé. Au revoir 👋")
            return self.tg.modifier(cid, msg["message_id"], "Rien n'a été effacé.")

    def _envoyer(self, cid, texte, boutons=None):
        try:
            return self.tg.envoyer(cid, texte, boutons)
        except TelegramErreur as e:
            if e.code == 403:
                self.db.maj_user(cid, active=0)
                log(f"{cid} a bloqué le bot : mis en pause")
            else:
                raise
