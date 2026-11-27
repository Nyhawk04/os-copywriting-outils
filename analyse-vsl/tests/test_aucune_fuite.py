"""Rien de personnel ne doit rester dans ce dépôt, qui est public : ni nom de marque ou de personne, ni chemin d'un
Mac, ni clé, ni adresse email. Le test lit chaque fichier texte du dépôt (hors `.git`, `.venv`, `data/`)."""
import re
import unittest
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
# Les motifs sont écrits en morceaux : ce fichier ne doit pas se dénoncer lui-même.
INTERDITS = [
    "char" + "les", "copy" + r"\s?house", "copy" + "house", "ecom" + r"\s?university", r"\bsrv" + "1\\b", "fren" + "chy",
    r"/Users/(?!toi\b|marie\b)[A-Za-z]", r"\bntn_[A-Za-z0-9]{8,}", r"\bsecret_[A-Za-z0-9]{8,}", r"\bsk-[A-Za-z0-9-]{8,}",
    r"[\w.+-]+@[\w-]+\.[a-z]{2,}", "no" + "tion",
]
EXTENSIONS = {".py", ".js", ".mjs", ".sh", ".html", ".css", ".md", ".json", ".txt", ".svg", ""}
IGNORES = {".git", ".venv", "data", "__pycache__", "node_modules"}


def fichiers():
    for chemin in sorted(RACINE.rglob("*")):
        relatif = chemin.relative_to(RACINE)
        if not chemin.is_file() or IGNORES & set(relatif.parts) or chemin.suffix not in EXTENSIONS:
            continue
        if chemin.name in {"reglages.json", ".env", ".DS_Store", "icone.png"} or chemin == Path(__file__).resolve():
            continue
        yield chemin


class TestAucuneFuite(unittest.TestCase):
    def test_aucun_mot_ni_chemin_ni_cle_personnel(self):
        motifs = [re.compile(m, re.I) for m in INTERDITS]
        trouvees = []
        for chemin in fichiers():
            for i, ligne in enumerate(chemin.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                if any(m.search(ligne) for m in motifs):
                    trouvees.append(f"{chemin.relative_to(RACINE)}:{i}")
        self.assertEqual(trouvees, [], "du personnel est resté dans : " + ", ".join(trouvees[:20]))

    def test_le_dossier_data_et_les_reglages_ne_sont_pas_suivis(self):
        ignores = (RACINE / ".gitignore").read_text(encoding="utf-8")
        for ligne in ("data/", "reglages.json", ".env", ".venv/"):
            self.assertIn(ligne, ignores)


if __name__ == "__main__":
    unittest.main()
