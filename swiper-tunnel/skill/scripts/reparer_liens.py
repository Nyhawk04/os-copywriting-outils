#!/usr/bin/env python3
"""Recale les liens entre fiches d'un même tunnel sur les noms réels, grâce au numéro d'ordre.

    python3 reparer_liens.py <tunnel> [--appliquer] [--os <dossier de l'OS>]

Pourquoi ce script existe : quand on écrit les fiches une à une, chacune cite ses voisines par un nom qu'on DEVINE, puisque
les voisines n'existent pas encore. Et la numérotation bouge : chaque relevé d'emails insère des pièces entre celles déjà
fichées. Le numéro d'ordre (`07-` en tête du nom de fichier) est la seule clé fiable pour retrouver la bonne cible.

Un lien mort ne lève aucune erreur : il ouvre le vide. Une carte dont les renvois ne mènent nulle part vaut une pile de fiches.

Sont recalés : les liens Markdown `[texte](07-nom.md)` dont la cible commence par deux chiffres. Sans `--appliquer`,
le script montre ce qu'il changerait et n'écrit rien.
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path

import chemins

LIEN = re.compile(r"\]\((\d\d-[^)#\s]*?)(\.md)?(#[^)\s]*)?\)")


def fiches_par_numero(dossier: Path) -> dict[str, str]:
    """Le préfixe numérique d'une fiche vers son nom de fichier sans extension."""
    return {f.name[:2]: f.stem for f in sorted(dossier.glob("[0-9][0-9]-*.md"))}


def reparer(dossier: Path, appliquer: bool) -> int:
    table = fiches_par_numero(dossier)
    total = 0
    for fichier in sorted(dossier.glob("*.md")):
        texte = fichier.read_text(encoding="utf-8")
        changes: list[tuple[str, str]] = []

        def remplacer(m: re.Match) -> str:
            cible = m.group(1)
            vraie = table.get(cible[:2])
            if vraie is None or vraie == cible:
                return m.group(0)
            changes.append((cible, vraie))
            return f"]({vraie}.md{m.group(3) or ''})"

        nouveau = LIEN.sub(remplacer, texte)
        if changes:
            total += len(changes)
            print(f"  {fichier.name}")
            for avant, apres in dict.fromkeys(changes):
                print(f"      {avant}  ->  {apres}")
            if appliquer:
                fichier.write_text(nouveau, encoding="utf-8")
    return total


def main() -> None:
    analyseur = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    analyseur.add_argument("tunnel")
    analyseur.add_argument("--appliquer", action="store_true")
    analyseur.add_argument("--os")
    a = analyseur.parse_args()
    racine = chemins.dossier_os(a.os)
    dossier = chemins.dossier_tunnel(racine, a.tunnel)
    if not fiches_par_numero(dossier):
        chemins.sortir(f"aucune fiche numérotée dans {chemins.relatif(dossier, racine)}.")
    total = reparer(dossier, a.appliquer)
    if not total:
        print("  aucun lien à recaler")
    elif not a.appliquer:
        print(f"\n{total} lien(s) à recaler. Relance avec --appliquer pour écrire.")
    else:
        print(f"\n{total} lien(s) recalé(s).")


if __name__ == "__main__":
    main()
