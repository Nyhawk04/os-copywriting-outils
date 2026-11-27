#!/usr/bin/env python3
"""Capture une page du tunnel comme on la VOIT, et la range dans ton OS Copywriting.

    python3 capturer_page.py <url> <tunnel> <nom> [--os <dossier de l'OS>] [--ecraser]

    <tunnel>  le nom du tunnel (minuscules et tirets), ex. marque-nom-du-tunnel-2026
    <nom>     le nom de la capture, ex. 2026-11-27-page-offre

Pourquoi une capture et pas un simple « Enregistrer en PDF » : les pages de vente ont des vidéos, des animations et des blocs
qui n'apparaissent qu'au défilement. L'impression d'un navigateur les rend en blanc. Ici, Google Chrome ouvre la page SANS
fenêtre (il ne gêne pas ton travail), la fait défiler pour charger tout ce qui est paresseux, montre ce que la page garde
caché (offre révélée plus bas, questions repliées), écarte bandeaux de cookies et bulles de chat, puis la photographie en
tranches.

Trois formes sont rangées, parce qu'elles ne servent pas à la même chose :
  - `<nom>.pdf` : la page comme un document, pour la lire ;
  - `<nom>/1.jpg, 2.jpg…` : les tranches, pour citer un bloc précis ;
  - `<nom>.txt` : le texte dans l'ordre de lecture, pour chercher un mot et vérifier les citations.

Elles vont dans `a-moi/swipe-tunnels/<tunnel>/bruts/pages/`.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

import chemins

ICI = Path(__file__).resolve().parent
SCRIPT_NODE = ICI / "capturer_chrome.mjs"
DELAI_MAX = 175   # secondes : le script node s'arrête seul à 150 s ; au-delà, on le tue
LARGEUR_PDF = 595.28   # la largeur d'une page A4, en points


# ---------------------------------------------------------------- le PDF, sans aucune bibliothèque

def dimensions_jpeg(donnees: bytes) -> tuple[int, int, int]:
    """(largeur, hauteur, nombre de composantes de couleur) d'un JPEG, lus dans son en-tête."""
    i = 2
    while i + 4 <= len(donnees):
        if donnees[i] != 0xFF:
            i += 1
            continue
        marqueur = donnees[i + 1]
        if marqueur == 0xFF:
            i += 1
        elif marqueur in (0x01, 0xD8) or 0xD0 <= marqueur <= 0xD7:
            i += 2
        elif marqueur in (0xC0, 0xC1, 0xC2):
            hauteur = int.from_bytes(donnees[i + 5:i + 7], "big")
            largeur = int.from_bytes(donnees[i + 7:i + 9], "big")
            return largeur, hauteur, donnees[i + 9]
        else:
            i += 2 + int.from_bytes(donnees[i + 2:i + 4], "big")
    raise ValueError("ce fichier n'est pas un JPEG lisible")


def ecrire_pdf(jpegs: list[Path], sortie: Path) -> int:
    """Un PDF dont chaque page est l'une des images, à la suite. Rend le nombre de pages."""
    corps: list[bytes] = []   # corps[n - 1] est l'objet numéro n

    def objet(contenu: bytes) -> int:
        corps.append(contenu)
        return len(corps)

    objet(b"<< /Type /Catalog /Pages 2 0 R >>")
    objet(b"")   # les pages, remplies à la fin
    pages = []
    for jpeg in jpegs:
        donnees = jpeg.read_bytes()
        largeur, hauteur, composantes = dimensions_jpeg(donnees)
        w, h = LARGEUR_PDF, round(LARGEUR_PDF * hauteur / largeur, 2)
        n = len(corps) + 1
        espace = b"/DeviceGray" if composantes == 1 else b"/DeviceRGB"
        pages.append(n)
        objet(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {w} {h}] /Contents {n + 1} 0 R "
              f"/Resources << /XObject << /Im0 {n + 2} 0 R >> >> >>".encode())
        flux = f"q {w} 0 0 {h} 0 0 cm /Im0 Do Q".encode()
        objet(b"<< /Length %d >>\nstream\n" % len(flux) + flux + b"\nendstream")
        objet(b"<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace %s /BitsPerComponent 8 "
              b"/Filter /DCTDecode /Length %d >>\nstream\n" % (largeur, hauteur, espace, len(donnees))
              + donnees + b"\nendstream")
    corps[1] = ("<< /Type /Pages /Kids [%s] /Count %d >>" % (" ".join(f"{n} 0 R" for n in pages), len(pages))).encode()

    sortie_octets = bytearray(b"%PDF-1.4\n")
    decalages = []
    for numero, contenu in enumerate(corps, 1):
        decalages.append(len(sortie_octets))
        sortie_octets += b"%d 0 obj\n" % numero + contenu + b"\nendobj\n"
    debut_xref = len(sortie_octets)
    sortie_octets += b"xref\n0 %d\n0000000000 65535 f \n" % (len(corps) + 1)
    for decalage in decalages:
        sortie_octets += b"%010d 00000 n \n" % decalage
    sortie_octets += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(corps) + 1, debut_xref)
    sortie.write_bytes(bytes(sortie_octets))
    return len(pages)


# ---------------------------------------------------------------- le texte

