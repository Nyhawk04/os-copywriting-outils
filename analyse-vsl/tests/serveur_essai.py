#!/usr/bin/env python3
"""Sert l'app sur un port donné, avec un dossier de données donné : le serveur des essais navigateur.

    python3 tests/serveur_essai.py <port> <dossier_data>

C'est l'app telle quelle (`app.main`), mais son `data/` est remplacé par `<dossier_data>`. Il refuse le port 8777 et
le vrai `data/` : un essai ne touche jamais à l'app de Marie ni à ses analyses.

Un essai peut ralentir la réponse de `finir` (le cas d'une longue prise) : un fichier `finir-lent`, posé à côté du
dossier de données et qui contient un nombre de secondes, retient cette réponse ce temps-là, APRÈS que la prise est
finie et que le verrou est rendu. Sans ce fichier, rien ne change.
"""
import sys
import time
from pathlib import Path

ICI = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ICI))

import app  # noqa: E402
import enregistrements as EN  # noqa: E402
import pipeline as P  # noqa: E402
import reglages as R  # noqa: E402


def _finir_lent(vrai_finir):
    def finir(*args, **kwargs):
        video = vrai_finir(*args, **kwargs)
        try:
            delai = float((P.DATA.parent / "finir-lent").read_text())
        except (OSError, ValueError):
            delai = 0
        if delai > 0:
            time.sleep(delai)
        return video
    return finir


def main():
    if len(sys.argv) != 3 or not sys.argv[1].isdigit():
        sys.exit("Usage : python3 tests/serveur_essai.py <port> <dossier_data>")
    port, data = int(sys.argv[1]), Path(sys.argv[2]).resolve()
    if port == app.PORT:
        sys.exit(f"Le port {app.PORT} est celui de l'app de Marie : choisis-en un autre.")
    if data == (ICI / "data").resolve():
        sys.exit("Ce dossier est le vrai data/ : donne un dossier temporaire.")
    data.mkdir(parents=True, exist_ok=True)
    P.DATA = data
    R.FICHIER = data.parent / "reglages.json"   # pas les réglages du Mac
    EN.finir = _finir_lent(EN.finir)
    sys.argv = ["app.py", "--port", str(port)]
    app.main()


if __name__ == "__main__":
    main()
