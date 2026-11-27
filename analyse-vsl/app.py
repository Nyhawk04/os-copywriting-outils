#!/usr/bin/env python3
"""Analyse VSL : le serveur local de l'app.

Il ne répond qu'à ce Mac (127.0.0.1). Il sert la page, la vidéo (avec reprise de lecture
au milieu du fichier, sinon on ne peut pas avancer dans la vidéo), les notes, et fabrique
la fiche PDF. Il reçoit aussi les prises vidéo de l'enregistreur, morceau par morceau
(routes `/api/analyses/<id>/videos…`, le stockage est dans enregistrements.py).

Lancement : python3 app.py            (puis ouvrir http://127.0.0.1:8777)
            python3 app.py --ouvrir   (ouvre le navigateur tout seul)
"""
import argparse
import hashlib
import json
import mimetypes
import os
import re
import signal
import subprocess
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse

import enregistrements as EN
import landing as LA
import pipeline as P
import reglages as R
import swipe

PORT = 8777
NOM_APP = "analyse-vsl"   # ce que `/api/version` répond : lancer.sh y reconnaît cette app, et pas un autre programme du même port
STATIQUE = P.ICI / "static"
IDENT = re.compile(r"^[A-Za-z0-9_-]{1,120}$")
EN_COURS = {"attente", "telechargement", "transcription", "traduction"}
ANALYSE_EN_COURS = "L'analyse tourne encore : attends qu'elle finisse."
ANALYSE_TRANSCRIT = "L'analyse transcrit déjà une vidéo : attends qu'elle finisse."    # Whisper ne tourne pas deux fois à la fois
TRANSCRIPTION_DANS_L_ANALYSE = "Une prise de cette analyse est en cours de transcription : attends qu'elle finisse."

# Les prises vidéo : ce qui peut apparaître dans une URL, et les messages que le navigateur affiche tels quels.
CHIFFRES = re.compile(r"[0-9]{1,9}")      # un numéro de prise ou de morceau (str.isdigit accepterait « ² » ou « ١ »)
PISTES_VIDEO = {piste for pistes in EN.PISTES.values() for piste in pistes}
FICHIERS_VIDEO = {**{f"{piste}.mp4": "video/mp4" for piste in PISTES_VIDEO}, "vignette.jpg": "image/jpeg",
                  EN.TRANSCRIPTION: "text/plain; charset=utf-8"}    # en texte brut : Chrome l'affiche au lieu de le télécharger
RANGEMENT_EN_COURS = "Le rangement tourne déjà : attends qu'il finisse."
ENREGISTREMENT_EN_COURS = "Un enregistrement tourne sur cette analyse : arrête-le d'abord."
ARRETE = ("Cet enregistrement s'est arrêté (l'app a été coupée trop longtemps) : "
          "ce qui a été reçu est gardé dans Mes vidéos.")
DESORDRE = "Morceau hors d'ordre."
PISTE_INCONNUE = "Piste inconnue pour cet enregistrement."
INTROUVABLE = "Cette vidéo n'existe plus : recharge la liste."
DEMANDE_MAL_FORMEE = "Demande mal formée."
DISQUE = "Le disque est peut-être plein : libère de la place, puis réessaie."


def empreinte_code(dossier=None):
    """L'empreinte du code de l'app : les `*.py` du dossier (pas des sous-dossiers), nom et contenu, dans l'ordre des noms.
    Calculée une fois au démarrage (`DEMARREE`) et relue à chaque `/api/version` : quand les deux diffèrent, le code a
    changé sur le disque depuis que ce serveur tourne."""
    h = hashlib.sha256()
    for chemin in sorted((dossier or P.ICI).glob("*.py")):
        try:
            h.update(chemin.name.encode("utf-8") + b"\0" + chemin.read_bytes() + b"\0")
        except OSError:
            continue   # un fichier qui vient de disparaître (mise à jour en cours) : l'empreinte change, c'est ce qu'on veut
    return h.hexdigest()


DEMARREE = empreinte_code()
ACTIVITES = ("analyse", "rangement", "capture", "enregistrement", "transcription")   # ce que l'app peut être en train de faire


def analyses_ici():
    """Les analyses du dossier de données, `(identifiant, meta)` : ni la corbeille ni un dossier qui n'en est pas une."""
    try:
        dossiers = [d for d in P.DATA.iterdir() if d.is_dir()]
    except FileNotFoundError:
        dossiers = []
    for d in dossiers:
        meta = P.lire_json(d / "meta.json")
        if isinstance(meta, dict) and meta.get("id"):
            yield d.name, meta


