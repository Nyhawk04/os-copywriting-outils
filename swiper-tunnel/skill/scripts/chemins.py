"""Où ranger : le dossier de ton OS Copywriting, puis `a-moi/swipe-tunnels/<tunnel>/`.

Tout ce que /swiper-tunnel produit va dans `a-moi/swipe-tunnels/` : ce dossier est le tien, les mises à jour de l'OS n'y
touchent jamais. Le dossier `swipe/` de l'OS, lui, est géré par ses mises à jour : on n'y écrit rien.

Quel OS ? Dans l'ordre : l'option `--os`, la variable d'environnement OS_COPYWRITING, puis le dossier où tu te trouves
(ou l'un de ses parents) s'il contient un dossier `swipe/`.
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

VARIABLE = "OS_COPYWRITING"
SOUS_DOSSIER = Path("a-moi") / "swipe-tunnels"
SLUG = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
NOM = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


def sortir(message: str) -> None:
    print(f"Erreur : {message}", file=sys.stderr)
    sys.exit(1)


def _est_un_os(dossier: Path) -> bool:
    return (dossier / "swipe").is_dir()


def dossier_os(explicite: str | None = None) -> Path:
    """Le dossier de l'OS Copywriting. Sort avec un message clair s'il n'est pas trouvé."""
    if explicite or os.environ.get(VARIABLE):
        voulu = Path(explicite or os.environ[VARIABLE]).expanduser()
        if not voulu.is_absolute():
            voulu = Path.cwd() / voulu
        if not _est_un_os(voulu):
            sortir(f"{voulu} n'est pas un OS Copywriting (il n'a pas de dossier `swipe/`). "
                   "Donne le dossier qui contient `swipe/`, `regles/` et `CLAUDE.md`.")
        return voulu.resolve()
    courant = Path.cwd().resolve()
    for dossier in (courant, *courant.parents):
        if _est_un_os(dossier):
            return dossier
    sortir("je ne trouve pas ton OS Copywriting. Ouvre Claude Code dans son dossier (celui qui contient `swipe/`), "
           f"ou ajoute --os <ce dossier>, ou définis la variable {VARIABLE}.")


def verifier_slug(slug: str) -> str:
    """Le nom d'un tunnel : minuscules, chiffres et tirets (ex. `marque-nom-du-tunnel-2026`). Sert de nom de dossier."""
    if not SLUG.match(slug or ""):
        sortir(f"« {slug} » n'est pas un nom de tunnel valable : des minuscules, des chiffres et des tirets, "
               "par exemple `marque-nom-du-tunnel-2026`.")
    return slug


def verifier_nom(nom: str) -> str:
    """Le nom d'un fichier brut (ex. `2026-11-27-page-offre`) : lettres, chiffres, point, tiret, tiret bas."""
    if not NOM.match(nom or ""):
        sortir(f"« {nom} » n'est pas un nom de fichier valable : des lettres, des chiffres, des points et des tirets, "
               "par exemple `2026-11-27-page-offre`.")
    return nom


def dossier_swipe_tunnels(os_copywriting: Path) -> Path:
    return os_copywriting / SOUS_DOSSIER


def dossier_tunnel(os_copywriting: Path, slug: str) -> Path:
    return dossier_swipe_tunnels(os_copywriting) / verifier_slug(slug)


def dossier_bruts(os_copywriting: Path, slug: str, genre: str) -> Path:
    """Le dossier des bruts d'un genre (`pages`, `videos`, `emails`, `formulaires`). Il est créé s'il manque."""
    dossier = dossier_tunnel(os_copywriting, slug) / "bruts" / genre
    dossier.mkdir(parents=True, exist_ok=True)
    return dossier


def relatif(chemin: Path, os_copywriting: Path) -> str:
    """Le chemin à montrer à l'utilisateur : depuis son dossier OS."""
    try:
        return str(chemin.relative_to(os_copywriting))
    except ValueError:
        return str(chemin)
