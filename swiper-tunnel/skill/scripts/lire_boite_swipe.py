#!/usr/bin/env python3
"""Lit ta boîte email de swipe en IMAP, sans jamais y écrire, et range les emails d'un tunnel dans ton OS Copywriting.

Pourquoi une boîte à toi : les emails d'un tunnel (la séquence qui suit l'inscription) ne se récupèrent pas depuis une page
publique. Il faut s'être inscrit au tunnel avec une adresse, puis lire cette boîte. L'idéal est une adresse DÉDIÉE aux
inscriptions de swipe (une boîte Gmail gratuite fait l'affaire) : ta boîte personnelle n'a rien à faire ici.

La connexion s'ouvre en `readonly=True` : le serveur lui-même refuse alors toute écriture. Aucun message ne peut être marqué
lu, déplacé ou supprimé par erreur. C'est une garantie du protocole, pas une discipline du script.

Mise en place, une fois :
    python3 lire_boite_swipe.py --preparer      écrit le fichier à remplir (hors de tout dépôt, lisible par toi seul)
    python3 lire_boite_swipe.py --test          vérifie que la connexion s'ouvre

Ensuite :
    python3 lire_boite_swipe.py --de "domaine-de-l-expediteur.com" --depuis 2026-11-01
    python3 lire_boite_swipe.py --de "domaine-de-l-expediteur.com" --depuis 2026-11-01 --extraire --tunnel <nom-du-tunnel>
"""
from __future__ import annotations

import argparse
import email
import email.policy
import email.utils
import html
import imaplib
import os
import re
import sys
import unicodedata
from datetime import date, datetime
from pathlib import Path

import chemins

FICHIER_REGLAGES = Path(os.environ.get("SWIPER_TUNNEL_BOITE") or Path.home() / ".swiper-tunnel" / "boite.env")
MARQUE = "<<<A_COLLER>>>"
MODELE = f"""# =============================================================
#  À FAIRE : remplacer les {MARQUE} ci-dessous, puis enregistrer.
#  Ce fichier reste sur ton Mac, hors de tout dépôt. Ne le partage pas.
# =============================================================

# 1. L'adresse email dédiée à tes inscriptions de swipe (ex. une boîte Gmail gratuite).
SWIPE_IMAP_USER={MARQUE}

# 2. Son mot de passe D'APPLICATION (jamais le mot de passe habituel du compte). Sur Gmail :
#    a. https://myaccount.google.com/signinoptions/twosv  active la validation en 2 étapes ;
#    b. https://myaccount.google.com/apppasswords  crée un mot de passe d'application, nomme-le « swiper-tunnel » ;
#    c. colle ici les 16 lettres.
SWIPE_IMAP_PASSWORD={MARQUE}

# Gmail est réglé d'office. Une autre messagerie : décommente et remplis (le nom du serveur IMAP et son port).
# SWIPE_IMAP_HOST=imap.gmail.com
# SWIPE_IMAP_PORT=993
"""


def sortir(message: str) -> None:
    chemins.sortir(message)


def preparer() -> None:
    if FICHIER_REGLAGES.exists():
        sortir(f"{FICHIER_REGLAGES} existe déjà : je ne l'écrase pas. Ouvre-le pour le modifier.")
    FICHIER_REGLAGES.parent.mkdir(parents=True, exist_ok=True)
    FICHIER_REGLAGES.write_text(MODELE, encoding="utf-8")
    FICHIER_REGLAGES.chmod(0o600)
    print(f"Fichier créé : {FICHIER_REGLAGES}\nOuvre-le, remplace les {MARQUE}, enregistre, puis lance : "
          "python3 lire_boite_swipe.py --test")


def charger_env() -> dict:
    """Lit le fichier de réglages. Pas de dépendance externe."""
    if not FICHIER_REGLAGES.exists():
        sortir(f"{FICHIER_REGLAGES} est introuvable. Lance d'abord : python3 lire_boite_swipe.py --preparer")
    valeurs = {}
    for ligne in FICHIER_REGLAGES.read_text(encoding="utf-8").splitlines():
        ligne = ligne.strip()
        if not ligne or ligne.startswith("#") or "=" not in ligne:
            continue
        cle, _, valeur = ligne.partition("=")
        valeurs[cle.strip()] = valeur.strip().strip('"').strip("'")
    manquant = [c for c in ("SWIPE_IMAP_USER", "SWIPE_IMAP_PASSWORD") if not valeurs.get(c)]
    if manquant:
        sortir("il manque dans " + str(FICHIER_REGLAGES) + " : " + ", ".join(manquant))
    if any(MARQUE in v for v in valeurs.values()):
        sortir(f"il reste des {MARQUE} dans {FICHIER_REGLAGES} : remplace-les par tes valeurs.")
    return valeurs