def analyse_transcrit():
    """Une analyse (n'importe laquelle) en est à Whisper : une transcription de prise attend qu'elle finisse."""
    return any(meta.get("etape") == "transcription" for _, meta in analyses_ici())


def ce_qui_tourne():
    """Les mots (de `ACTIVITES`, dans cet ordre) de ce que l'app fait en ce moment : redémarrer l'interromprait. Vide au
    repos. Lit le disque et la mémoire du serveur, sans rien écrire, et ne reste jamais bloquée derrière une prise qui
    s'arrête : `EN.occupations` n'attend le verrou des vidéos qu'une demi-seconde (lancer.sh n'attend que 2 s)."""
    mots = set()
    idents = []
    for ident, meta in analyses_ici():
        idents.append(ident)
        if meta.get("etape") in EN_COURS:
            mots.add("analyse")
        if swipe.rangement_en_cours(ident):
            mots.add("rangement")
        if LA.en_cours(ident):
            mots.add("capture")
    if idents:
        mots |= EN.occupations(idents)
    return [mot for mot in ACTIVITES if mot in mots]


def fichier_pid():
    return P.DATA / "serveur.pid"


def ecrire_pid():
    """Le pid de CE serveur, que lancer.sh lit pour l'arrêter à la mise à jour (après avoir vérifié que c'est bien lui).
    Facultatif : sans lui, lancer.sh retombe sur le pid qui écoute sur le port. Un disque plein ou des droits qui manquent
    ne doivent donc pas empêcher l'app de servir ; on le note au journal et on continue."""
    try:
        fichier_pid().write_text(f"{os.getpid()}\n", encoding="utf-8")
    except OSError as e:
        P.journaliser("serveur.pid", f"non écrit ({e}) : lancer.sh retrouvera le serveur par son port")


def retirer_pid():
    """À la sortie propre : retire `serveur.pid`, mais seulement s'il porte encore notre pid (un serveur plus récent a pu
    prendre la place)."""
    try:
        if fichier_pid().read_text(encoding="utf-8").strip() == str(os.getpid()):
            fichier_pid().unlink()
    except OSError:
        pass


def arret_propre(signum, frame):
    raise KeyboardInterrupt   # « arrête-toi » (TERM) vaut Ctrl+C : le `finally` de main() retire serveur.pid


class Refus(Exception):
    """Une requête refusée avec un code HTTP, un message à montrer et, au besoin, des en-têtes de réponse."""

    def __init__(self, code, message, entetes=None):
        super().__init__(message)
        self.code = code
        self.entetes = entetes


# Ce que les routes vidéo traduisent en réponse (voir `erreur_video`) ; le reste part en 500 comme ailleurs.
ERREURS_VIDEO = (Refus, EN.Occupe, EN.Arrete, EN.Desordre, EN.ListeIllisible, FileNotFoundError, ValueError, OSError)


REMARQUES_MAX = 20_000   # caractères de remarques gardés par analyse dans la liste : de quoi chercher, sans alourdir la réponse


def texte_des_remarques(notes):
    """Le texte des commentaires d'une analyse, un par ligne : la recherche de la bibliothèque le parcourt."""
    textes = (c.get("texte") for c in notes.get("commentaires", []) if isinstance(c, dict))
    return "\n".join(t for t in textes if isinstance(t, str))[:REMARQUES_MAX]


def liste_analyses():
    sortie = []
    if not P.DATA.exists():
        return sortie
    for d in P.DATA.iterdir():
        meta = P.lire_json(d / "meta.json") if d.is_dir() else None
        if not meta or not meta.get("id"):
            continue
        notes = P.lire_notes(d.name)
        meta["compteurs"] = {
            "commentaires": len(notes.get("commentaires", [])),
            "surlignages": len(notes.get("surlignages", [])),
            "objets": len(notes.get("objets", [])),
        }
        meta["remarques_texte"] = texte_des_remarques(notes)
        meta["vignette"] = (d / "vignette.jpg").exists()
        try:
            EN.lister(d.name)   # d'abord : c'est lui qui termine les prises dont l'app s'est arrêtée, `resume` les compte
            meta["videos"] = EN.resume(d.name)
        except Exception:  # noqa: BLE001 — la liste d'UNE analyse ne doit jamais faire tomber la bibliothèque entière
            meta["videos"] = {"nombre": 0, "duree": 0}   # l'erreur, elle, se lit dans l'onglet « Mes vidéos » de l'analyse
        sortie.append(meta)
    return sorted(sortie, key=lambda m: m.get("cree", ""), reverse=True)


