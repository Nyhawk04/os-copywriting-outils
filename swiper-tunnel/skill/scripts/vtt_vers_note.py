#!/usr/bin/env python3
"""Transforme un fichier de sous-titres .vtt en note minutée, rangée dans ton OS Copywriting.

    python3 vtt_vers_note.py <fichier.vtt> <tunnel> <nom> <titre> [url] [--os <dossier de l'OS>]

Les sous-titres automatiques de YouTube répètent chaque ligne trois fois (effet de défilement) et coupent les phrases au
milieu. Tel quel, un .vtt de 850 Ko donne une note illisible où rien ne se cite. Ce script dédoublonne et regroupe par
minute : on obtient un texte lisible dont chaque passage porte son horodatage, ce qui permet d'ancrer un ressort sur un
moment précis de la vidéo.

La note va dans `a-moi/swipe-tunnels/<tunnel>/bruts/videos/<nom>.md`.
Normalement c'est `recuperer_video.py` qui l'appelle, après avoir téléchargé les sous-titres.
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path

import chemins

HORODATAGE = re.compile(r"^(?:(\d\d):)?(\d\d):(\d\d)\.\d+\s+-->")


def lire_vtt(chemin: Path) -> list[tuple[int, str]]:
    """Une liste (seconde de début, texte), sans doublons."""
    sortie: list[tuple[int, str]] = []
    seconde = 0
    vus: set[str] = set()
    for ligne in chemin.read_text(encoding="utf-8", errors="replace").splitlines():
        m = HORODATAGE.match(ligne)
        if m:
            h, mn, s = (int(x or 0) for x in m.groups())
            seconde = h * 3600 + mn * 60 + s
            continue
        texte = re.sub(r"<[^>]+>", "", ligne).strip()
        if not texte or texte.startswith(("WEBVTT", "Kind:", "Language:", "NOTE")):
            continue
        if texte in vus:
            continue
        vus.add(texte)
        sortie.append((seconde, texte))
    return sortie


def par_minute(morceaux: list[tuple[int, str]]) -> list[tuple[int, str]]:
    blocs: dict[int, list[str]] = {}
    for seconde, texte in morceaux:
        blocs.setdefault(seconde // 60, []).append(texte)
    return [(m, " ".join(t)) for m, t in sorted(blocs.items())]


def ecrire_note(vtt: Path, destination: Path, titre: str, url: str = "") -> tuple[int, int]:
    """Écrit la note minutée. Rend (nombre de mots, nombre de minutes)."""
    blocs = par_minute(lire_vtt(vtt))
    mots = sum(len(t.split()) for _, t in blocs)
    lignes = [
        "---", "type: transcript", f"titre: {titre}",
        f"source: {url}" if url else "source: [matière manquante]",
        f"mots: {mots}", "---", "",
        f"# {titre}", "",
        f"> Transcript minuté, {mots} mots, {len(blocs)} minutes. Sous-titres automatiques,",
        "> dédoublonnés et regroupés par minute. Les mots sont ceux de la piste automatique :",
        "> la ponctuation et les hésitations n'y sont pas fiables, et un chiffre prononcé se réécoute avant d'être cité.", "",
    ]
    for minute, texte in blocs:
        lignes.append(f"**[{minute:02d}:00]** {texte}")   # MM:SS : le début de la minute
        lignes.append("")
    destination.write_text("\n".join(lignes), encoding="utf-8")
    return mots, len(blocs)


def main() -> None:
    analyseur = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    analyseur.add_argument("vtt")
    analyseur.add_argument("tunnel")
    analyseur.add_argument("nom")
    analyseur.add_argument("titre")
    analyseur.add_argument("url", nargs="?", default="")
    analyseur.add_argument("--os")
    a = analyseur.parse_args()
    source = Path(a.vtt)
    if not source.is_file():
        chemins.sortir(f"{source} est introuvable.")
    racine = chemins.dossier_os(a.os)
    chemins.verifier_nom(a.nom)
    destination = chemins.dossier_bruts(racine, a.tunnel, "videos") / f"{a.nom}.md"
    mots, minutes = ecrire_note(source, destination, a.titre, a.url)
    if not mots:
        destination.unlink()
        chemins.sortir("ce fichier ne contient aucun texte : rien n'est rangé.")
    print(f"  -> {chemins.relatif(destination, racine)} ({mots} mots, {minutes} min)")


if __name__ == "__main__":
    main()
