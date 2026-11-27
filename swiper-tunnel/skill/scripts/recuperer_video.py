#!/usr/bin/env python3
"""Récupère le texte parlé d'une vidéo (ses sous-titres automatiques) et le range dans ton OS Copywriting.

    python3 recuperer_video.py <url> <tunnel> <nom> [--os <dossier de l'OS>]

Ce que ça fait : yt-dlp demande à la plateforme la piste de sous-titres automatiques dans la langue PARLÉE de la vidéo
(la piste « originale », pas une traduction automatique), sans télécharger la vidéo. Le texte est mis en note minutée par
`vtt_vers_note.py`, dans `a-moi/swipe-tunnels/<tunnel>/bruts/videos/<nom>.md`.

Ce que ça ne fait PAS : transcrire une vidéo qui n'a pas de sous-titres automatiques (beaucoup de lecteurs de pages de vente
n'en ont pas), ni une vidéo privée ou protégée. Dans ce cas le script s'arrête avec le code 2 et le dit : la vidéo va dans
les « trous » du tunnel, ou tu la transcris avec l'app Analyse VSL.
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import tempfile
from pathlib import Path

import chemins
import vtt_vers_note

DELAI = 120   # secondes
# La piste originale d'abord ; à défaut, les pistes françaises ou anglaises. `--write-sub` n'est PAS employé : avec lui
# yt-dlp échoue sur les vidéos sans piste manuelle et n'écrit aucun fichier, sans erreur nette.
LANGUES = [".*-orig", "fr.*,en.*"]


def trouver_yt_dlp() -> str:
    for chemin in (shutil.which("yt-dlp"), "/opt/homebrew/bin/yt-dlp", "/usr/local/bin/yt-dlp"):
        if chemin and Path(chemin).exists():
            return chemin
    chemins.sortir("yt-dlp n'est pas installé. Dans le Terminal : brew install yt-dlp")


def telecharger_sous_titres(yt_dlp: str, url: str, dossier: Path, langues: str) -> tuple[list[Path], str, str]:
    """(fichiers .vtt écrits, titre de la vidéo, messages d'erreur de yt-dlp)."""
    commande = [yt_dlp, "--skip-download", "--no-playlist", "--no-warnings", "--write-auto-subs", "--sub-langs", langues,
                "--sub-format", "vtt", "--no-simulate", "--print", "title", "-o", str(dossier / "%(id)s.%(ext)s"), url]
    try:
        fini = subprocess.run(commande, capture_output=True, text=True, timeout=DELAI)
    except subprocess.TimeoutExpired:
        chemins.sortir(f"yt-dlp n'a pas fini en {DELAI} s : la plateforme ne répond pas, réessaie plus tard.")
    titre = (fini.stdout.strip().splitlines() or [""])[0]
    return sorted(dossier.glob("*.vtt")), titre, fini.stderr.strip()


def main() -> None:
    analyseur = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    analyseur.add_argument("url")
    analyseur.add_argument("tunnel")
    analyseur.add_argument("nom")
    analyseur.add_argument("--os")
    a = analyseur.parse_args()
    if not a.url.startswith(("http://", "https://")):
        chemins.sortir("l'adresse doit commencer par http:// ou https://")
    chemins.verifier_slug(a.tunnel)
    chemins.verifier_nom(a.nom)
    racine = chemins.dossier_os(a.os)
    yt_dlp = trouver_yt_dlp()

    erreurs = ""
    with tempfile.TemporaryDirectory(prefix="swiper-tunnel-") as tmp:
        fichiers, titre = [], ""
        for langues in LANGUES:
            fichiers, titre, erreurs = telecharger_sous_titres(yt_dlp, a.url, Path(tmp), langues)
            if fichiers:
                break
        if not fichiers:
            raison = erreurs.splitlines()[-1][:200] if erreurs else "aucune piste de sous-titres automatiques sur cette vidéo"
            print(f"Pas de texte récupéré : {raison}.")
            print("Cette vidéo va dans les trous du tunnel. Pour l'avoir quand même : transcris-la avec l'app Analyse VSL.")
            raise SystemExit(2)
        vtt = fichiers[0]   # plusieurs pistes : la première par ordre alphabétique (la langue parlée, avec `-orig`)
        destination = chemins.dossier_bruts(racine, a.tunnel, "videos") / f"{a.nom}.md"
        if destination.exists():
            chemins.sortir(f"{chemins.relatif(destination, racine)} existe déjà : un brut se conserve. Change le nom.")
        mots, minutes = vtt_vers_note.ecrire_note(vtt, destination, titre or a.nom, a.url)
        langue = vtt.name.split(".")[-2] if vtt.name.count(".") >= 2 else "?"
    if not mots:
        destination.unlink()
        chemins.sortir("la piste de sous-titres est vide : rien n'est rangé.")
    print(f"  titre : {titre or '[inconnu]'} (piste « {langue} »)")
    print(f"  -> {chemins.relatif(destination, racine)} ({mots} mots, {minutes} min)")


if __name__ == "__main__":
    main()