def connecter(env: dict, dossier: str = "INBOX") -> imaplib.IMAP4_SSL:
    hote = env.get("SWIPE_IMAP_HOST", "imap.gmail.com")
    port = int(env.get("SWIPE_IMAP_PORT", "993"))
    motdepasse = env["SWIPE_IMAP_PASSWORD"].replace(" ", "")   # Gmail accepte le mot de passe d'application avec ou sans espaces
    try:
        client = imaplib.IMAP4_SSL(hote, port)
        client.login(env["SWIPE_IMAP_USER"], motdepasse)
    except (imaplib.IMAP4.error, OSError) as erreur:
        sortir(f"connexion refusée par {hote} : {erreur}. Si le message parle d'identifiants, c'est le mot de passe "
               "d'application qui est en cause, jamais le mot de passe habituel du compte.")
    client.select(f'"{dossier}"', readonly=True)   # readonly : le serveur refuse toute écriture sur cette session
    return client


def critere(de: str | None, depuis: str | None, jusqua: str | None) -> list[str]:
    """Le critère IMAP. Les dates IMAP s'écrivent 01-Aug-2026."""
    parts: list[str] = []
    if de:
        if re.search(r'["\r\n]', de):
            sortir("l'expéditeur ne doit contenir ni guillemet ni saut de ligne.")
        parts += ["FROM", f'"{de}"']
    for drapeau, valeur in (("SINCE", depuis), ("BEFORE", jusqua)):
        if not valeur:
            continue
        try:
            jour = datetime.strptime(valeur, "%Y-%m-%d").date()
        except ValueError:
            sortir(f"date attendue en AAAA-MM-JJ, reçu « {valeur} ».")
        mois = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"][jour.month - 1]
        parts += [drapeau, f"{jour.day:02d}-{mois}-{jour.year}"]   # le mois en anglais, quelle que soit la langue du Mac
    return parts or ["ALL"]


def texte_du_message(message) -> str:
    """Le corps en texte. On préfère le text/plain ; sinon on dégrossit le HTML."""
    partie = message.get_body(preferencelist=("plain",))
    if partie is not None:
        return html.unescape(partie.get_content())
    partie = message.get_body(preferencelist=("html",))
    if partie is None:
        return ""
    brut = partie.get_content()
    brut = re.sub(r"(?is)<(script|style).*?</\1>", " ", brut)
    brut = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</tr>", "\n", brut)
    brut = re.sub(r"(?s)<[^>]+>", " ", brut)
    brut = html.unescape(brut)
    brut = re.sub(r"[ \t]+", " ", brut)
    return re.sub(r"\n{3,}", "\n\n", brut).strip()


def liens_du_message(texte: str) -> list[str]:
    """Les URL du corps, dédoublonnées et dans l'ordre. Les emails portent les liens de l'étape suivante : c'est souvent
    par eux qu'on découvre les pages qu'aucun bouton public ne montre."""
    trouves = re.findall(r"https?://[^\s<>\"'\)\]]+", texte)
    vus, ordonnes = set(), []
    for lien in trouves:
        lien = lien.rstrip(".,;:!?")
        if lien not in vus:
            vus.add(lien)
            ordonnes.append(lien)
    return ordonnes


def ardoise(valeur: str, longueur: int = 60) -> str:
    """Un nom de fichier sans accent ni caractère spécial."""
    sans_accent = unicodedata.normalize("NFKD", valeur).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", sans_accent).strip("-").lower()
    return (slug[:longueur].rstrip("-")) or "sans-objet"


def date_du_message(message) -> date:
    try:
        return email.utils.parsedate_to_datetime(str(message.get("Date", ""))).date()
    except (TypeError, ValueError):
        return date.today()


