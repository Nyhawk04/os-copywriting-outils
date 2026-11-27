#!/usr/bin/env python3
"""Contrôle les templates d'un tunnel : leur frontmatter, et l'absence de contenu d'origine.

    python3 verifier_templates.py <tunnel> [--os <dossier de l'OS>]      tous les templates du tunnel
    python3 verifier_templates.py <fichier.md> [...]                     ceux-là seulement

Un template est un squelette vidé de tout contenu d'origine : tu l'ouvres et tu le remplis quand tu écris ta propre pièce.
Il ne se lit pas, il se remplit. Il vit dans `a-moi/swipe-tunnels/<tunnel>/templates/`.

Deux passes :
  1. le frontmatter : les six champs qu'un template doit porter pour qu'on le retrouve six mois plus tard
     (sans `role-tunnel`, on ne sait plus à quelle place du tunnel il correspond) ;
  2. le contenu d'origine : un template qui garde des morceaux de la copy swipée fabrique du plagiat le jour où tu le
     remplis. Les mots à bannir (noms de marque, prénoms, prix, chiffres) se listent dans `mots-origine.txt`, à la racine
     du dossier du tunnel, un par ligne. Sans ce fichier, la deuxième passe le dit et ne contrôle rien.

Code 0 : tout passe. Code 1 : au moins un défaut.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import chemins

CHAMPS_ATTENDUS = ["type", "pour", "mecanisme", "tunnel", "role-tunnel", "source"]


def frontmatter(texte: str) -> dict:
    """Les champs de tête (clé -> valeur, les valeurs sur plusieurs lignes sont recollées)."""
    lignes = texte.splitlines()
    if not lignes or lignes[0].strip() != "---":
        return {}
    champs: dict = {}
    cle = None
    for ligne in lignes[1:]:
        if ligne.strip() == "---":
            return champs
        m = re.match(r"^([a-z-]+):\s*(.*)$", ligne)
        if m:
            cle = m.group(1)
            champs[cle] = m.group(2).lstrip(">-").strip()
        elif cle and ligne.startswith("  "):
            champs[cle] = (champs[cle] + " " + ligne.strip()).strip()
    return {}   # jamais refermé : pas de frontmatter valable


def mots_origine(dossier_tunnel: Path) -> list[str] | None:
    fichier = dossier_tunnel / "mots-origine.txt"
    if not fichier.is_file():
        return None
    return [l.strip() for l in fichier.read_text(encoding="utf-8").splitlines() if l.strip() and not l.startswith("#")]


def controler(fichier: Path, interdits: list[str] | None) -> list[str]:
    texte = fichier.read_text(encoding="utf-8")
    defauts = []
    champs = frontmatter(texte)
    if not champs:
        return ["pas de frontmatter valable (il doit s'ouvrir et se fermer par `---`)"]
    for champ in CHAMPS_ATTENDUS:
        if not champs.get(champ):
            defauts.append(f"champ `{champ}` absent ou vide")
    corps = texte.split("\n---\n", 1)[-1]
    for mot in interdits or []:
        if re.search(r"(?<!\w)" + re.escape(mot) + r"(?!\w)", corps, re.I):
            defauts.append(f"contenu d'origine : « {mot} » ne doit pas survivre dans un template")
    return defauts


def main() -> None:
    analyseur = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    analyseur.add_argument("cibles", nargs="+", help="un nom de tunnel, ou des fichiers .md")
    analyseur.add_argument("--os")
    a = analyseur.parse_args()

    if len(a.cibles) == 1 and not a.cibles[0].endswith(".md"):
        racine = chemins.dossier_os(a.os)
        dossier = chemins.dossier_tunnel(racine, a.cibles[0])
        fichiers = sorted((dossier / "templates").glob("*.md"))
        if not fichiers:
            chemins.sortir(f"aucun template dans {chemins.relatif(dossier / 'templates', racine)}.")
    else:
        fichiers = [Path(c) for c in a.cibles]
        for f in fichiers:
            if not f.is_file():
                chemins.sortir(f"{f} est introuvable.")

    total = 0
    for fichier in fichiers:
        interdits = mots_origine(fichier.parent.parent)   # templates/ est dans le dossier du tunnel
        defauts = controler(fichier, interdits)
        if interdits is None and fichier == fichiers[0]:
            print("  Attention : pas de `mots-origine.txt` dans le dossier du tunnel, le contenu d'origine n'est pas contrôlé.")
        for defaut in defauts:
            print(f"  {fichier.name} : {defaut}")
        total += len(defauts)
    print(f"\n{len(fichiers)} template(s), {total} défaut(s).")
    sys.exit(1 if total else 0)


if __name__ == "__main__":
    main()