def reprendre_interrompues():
    """Une analyse ou un rangement « en cours » au démarrage a été coupé (Mac éteint, app fermée). Une transcription de
    prise restée « en cours » l'est aussi : `liste_analyses` appelle `EN.lister`, qui la passe en erreur (« relance-la »)."""
    for meta in liste_analyses():
        if meta.get("etape") in EN_COURS:
            P.maj_meta(meta["id"], etape="erreur",
                       detail="Analyse interrompue (l'app a été fermée). Clique sur « Relancer ».")
        if (meta.get("landing") or {}).get("etape") == "capture":
            P.maj_meta(meta["id"], landing={**meta["landing"], "etape": "erreur",
                                            "detail": "Capture interrompue (l'app a été fermée)."})
        if (meta.get("swipe") or {}).get("etape") in swipe.EN_COURS_SWIPE:
            swipe.etat_swipe(meta["id"], etape="erreur",
                             detail="Rangement interrompu (l'app a été fermée) : reclique sur le bouton du swipe")


def lancer_analyse(ident, url):
    LA.lancer_auto(ident, url)
    threading.Thread(target=P.analyser, args=(ident, url), daemon=True).start()


class Gestionnaire(BaseHTTPRequestHandler):
    server_version = "AnalyseVSL/1.0"

    def log_message(self, fmt, *args):  # journal discret : seulement les erreurs
        if args and str(args[1] if len(args) > 1 else "").startswith(("4", "5")):
            super().log_message(fmt, *args)

    # ------------------------------------------------------------ réponses
    def envoyer(self, code, corps=b"", type_="application/json; charset=utf-8", entetes=None):
        if isinstance(corps, (dict, list)):
            corps = json.dumps(corps, ensure_ascii=False).encode("utf-8")
        elif isinstance(corps, str):
            corps = corps.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", type_)
        self.send_header("Content-Length", str(len(corps)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (entetes or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(corps)

    def erreur(self, code, message):
        self.envoyer(code, {"erreur": message})

    def lire_corps(self, limite=30_000_000):
        n = int(self.headers.get("Content-Length") or 0)
        if n > limite:
            raise ValueError("requête trop lourde")
        brut = self.rfile.read(n) if n else b"{}"
        return json.loads(brut.decode("utf-8") or "{}")

    def lire_octets(self, limite):
        """Le corps brut de la requête : un morceau de vidéo. Refusé sans être lu quand il dépasse `limite`, refusé
        quand il arrive coupé ou sans taille annoncée : un morceau à moitié reçu ne doit jamais être compté, ce serait
        un trou dans la vidéo."""
        annonce = self.headers.get("Content-Length")
        if annonce is None:
            raise Refus(411, "Taille du morceau absente : renvoie-le.")
        try:
            taille = int(annonce)
        except ValueError:
            taille = -1
        if taille < 0:
            raise Refus(400, DEMANDE_MAL_FORMEE)
        if taille > limite:
            raise Refus(413, "Morceau trop lourd.", {"Connection": "close"})   # ce corps-là n'est pas lu
        brut = self.rfile.read(taille)
        if len(brut) < taille:
            raise Refus(400, "Morceau incomplet : renvoie-le.")
        return brut

    def ignorer_corps(self):
        """Lit et jette, par blocs, le corps d'une requête qui n'en attend pas (ou que l'on refuse) : jusqu'à
        `EN.MORCEAU_MAX` octets. Fermer la connexion avec des octets non lus la réinitialise, et le navigateur
        perd alors la réponse : il verrait une coupure réseau au lieu du code, et renverrait le même corps."""
        try:
            reste = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return
        if reste > EN.MORCEAU_MAX:
            return
        while reste > 0:
            bloc = self.rfile.read(min(reste, 1 << 20))
            if not bloc:
                return
            reste -= len(bloc)

    def objet_json(self):
        """Le corps JSON de la requête, qui doit être un objet."""
        try:
            corps = self.lire_corps()
        except ValueError:   # trop lourd, pas du JSON, pas de l'UTF-8
            corps = None
        if not isinstance(corps, dict):
            raise ValueError(DEMANDE_MAL_FORMEE)
        return corps

    def fichier(self, chemin, type_=None, telecharger=None):
        chemin = Path(chemin)
        if not chemin.is_file():
            return self.erreur(404, "fichier introuvable")
        type_ = type_ or mimetypes.guess_type(chemin.name)[0] or "application/octet-stream"
        taille = chemin.stat().st_size
        entetes = {"Accept-Ranges": "bytes"}
        if telecharger:
            entetes["Content-Disposition"] = "attachment; filename*=UTF-8''" + quote(telecharger)
        plage = self.headers.get("Range")
        debut, fin, code = 0, taille - 1, 200
        if plage:
            m = re.match(r"bytes=(\d*)-(\d*)", plage)
            if m:
                if m.group(1):
                    debut = int(m.group(1))
                    fin = int(m.group(2)) if m.group(2) else taille - 1
                else:  # « les N derniers octets »
                    debut = max(0, taille - int(m.group(2) or 0))
                fin = min(fin, taille - 1)
                if debut > fin:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{taille}")
                    self.end_headers()
                    return
                code = 206
                entetes["Content-Range"] = f"bytes {debut}-{fin}/{taille}"
        longueur = fin - debut + 1
        self.send_response(code)
        self.send_header("Content-Type", type_)
        self.send_header("Content-Length", str(longueur))
        for k, v in entetes.items():
            self.send_header(k, v)
        self.end_headers()
        if self.command == "HEAD":
            return
        with open(chemin, "rb") as f:
            f.seek(debut)
            reste = longueur
            try:
                while reste > 0:
                    bloc = f.read(min(1 << 20, reste))
                    if not bloc:
                        break
                    self.wfile.write(bloc)
                    reste -= len(bloc)
            except (BrokenPipeError, ConnectionResetError):
                pass  # le navigateur a coupé (il saute ailleurs dans la vidéo) : normal

    # ------------------------------------------------------------ réglages
    def reglages(self):
        """Ce que montre la fenêtre Réglages."""
        try:
            reglages, abime = R.lire(), ""
        except RuntimeError as e:
            reglages, abime = dict(R.DEFAUTS), str(e)
        return {"prenom": reglages["prenom"], "os": str(R.dossier_os() or "") if not abime else "", "erreur": abime}

    def changer_reglages(self, corps):
        """Vérifie tout avant d'écrire quoi que ce soit : un réglage refusé laisse les anciens en place."""
        prenom, dossier_os = (str(corps.get(c) or "").strip() for c in ("prenom", "os"))
        if len(prenom) > 40 or re.search(r"[\n\r{}]", prenom):
            raise Refus(400, "Le prénom est trop long, ou contient un caractère interdit.")
        if dossier_os:
            dossier = Path(dossier_os).expanduser()
            if not dossier.is_absolute() or not (dossier / "swipe").is_dir():
                raise Refus(400, "Ce dossier ne ressemble pas à ton OS Copywriting : il lui manque son dossier swipe. "
                                 "Donne le dossier qui contient CLAUDE.md et swipe, ou laisse le champ vide.")
            dossier_os = str(dossier)
        R.ecrire(prenom=prenom, os=dossier_os)

    # ------------------------------------------------------------ routes
    def refuser_etranger(self):
        """Une page web ouverte dans le même navigateur peut viser 127.0.0.1 : seules les pages de l'app passent.
        Rend True quand la requête est refusée."""
        hotes = {f"{h}:{self.server.server_address[1]}" for h in ("127.0.0.1", "localhost")}
        origine = self.headers.get("Origin")
        if self.headers.get("Host") in hotes and (origine is None or origine in {f"http://{h}" for h in hotes}):
            return False
        self.close_connection = True
        self.erreur(403, "Cette adresse ne répond qu'à l'app.")
        return True

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        if self.refuser_etranger():
            return
        chemin = unquote(urlparse(self.path).path)
        parts = [p for p in chemin.split("/") if p]
        try:
            if self.routes_videos("GET", parts):
                return
            if chemin in ("/", "/index.html") or (parts and parts[0] == "vsl"):
                return self.fichier(STATIQUE / "index.html", "text/html; charset=utf-8")
            if parts[:1] == ["static"] and len(parts) == 2 and re.match(r"^[\w.-]+$", parts[1]):
                return self.fichier(STATIQUE / parts[1])
            if parts[:1] == ["fiche"] and len(parts) == 2 and IDENT.match(parts[1]):
                return self.fichier(STATIQUE / "fiche.html", "text/html; charset=utf-8")
            if parts == ["api", "analyses"]:
                return self.envoyer(200, liste_analyses())
            if parts == ["api", "version"]:
                return self.envoyer(200, {"app": NOM_APP, "demarree": DEMARREE, "disque": empreinte_code(),
                                          "occupe": ce_qui_tourne()})
            if parts == ["api", "reglages"]:
                return self.envoyer(200, self.reglages())
            if parts == ["api", "disque"]:
                return self.envoyer(200, {"libre": EN.espace_libre()})
            if parts == ["api", "corbeille"]:
                return self.envoyer(200, P.lister_corbeille())
            if parts[:2] == ["api", "analyses"] and len(parts) >= 3:
                ident = parts[2]
                if not IDENT.match(ident) or not (P.dossier(ident) / "meta.json").exists():
                    return self.erreur(404, "analyse introuvable")
                d = P.dossier(ident)
                if len(parts) == 3:
                    return self.envoyer(200, {
                        "meta": P.lire_json(d / "meta.json", {}),
                        "transcript": P.lire_json(d / "transcript.json"),
                        "landing": LA.lire(ident),
                    })
                if parts[3] == "notes":
                    notes = P.lire_notes(ident)
                    if P.notes_recuperees(ident):   # un fichier abîmé vient d'être remplacé par sa copie de secours
                        notes = {**notes, "recupere": True}
                    return self.envoyer(200, notes)
                if parts[3] == "fiche.pdf":
                    return self.fiche_pdf(ident)
                if parts[3] == "landing.pdf":
                    return self.landing_pdf(ident)
            if parts[:1] == ["media"] and len(parts) >= 3 and IDENT.match(parts[1]):
                d = P.dossier(parts[1])
                if parts[2] == "video.mp4":
                    return self.fichier(d / "video.mp4", "video/mp4")
                if parts[2] == "vignette.jpg":
                    return self.fichier(d / "vignette.jpg", "image/jpeg")
                if parts[2] == "landing" and len(parts) == 4 and re.fullmatch(r"[0-9]{1,3}\.jpg", parts[3]):
                    return self.fichier(LA.image(parts[1], parts[3][:-4]), "image/jpeg")
                if parts[2] == "image" and len(parts) == 4:
                    t = float(parts[3].removesuffix(".jpg"))
                    return self.fichier(P.image_a(parts[1], t), "image/jpeg")
                if parts[2] == "videos" and len(parts) == 5 and CHIFFRES.fullmatch(parts[3]) \
                        and parts[4] in FICHIERS_VIDEO:
                    return self.fichier(EN.dossier_video(parts[1], int(parts[3])) / parts[4], FICHIERS_VIDEO[parts[4]])
            return self.erreur(404, "page introuvable")
        except Exception as e:  # noqa: BLE001
            return self.erreur(500, str(e))

    def do_POST(self):
        if self.refuser_etranger():
            return
        parts = [p for p in urlparse(self.path).path.split("/") if p]
        try:
            if self.routes_videos("POST", parts):   # elles lisent leur corps elles-mêmes
                return
            corps = self.lire_corps()
            if parts == ["api", "reglages"]:
                try:
                    self.changer_reglages(corps if isinstance(corps, dict) else {})
                except Refus as e:
                    return self.erreur(e.code, str(e))
                return self.envoyer(200, self.reglages())
            if parts[:2] == ["api", "corbeille"] and len(parts) == 3 and parts[2] in ("restaurer", "vider"):
                return self.corbeille_agir(parts[2], corps)
            if parts == ["api", "analyses"]:
                url = (corps.get("url") or "").strip()
                if not re.match(r"^https?://\S+$", url):
                    return self.erreur(400, "Colle un lien complet, qui commence par https://")
                ident = P.reserver_identifiant(url)   # le dossier est créé ici : deux clics dans la même seconde ont deux identifiants
                P.maj_meta(ident, id=ident, url=url, cree=time.strftime("%Y-%m-%dT%H:%M:%S"),
                           titre="", etape="attente", detail="Démarrage")
                lancer_analyse(ident, url)
                return self.envoyer(201, {"id": ident})
            if parts[:2] == ["api", "analyses"] and len(parts) == 4 and IDENT.match(parts[2]):
                ident, action = parts[2], parts[3]
                meta = P.lire_json(P.dossier(ident) / "meta.json")
                if not meta:
                    return self.erreur(404, "analyse introuvable")
                if action in ("relancer", "traduire") and swipe.rangement_en_cours(ident):
                    return self.erreur(409, RANGEMENT_EN_COURS)
                if action == "ranger":
                    if meta.get("etape") != "pret":
                        return self.erreur(409, "L'analyse n'est pas terminée")
                    if swipe.destination() is None:
                        return self.erreur(409, swipe.RIEN_A_FAIRE)
                    if not swipe.lancer_rangement(ident, self.server.server_address[1]):
                        return self.erreur(409, "Le rangement tourne déjà")
                    return self.envoyer(200, {"ok": True})
                if action == "relancer":
                    if meta.get("etape") in EN_COURS:
                        return self.erreur(409, "l'analyse tourne déjà")
                    P.maj_meta(ident, etape="attente", detail="Démarrage", alerte="")
                    lancer_analyse(ident, meta["url"])
                    return self.envoyer(200, {"ok": True})
                if action == "landing":
                    try:
                        LA.lancer(ident, (corps.get("url") or meta.get("url") or "").strip())
                    except LA.Refus as e:
                        return self.erreur(409, str(e))
                    return self.envoyer(200, {"ok": True})
                if action == "traduire":
                    threading.Thread(target=P.relancer_traduction, args=(ident,), daemon=True).start()
                    return self.envoyer(200, {"ok": True})
            return self.erreur(404, "action inconnue")
        except Exception as e:  # noqa: BLE001
            return self.erreur(500, str(e))

    def do_PUT(self):
        if self.refuser_etranger():
            return
        parts = [p for p in urlparse(self.path).path.split("/") if p]
        try:
            if self.routes_videos("PUT", parts):
                return
            if parts[:2] == ["api", "analyses"] and len(parts) == 4 and parts[3] == "notes" \
                    and IDENT.match(parts[2]) and (P.dossier(parts[2]) / "meta.json").exists():
                return self.notes_enregistrer(parts[2])
            return self.erreur(404, "action inconnue")
        except Exception as e:  # noqa: BLE001
            return self.erreur(500, str(e))

    def do_DELETE(self):
        if self.refuser_etranger():
            return
        parts = [p for p in urlparse(self.path).path.split("/") if p]
        try:
            if self.routes_videos("DELETE", parts):
                return
            if parts[:2] == ["api", "analyses"] and len(parts) == 3 and IDENT.match(parts[2]):
                if (P.lire_json(P.dossier(parts[2]) / "meta.json") or {}).get("etape") in EN_COURS:
                    return self.erreur(409, ANALYSE_EN_COURS)   # le pipeline écrit dans ce dossier : on attend qu'il finisse
                if swipe.rangement_en_cours(parts[2]):  # le rangement écrit dans ce dossier et tient la vidéo
                    return self.erreur(409, RANGEMENT_EN_COURS)
                try:
                    en_cours = EN.enregistrement_en_cours(parts[2])
                except EN.ListeIllisible as e:   # on ne sait pas ce que l'analyse contient : rien n'est supprimé
                    return self.erreur(409, str(e))
                if en_cours:  # le navigateur y envoie encore des morceaux
                    return self.erreur(409, ENREGISTREMENT_EN_COURS)
                if LA.en_cours(parts[2]):  # Chrome écrit encore dans ce dossier
                    return self.erreur(409, "La capture de la landing tourne : attends qu'elle finisse.")
                if EN.transcription_en_cours(parts[2]):  # Whisper lit les vidéos de ce dossier
                    return self.erreur(409, TRANSCRIPTION_DANS_L_ANALYSE)
                return self.envoyer(200, {"ok": True, "corbeille": P.supprimer(parts[2])})   # le nom pour « Annuler »
            return self.erreur(404, "action inconnue")
        except Exception as e:  # noqa: BLE001
            return self.erreur(500, str(e))

    # ------------------------------------------------------------ la corbeille
    def corbeille_agir(self, action, corps):
        """POST /api/corbeille/restaurer {nom} : remet une analyse ou une prise. POST /api/corbeille/vider : efface tout."""
        if action == "vider":
            return self.envoyer(200, {"ok": True, "supprimes": P.vider_corbeille()})
        nom = corps.get("nom") if isinstance(corps, dict) else None
        try:
            if isinstance(nom, str) and nom.startswith("prise-"):
                EN.restaurer(nom)
            else:
                P.restaurer_analyse(nom)
        except P.CorbeilleRefus as e:
            return self.erreur(e.code, str(e))
        except EN.ListeIllisible as e:   # la liste des vidéos de l'analyse est cassée : on ne la touche pas
            return self.erreur(409, str(e))
        return self.envoyer(200, {"ok": True})

    # ------------------------------------------------------------ les notes
    def notes_enregistrer(self, ident):
        """PUT …/notes : les notes de la page, avec le `rev` qu'elle a lu. Un `rev` périmé (un autre onglet a enregistré)
        rend 409 avec ce que le disque porte, et n'écrit rien ; sans `rev` (une page ouverte avant la mise à jour) l'envoi
        est accepté comme avant."""
        notes = self.lire_corps()
        rev = notes.get("rev") if isinstance(notes, dict) else None
        if not P.notes_valides(notes) or (rev is not None and (isinstance(rev, bool) or not isinstance(rev, int))):
            return self.erreur(400, "notes mal formées")
        notes.pop("rev", None)
        try:
            ecrites = P.ecrire_notes(ident, notes, rev=rev)
        except P.ConflitNotes as conflit:
            reponse = {"erreur": str(conflit), "notes": conflit.notes, "rev": conflit.notes["rev"]}
            if P.notes_recuperees(ident):   # le disque vient d'être remis en état : cette page ne doit rien y supprimer
                reponse["recupere"] = True
            return self.envoyer(409, reponse)
        return self.envoyer(200, {"ok": True, "enregistre": ecrites["enregistre"], "rev": ecrites["rev"]})

    # ------------------------------------------------------------ les prises vidéo
    def routes_videos(self, methode, parts):
        """Les routes `/api/analyses/<id>/videos…`. Rend False quand la requête n'en est pas une ; sinon elle est
        répondue ici, erreurs comprises."""
        if not (parts[:2] == ["api", "analyses"] and len(parts) >= 4 and parts[3] == "videos"
                and IDENT.match(parts[2])):
            return False
        try:
            self.route_videos(methode, parts[2], parts[4:])
        except ERREURS_VIDEO as e:
            self.erreur_video(e)
        return True

    def route_videos(self, methode, ident, reste):
        """`reste` : ce qui suit `/videos` dans l'URL. Un numéro de prise n'est fait que de chiffres, sinon 404."""
        if not reste:
            if methode == "GET":
                if not P.dossier(ident).is_dir():
                    return self.erreur(404, "analyse introuvable")
                return self.envoyer(200, {"videos": EN.lister(ident)})
            if methode == "POST":
                corps = self.objet_json()
                mode, pistes = corps.get("mode"), corps.get("pistes")
                # Un mode ou des pistes du mauvais type tombent dans le refus du module, qui dit quoi choisir.
                video = EN.creer(ident, mode if isinstance(mode, str) else "", pistes if isinstance(pistes, list) else [])
                return self.envoyer(201, {"video": video})
        elif CHIFFRES.fullmatch(reste[0]):
            n = int(reste[0])
            if len(reste) == 1 and methode == "PUT":
                return self.videos_modifier(ident, n)
            if len(reste) == 1 and methode == "DELETE":
                self.ignorer_corps()
                if swipe.rangement_en_cours(ident):  # le rangement envoie les vidéos gardées : on n'en efface pas
                    return self.erreur(409, RANGEMENT_EN_COURS)
                return self.envoyer(200, {"ok": True, "corbeille": EN.supprimer(ident, n)})
            if len(reste) == 2 and methode == "PUT":
                return self.videos_morceau(ident, n, reste[1])
            if len(reste) == 2 and methode == "POST" and reste[1] in ("vivant", "finir", "dossier", "transcrire"):
                self.ignorer_corps()
                if reste[1] == "transcrire":   # le fil part, la liste dit « en cours » ; les autres refus sont ceux du module
                    if analyse_transcrit():
                        raise Refus(409, ANALYSE_TRANSCRIT)
                    return self.envoyer(200, {"video": EN.lancer_transcription(ident, n)})
                if reste[1] == "vivant":
                    EN.vivant(ident, n)
                    return self.envoyer(200, {"ok": True})
                if reste[1] == "finir":
                    return self.envoyer(200, {"video": EN.finir(ident, n)})
                if reste[1] == "dossier":
                    return self.videos_dossier(ident, n)
        self.ignorer_corps()
        return self.erreur(404, "action inconnue")

    def videos_morceau(self, ident, n, piste):
        """PUT …/videos/<n>/<piste>?i=<k> : le morceau numéro k de la piste, en octets bruts."""
        # Le corps est lu en premier, quel que soit le refus qui suit (404, 400, 409) : un navigateur dont la connexion
        # est coupée sur un refus n'en voit pas le code, croit à une panne réseau et renvoie le morceau en boucle.
        octets = self.lire_octets(EN.MORCEAU_MAX)
        if piste not in PISTES_VIDEO:   # « ../meta.json » ou un nom inventé : le chemin n'est jamais construit
            return self.erreur(404, PISTE_INCONNUE)
        i = parse_qs(urlparse(self.path).query).get("i", [""])[0]
        if not CHIFFRES.fullmatch(i):
            raise ValueError("Numéro de morceau invalide.")
        try:
            suivant = EN.ajouter_morceau(ident, n, piste, int(i), octets)
        except ValueError as e:   # `i` et la taille sont déjà vérifiés : reste une piste que cette prise n'a pas
            return self.erreur(404, str(e))
        return self.envoyer(200, {"suivant": suivant})

    def videos_modifier(self, ident, n):
        """PUT …/videos/<n> : le titre, la case « Dans le swipe », et « garder ». Une clé absente ou nulle ne change rien."""
        corps = self.objet_json()
        types = {"titre": str, "dans_swipe": bool, "garder": bool}
        if any(corps.get(cle) is not None and not isinstance(corps[cle], type_) for cle, type_ in types.items()):
            raise ValueError(DEMANDE_MAL_FORMEE)
        video = EN.modifier(ident, n, titre=corps.get("titre"), dans_swipe=corps.get("dans_swipe"),
                            garder=bool(corps.get("garder")))
        return self.envoyer(200, {"video": video})

    def videos_dossier(self, ident, n):
        """POST …/videos/<n>/dossier : montre le dossier de la prise dans le Finder."""
        dossier = EN.dossier_video(ident, n)
        if not dossier.is_dir():
            return self.erreur(404, INTROUVABLE)
        try:
            subprocess.run(["/usr/bin/open", str(dossier)], timeout=10, check=True, capture_output=True)
        except (OSError, subprocess.SubprocessError):
            return self.erreur(500, f"Le dossier ne s'est pas ouvert. Ouvre-le à la main : {dossier}")
        return self.envoyer(200, {"ok": True})

    def erreur_video(self, e):
        """Une erreur des routes vidéo devient un code et un message qui dit quoi faire."""
        if isinstance(e, Refus):
            return self.envoyer(e.code, {"erreur": str(e)}, entetes=e.entetes)
        if isinstance(e, EN.Arrete):
            return self.erreur(409, ARRETE)
        if isinstance(e, EN.Desordre):
            return self.erreur(409, DESORDRE)
        if isinstance(e, (EN.Occupe, EN.ListeIllisible)):   # 409 : le navigateur s'arrête et montre le message, il ne réessaie pas
            return self.erreur(409, str(e))
        if isinstance(e, FileNotFoundError) and e.errno is None:   # levée par le module, avec son message français
            return self.erreur(404, str(e))
        if isinstance(e, ValueError):
            return self.erreur(400, str(e))
        print(f"Enregistrement : {type(e).__name__} : {e}", file=sys.stderr)   # le détail reste dans le terminal
        return self.erreur(500, DISQUE)

    # ------------------------------------------------------------ fiche PDF
    def fiche_pdf(self, ident):
        d = P.dossier(ident)
        meta = P.lire_json(d / "meta.json", {})
        notes = P.lire_notes(ident)
        for c in notes.get("commentaires", []):  # images prêtes avant que Chrome les demande
            P.image_a(ident, float(c.get("t", 0)))
        (d / "fiches").mkdir(exist_ok=True)
        horodatage = time.strftime("%Y-%m-%d-%H%M%S")
        sortie = d / "fiches" / f"fiche-{horodatage}.pdf"
        port = self.server.server_address[1]
        P.imprimer_pdf(f"http://127.0.0.1:{port}/fiche/{ident}?impression=1", sortie)
        nom = f"Fiche VSL - {P.slug(meta.get('titre') or ident, 60)}.pdf"
        return self.fichier(sortie, "application/pdf", telecharger=nom)

    def landing_pdf(self, ident):
        if not LA.lire(ident):
            return self.erreur(404, "Cette analyse n'a pas de landing.")
        sortie = LA.imprimer(ident, self.server.server_address[1])
        titre = (P.lire_json(P.dossier(ident) / "meta.json", {}) or {}).get("titre") or ident
        return self.fichier(sortie, "application/pdf", telecharger=f"Landing - {P.slug(titre, 60)}.pdf")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=PORT)
    ap.add_argument("--ouvrir", action="store_true", help="ouvre l'app dans le navigateur")
    args = ap.parse_args()
    # Le port d'abord. Un second app.py lancé alors que l'app tourne déjà (lancer.sh n'a pas pu l'interroger à temps) échoue
    # ici, sans avoir touché au dossier de données : ni corbeille purgée, ni analyse de l'autre mise en erreur, ni prise
    # terminée une seconde fois.
    serveur = ThreadingHTTPServer(("127.0.0.1", args.port), Gestionnaire)
    serveur.daemon_threads = True
    P.DATA.mkdir(exist_ok=True)
    purgees = P.purger_corbeille()   # ce qui est à la corbeille depuis plus de 7 jours
    if purgees:
        print(f"Corbeille : {len(purgees)} élément(s) de plus de {P.CORBEILLE_JOURS} jours effacé(s).", flush=True)
    reprendre_interrompues()
    adresse = f"http://127.0.0.1:{args.port}"
    print(f"Analyse VSL tourne sur {adresse}  (Ctrl+C pour arrêter)", flush=True)
    if args.ouvrir:
        threading.Timer(0.6, lambda: webbrowser.open(adresse)).start()
    ecrire_pid()   # après la prise du port : un second serveur qui échoue plus haut n'a rien écrit
    avant = signal.signal(signal.SIGTERM, arret_propre)
    try:
        serveur.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        retirer_pid()
        if avant is not None:    # le gestionnaire ne survit pas au serveur (un test qui appelle main() garde son SIGTERM)
            signal.signal(signal.SIGTERM, avant)


if __name__ == "__main__":
    main()