def ecrire_brut(message, texte: str, liens: list[str], dossier: Path) -> Path:
    jour = date_du_message(message)
    sujet = str(message.get("Subject", "")).strip()
    expediteur = str(message.get("From", "")).strip()
    chemin = dossier / f"{jour.isoformat()}-{ardoise(sujet)}.md"
    lignes = [
        "---", "type: email-brut", f"expediteur: {expediteur}", f"objet: {sujet}", f"date: {jour.isoformat()}", "---", "",
        f"# {sujet}", "", f"> De : {expediteur} · reçu le {jour.strftime('%d/%m/%Y')}", "",
        "## Le corps, tel quel", "", texte, "",
    ]
    if liens:
        lignes += ["## Les liens, dans l'ordre du corps", ""]
        lignes += [f"{i}. {lien}" for i, lien in enumerate(liens, 1)]
        lignes.append("")
    chemin.write_text("\n".join(lignes), encoding="utf-8")
    return chemin


def main() -> None:
    analyseur = argparse.ArgumentParser(description="Lit ta boîte de swipe en IMAP, en lecture seule.")
    analyseur.add_argument("--preparer", action="store_true", help="écrit le fichier de réglages à remplir")
    analyseur.add_argument("--test", action="store_true", help="vérifie seulement que la connexion s'ouvre")
    analyseur.add_argument("--de", help="filtre sur l'expéditeur, ex. exemple.com")
    analyseur.add_argument("--depuis", help="AAAA-MM-JJ")
    analyseur.add_argument("--jusqua", help="AAAA-MM-JJ")
    analyseur.add_argument("--extraire", action="store_true", help="écrit un brut par email dans ton OS (avec --tunnel)")
    analyseur.add_argument("--tunnel", help="le nom du tunnel, pour --extraire")
    analyseur.add_argument("--os", help="le dossier de ton OS Copywriting (sinon : celui où tu te trouves)")
    analyseur.add_argument("--limite", type=int, default=60)
    analyseur.add_argument("--dossier", default="INBOX", help="dossier IMAP (un libellé Gmail est un dossier)")
    analyseur.add_argument("--liste-dossiers", action="store_true", help="liste les dossiers IMAP et s'arrête")
    a = analyseur.parse_args()

    if a.preparer:
        return preparer()
    if a.extraire and not a.tunnel:
        sortir("--extraire demande --tunnel <nom-du-tunnel>.")
    racine = dossier_sortie = None
    if a.extraire:
        racine = chemins.dossier_os(a.os)
        dossier_sortie = chemins.dossier_bruts(racine, a.tunnel, "emails")

    env = charger_env()
    client = connecter(env, a.dossier)
    try:
        if a.liste_dossiers:
            for ligne in client.list()[1]:
                print(ligne.decode(errors="replace"))
            return
        if a.test:
            etat, donnees = client.search(None, "ALL")
            total = len(donnees[0].split()) if etat == "OK" and donnees[0] else 0
            print(f"Connexion ouverte sur {env['SWIPE_IMAP_USER']} en lecture seule.")
            print(f"   {total} message(s) dans {a.dossier}.")
            return

        etat, donnees = client.search(None, *critere(a.de, a.depuis, a.jusqua))
        if etat != "OK":
            sortir(f"la recherche IMAP a échoué : {etat}")
        identifiants = donnees[0].split()
        if not identifiants:
            print("Aucun message ne correspond. Élargis --depuis, ou vérifie --de.")
            return
        identifiants = identifiants[-a.limite:]
        print(f"{len(identifiants)} message(s) retenu(s).\n")
        for numero in identifiants:
            etat, brut = client.fetch(numero, "(RFC822)")
            if etat != "OK" or not brut or not isinstance(brut[0], tuple):
                print(f"  message {numero.decode()} illisible, passé")
                continue
            message = email.message_from_bytes(brut[0][1], policy=email.policy.default)
            print(f"  {date_du_message(message).isoformat()}  {str(message.get('Subject', '')).strip()[:78]}")
            if a.extraire:
                texte = texte_du_message(message)
                chemin = ecrire_brut(message, texte, liens_du_message(texte), dossier_sortie)
                print(f"      -> {chemins.relatif(chemin, racine)}")
    finally:
        try:
            client.close()
        except Exception:
            pass
        client.logout()


if __name__ == "__main__":
    main()
