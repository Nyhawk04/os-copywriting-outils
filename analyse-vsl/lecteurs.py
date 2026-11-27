"""Trouver la vidéo d'une page de vente dont yt-dlp ne connaît pas le lecteur.

VTurb (ConverteAI) charge `player.js` depuis scripts.converteai.net ; ce fichier donne l'adresse du flux
(`main.m3u8`), l'image d'affiche, et dit si la vidéo est protégée (`drm:!0`). yt-dlp télécharge ensuite ce flux.
"""
import html
import re
import urllib.request

NAVIGATEUR = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/141.0 Safari/537.36")
LIMITE = 10_000_000   # une page ou un lecteur plus lourd que 10 Mo n'est pas lu

VTURB = re.compile(r"(?:https?:)?//scripts\.converteai\.net/[\w-]+/(?:players|ab-test)/[\w-]+/(?:v\d+/)?player\.js")
FLUX = re.compile(r"https://[\w.-]+/[\w/-]+/main\.m3u8")
AFFICHE = re.compile(r'poster:"(https://[^"\s]+\.jpg)"')
TITRE = re.compile(r"<title[^>]*>(.*?)</title>", re.S | re.I)


def lire(url, referer=None):
    entetes = {"User-Agent": NAVIGATEUR, **({"Referer": referer} if referer else {})}
    with urllib.request.urlopen(urllib.request.Request(url, headers=entetes), timeout=30) as r:
        return r.read(LIMITE)


def trouver(page):
    """{flux, titre, affiche} de la première vidéo VTurb de la page, ou None s'il n'y en a pas."""
    try:
        source = html.unescape(lire(page).decode("utf-8", "replace")).replace("\\/", "/")
    except (OSError, ValueError):
        return None
    titre = TITRE.search(source)
    for adresse in dict.fromkeys(VTURB.findall(source)):
        adresse = "https:" + adresse if adresse.startswith("//") else adresse
        try:
            lecteur = lire(adresse, page).decode("utf-8", "replace").replace("\\/", "/")
        except (OSError, ValueError):
            continue
        flux = FLUX.search(lecteur)
        if not flux:
            continue
        if re.search(r"\bdrm:(?:!0|true)", lecteur):
            raise RuntimeError("la vidéo de cette page est protégée contre la copie (DRM) : l'app ne la télécharge pas")
        affiche = AFFICHE.search(lecteur)
        return {"flux": flux.group(0), "titre": " ".join(titre.group(1).split()) if titre else "",
                "affiche": affiche.group(1) if affiche else ""}
    return None
