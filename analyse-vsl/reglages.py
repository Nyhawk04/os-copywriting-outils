"""Les réglages de chacun : `reglages.json` (ton prénom et le dossier de ton OS Copywriting). Ils restent sur ton Mac.
On les change dans l'app : page d'accueil, bouton « Réglages ».

    prenom   pour « Remarques de … » ; vide : « Mes remarques »
    os       le dossier de ton OS Copywriting (celui qui contient `swipe/`) ; vide : pas de fiche

Un chemin relatif part du dossier de `reglages.json`. Sans réglage, l'app marche : il manque seulement « Ranger dans mon swipe ».
"""
import json
import os
import re
from pathlib import Path

ICI = Path(__file__).resolve().parent
FICHIER = ICI / "reglages.json"
DEFAUTS = {"prenom": "", "os": ""}
ILLISIBLE = "Le fichier reglages.json est abîmé : ouvre Réglages (page d'accueil) et enregistre à nouveau."


def lire():
    """Les réglages, complétés par les valeurs par défaut. Un fichier abîmé lève : le prendre pour « aucun réglage »
    ferait croire que ton OS Copywriting n'est pas branché."""
    try:
        lus = json.loads(FICHIER.read_text(encoding="utf-8"))
    except FileNotFoundError:
        lus = {}
    except (OSError, ValueError):
        raise RuntimeError(ILLISIBLE)
    if not isinstance(lus, dict):
        raise RuntimeError(ILLISIBLE)
    return {**DEFAUTS, **{c: v.strip() for c, v in lus.items() if c in DEFAUTS and isinstance(v, str)}}


def ecrire(**champs):
    """Change les champs donnés, garde les autres, écrit d'un coup."""
    try:
        reglages = lire()
    except RuntimeError:   # abîmé : on repart des valeurs par défaut, c'est le bouton « Enregistrer » qui répare
        reglages = dict(DEFAUTS)
    reglages.update({c: v for c, v in champs.items() if c in DEFAUTS})
    tmp = FICHIER.with_name(FICHIER.name + ".tmp")
    tmp.write_text(json.dumps(reglages, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    tmp.replace(FICHIER)
    return reglages


def _chemin(texte):
    return Path(os.path.normpath(FICHIER.parent / Path(texte).expanduser()))


def dossier_os():
    """Le dossier de l'OS Copywriting, ou None quand il n'est pas réglé."""
    texte = lire()["os"]
    return _chemin(texte) if texte else None


# ---------------------------------------------------------------- les mots qui dépendent du prénom

def titre_remarques():
    prenom = lire()["prenom"]
    if not prenom:
        return "Mes remarques"
    return f"Remarques d'{prenom}" if re.match(r"[aeiouyhâàéèêëîïôöùûü]", prenom, re.I) else f"Remarques de {prenom}"