def texte_de(donnees: dict) -> str:
    """Les lignes de texte de la page dans l'ordre de lecture, un saut de ligne vide entre deux blocs."""
    lignes: list[str] = []
    precedent = None
    for t in donnees.get("textes", []):
        if precedent is not None and t["page"] == precedent["page"]:
            ecart = t["y"] - (precedent["y"] + precedent["h"])
            if ecart > 0.6 * max(t["h"], precedent["h"]):
                lignes.append("")
        lignes.append(t["texte"])
        precedent = t
    return "\n".join(lignes)


# ---------------------------------------------------------------- Chrome

def trouver_node() -> str:
    """node 22 ou plus (la capture a besoin de WebSocket, que node 20 n'a pas d'office)."""
    for chemin in (shutil.which("node"), "/opt/homebrew/bin/node", "/usr/local/bin/node"):
        if not chemin or not Path(chemin).exists():
            continue
        fini = subprocess.run([chemin, "-p", "process.versions.node.split('.')[0]"], capture_output=True, text=True, timeout=20)
        if fini.returncode == 0 and fini.stdout.strip().isdigit() and int(fini.stdout) >= 22:
            return chemin
    chemins.sortir("il me faut node en version 22 ou plus pour piloter Chrome. Dans le Terminal : brew install node")


def photographier(url: str, dossier: Path) -> dict:
    node = trouver_node()
    try:
        fini = subprocess.run([node, str(SCRIPT_NODE), url, str(dossier)], capture_output=True, text=True, timeout=DELAI_MAX)
    except subprocess.TimeoutExpired:
        chemins.sortir(f"Chrome n'a pas rendu la main en {DELAI_MAX} s : capture abandonnée.")
    if fini.returncode != 0:
        chemins.sortir(f"capture échouée : {fini.stderr.strip()[:300] or 'raison inconnue'}")
    fichier = dossier / "page.json"
    if not fichier.is_file():
        chemins.sortir("Chrome a répondu sans rien écrire : capture abandonnée.")
    return json.loads(fichier.read_text(encoding="utf-8"))


def main() -> None:
    analyseur = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    analyseur.add_argument("url")
    analyseur.add_argument("tunnel", help="le nom du tunnel, ex. marque-nom-du-tunnel-2026")
    analyseur.add_argument("nom", help="le nom de la capture, ex. 2026-11-27-page-offre")
    analyseur.add_argument("--os", help="le dossier de ton OS Copywriting (sinon : celui où tu te trouves)")
    analyseur.add_argument("--ecraser", action="store_true", help="remplace une capture du même nom")
    arguments = analyseur.parse_args()

    if not arguments.url.startswith(("http://", "https://")):
        chemins.sortir("l'adresse doit commencer par http:// ou https://")
    chemins.verifier_slug(arguments.tunnel)
    chemins.verifier_nom(arguments.nom)
    racine = chemins.dossier_os(arguments.os)
    sortie = chemins.dossier_bruts(racine, arguments.tunnel, "pages")
    pdf, txt, tranches = sortie / f"{arguments.nom}.pdf", sortie / f"{arguments.nom}.txt", sortie / arguments.nom
    if txt.exists() and not arguments.ecraser:
        chemins.sortir(f"{chemins.relatif(txt, racine)} existe déjà : un brut se conserve. "
                       "Change le nom, ou ajoute --ecraser pour le remplacer.")

    with tempfile.TemporaryDirectory(prefix="swiper-tunnel-") as tmp:
        provisoire = Path(tmp) / "capture"
        donnees = photographier(arguments.url, provisoire)
        jpegs = sorted(provisoire.glob("[0-9]*.jpg"), key=lambda p: int(p.stem))
        if not jpegs:
            chemins.sortir("aucune image capturée, rien à ranger.")   # une ligne de succès sous un compteur à zéro ment
        if tranches.exists():
            shutil.rmtree(tranches)
        tranches.mkdir()
        rangees = []
        for jpeg in jpegs:
            cible = tranches / jpeg.name
            shutil.copy2(jpeg, cible)
            rangees.append(cible)
        nb_pages = ecrire_pdf(rangees, pdf)

    entete = [f"Page : {donnees.get('titre') or '[sans titre]'}", f"Adresse : {donnees['url']}",
              f"Capturée le : {date.today().isoformat()}", ""]
    txt.write_text("\n".join(entete) + texte_de(donnees) + "\n", encoding="utf-8")

    # Une ligne de succès se lit comme un feu vert : on regarde le disque avant de l'écrire.
    for chemin in (pdf, txt, *rangees):
        if not chemin.is_file() or chemin.stat().st_size == 0:
            chemins.sortir(f"{chemins.relatif(chemin, racine)} n'a pas été écrit correctement.")
    mots = len(txt.read_text(encoding="utf-8").split())
    print(f"  page de {sum(p['h'] for p in donnees['pages'])} px, {len(rangees)} tranche(s)")
    print(f"  -> {chemins.relatif(pdf, racine)} ({nb_pages} pages)")
    print(f"  -> {chemins.relatif(tranches, racine)}/ ({len(rangees)} images)")
    print(f"  -> {chemins.relatif(txt, racine)} ({mots} mots)")
    if donnees.get("tronquee"):
        print("  Attention : la page est très longue, la capture s'arrête avant sa fin.")
        sys.exit(3)
    if mots < 30:
        print("  Attention : très peu de texte relevé. La page est peut-être faite d'images, ou protégée : "
              "regarde les images avant de l'utiliser.")
        sys.exit(3)


if __name__ == "__main__":
    main()
