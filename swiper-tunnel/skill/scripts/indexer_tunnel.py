#!/usr/bin/env python3
"""Réécrit `a-moi/swipe-tunnels/INDEX.md` : une ligne par fiche, pour tous tes tunnels.

    python3 indexer_tunnel.py [--os <dossier de l'OS>]

Pourquoi un script : l'INDEX est la porte d'entrée de tes tunnels (« sors-moi les emails de relance que j'ai en stock »),
donc une fiche sans sa ligne est une fiche perdue. Tenir trente lignes à la main pendant qu'on renumérote un tunnel
garantit l'oubli et la faute de frappe. Le fichier est ENTIÈREMENT régénéré depuis le début (frontmatter) de chaque fiche :
ne l'édite pas à la main.

Sont indexés : les fiches `NN-*.md` et `_carte.md` de chaque dossier de tunnel, et ses `templates/*.md`.
Les bruts (`bruts/`) ne le sont pas.
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path

import chemins

ENTETE = """# Mes tunnels swipés

> Fichier généré par `indexer_tunnel.py` : ne l'édite pas à la main, il est réécrit à chaque passage.
> Chaque ligne vient du début (frontmatter) de la fiche.

| Fiche | Tunnel | Type | Rôle | Mécanisme |
|---|---|---|---|---|
"""


def frontmatter(chemin: Path) -> dict:
    texte = chemin.read_text(encoding="utf-8")
    m = re.match(r"---\n(.*?)\n---\n", texte, re.S)
    if not m:
        return {}
    champs: dict = {}
    cle = None
    for ligne in m.group(1).split("\n"):
        if re.match(r"^[a-z-]+:", ligne):
            cle, _, valeur = ligne.partition(":")
            cle = cle.strip()
            champs[cle] = valeur.strip().lstrip(">-").strip()
        elif cle and ligne.startswith("  "):
            champs[cle] = (champs[cle] + " " + ligne.strip()).strip()
    return champs


def cellule(valeur: str) -> str:
    return valeur.replace("|", "/").replace("\n", " ").strip() or "[matière manquante]"


def fiches_du_tunnel(dossier: Path) -> list[Path]:
    fiches = sorted(p for p in dossier.glob("*.md") if re.match(r"(\d\d-.*|_carte)\.md$", p.name))
    return fiches + sorted((dossier / "templates").glob("*.md"))


def main() -> None:
    analyseur = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    analyseur.add_argument("--os", help="le dossier de ton OS Copywriting (sinon : celui où tu te trouves)")
    racine = chemins.dossier_os(analyseur.parse_args().os)
    base = chemins.dossier_swipe_tunnels(racine)
    if not base.is_dir():
        chemins.sortir(f"{chemins.relatif(base, racine)} n'existe pas encore : aucun tunnel n'a été rangé.")

    lignes, sans_frontmatter = [], []
    for tunnel in sorted(p for p in base.iterdir() if p.is_dir()):
        for fiche in fiches_du_tunnel(tunnel):
            f = frontmatter(fiche)
            if not f:
                sans_frontmatter.append(fiche)
                continue
            chemin = fiche.relative_to(base).as_posix()
            lignes.append(f"| `{chemin}` | {cellule(f.get('tunnel', tunnel.name))} | "
                          f"{cellule(f.get('type', ''))} | {cellule(f.get('role', f.get('role-tunnel', '')))} | "
                          f"{cellule(f.get('mecanisme', ''))} |")
    (base / "INDEX.md").write_text(ENTETE + "\n".join(lignes) + "\n", encoding="utf-8")
    print(f"  -> {chemins.relatif(base / 'INDEX.md', racine)} : {len(lignes)} ligne(s)")
    for fiche in sans_frontmatter:
        print(f"  Attention : {chemins.relatif(fiche, racine)} n'a pas de frontmatter, elle n'est pas dans l'INDEX.")


if __name__ == "__main__":
    main()
