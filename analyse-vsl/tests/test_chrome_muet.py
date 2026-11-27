"""Tout lancement de Chrome du dossier passe `--mute-audio`.

Pourquoi : le faux micro des essais (`--use-fake-device-for-media-stream`) produit un bip, et un Chrome sans fenêtre
l'envoie quand même aux haut-parleurs du Mac. Une landing qui lance une vidéo en lecture automatique jouerait aussi
son son chez le membre pendant la capture. `--mute-audio` coupe la sortie vers les haut-parleurs ; la capture de
l'onglet et le faux micro continuent de marcher.

Ce test LIT les fichiers et ne lance rien : aucun Chrome, aucun son.
"""
import os
import re
import unittest
from pathlib import Path

ICI = Path(__file__).resolve().parent.parent
LANCEMENT = "--headless=new"          # la marque d'un lancement de Chrome sans fenêtre, dans tous nos fichiers
MUET = "--mute-audio"

# Les fichiers qui lancent Chrome aujourd'hui : s'ils changent de nom ou perdent leur lancement, le test le dit
# (sinon un renommage ferait passer le contrôle sans rien contrôler).
ATTENDUS = (
    "pipeline.py",                       # l'impression du PDF de la fiche
    "capturer_landing.mjs",              # la capture de la page de vente
    "tests/essai_enregistreur.mjs",
    "tests/essai_confort.mjs",
    "tests/essai_landing.mjs",
)
IGNORES = {".venv", "node_modules", "data", "__pycache__", ".git"}
SUFFIXES = {".py", ".mjs", ".js", ".sh", ".command"}


def lancements_sans_muet(texte):
    """Les numéros de ligne des lancements de Chrome dont la liste d'arguments n'a pas `--mute-audio`.

    Un lancement est la liste (entre crochets) qui contient `--headless=new` : on remonte à son `[` ouvrant, on
    descend à son `]` fermant, et on cherche le drapeau dedans. Une liste qu'on ne sait pas délimiter est comptée
    en défaut : mieux vaut un test rouge qu'un contrôle qui ne contrôle rien."""
    manques = []
    for m in re.finditer(re.escape(LANCEMENT), texte):
        debut, profondeur = None, 0
        for i in range(m.start() - 1, -1, -1):
            if texte[i] == "]":
                profondeur += 1
            elif texte[i] == "[":
                if profondeur == 0:
                    debut = i
                    break
                profondeur -= 1
        fin, profondeur = None, 0
        for i in range(m.end(), len(texte)):
            if texte[i] == "[":
                profondeur += 1
            elif texte[i] == "]":
                if profondeur == 0:
                    fin = i
                    break
                profondeur -= 1
        liste = texte[debut:fin] if debut is not None and fin is not None else None
        if liste is None or MUET not in liste:
            manques.append(texte.count("\n", 0, m.start()) + 1)
    return manques


def fichiers_qui_lancent_chrome():
    """Tous les fichiers du dossier qui contiennent un lancement (sauf ce test, qui en parle)."""
    trouves = []
    for dossier, sous_dossiers, noms in os.walk(ICI):
        sous_dossiers[:] = sorted(d for d in sous_dossiers if d not in IGNORES)    # on ne descend pas dans .venv ni data
        for nom in sorted(noms):
            chemin = Path(dossier) / nom
            if chemin.suffix not in SUFFIXES or chemin.resolve() == Path(__file__).resolve():
                continue
            if LANCEMENT in chemin.read_text(encoding="utf-8", errors="replace"):
                trouves.append(chemin.relative_to(ICI).as_posix())
    return sorted(trouves)


class TestLeControle(unittest.TestCase):
    """Le détecteur lui-même, sur des textes écrits ici : un détecteur qui ne voit rien serait un feu vert menteur."""

    def test_un_lancement_sans_le_drapeau_est_signale(self):
        texte = 'const args = ["--headless=new", "--remote-debugging-port=0",\n  "--window-size=1400,900"];\n'
        self.assertEqual(lancements_sans_muet(texte), [1])

    def test_un_lancement_avec_le_drapeau_passe_meme_sur_plusieurs_lignes(self):
        texte = 'spawn(C, ["--headless=new", `--user-data-dir=${p}`,\n  "--hide-scrollbars", "--mute-audio", "about:blank"]);\n'
        self.assertEqual(lancements_sans_muet(texte), [])

    def test_le_drapeau_d_un_autre_lancement_ne_couvre_pas_celui_ci(self):
        texte = ('a = ["--headless=new", "--mute-audio"]\n'
                 'b = ["--headless=new", "--no-first-run"]\n')
        self.assertEqual(lancements_sans_muet(texte), [2])

    def test_le_drapeau_apres_la_liste_ne_compte_pas(self):
        texte = 'a = ["--headless=new", "--no-first-run"]\nb = ["--mute-audio"]\n'
        self.assertEqual(lancements_sans_muet(texte), [1])

    def test_une_liste_imbriquee_ne_coupe_pas_la_recherche(self):
        texte = 'c = [chrome, "--headless=new", *autres[0:2], "--mute-audio", url]\n'
        self.assertEqual(lancements_sans_muet(texte), [])

    def test_une_liste_introuvable_est_comptee_en_defaut(self):
        self.assertEqual(lancements_sans_muet('lancer("--headless=new")\n'), [1])


class TestLesFichiersDuDossier(unittest.TestCase):
    def test_les_fichiers_attendus_lancent_toujours_chrome(self):
        trouves = fichiers_qui_lancent_chrome()
        for attendu in ATTENDUS:
            with self.subTest(attendu):
                self.assertIn(attendu, trouves, f"{attendu} ne lance plus Chrome (ou a changé de nom) : mets ATTENDUS à jour")

    def test_aucun_lancement_de_chrome_n_est_sonore(self):
        for relatif in fichiers_qui_lancent_chrome():
            with self.subTest(relatif):
                texte = (ICI / relatif).read_text(encoding="utf-8")
                self.assertEqual(lancements_sans_muet(texte), [],
                                 f"{relatif} : un lancement de Chrome n'a pas {MUET} (lignes ci-contre) : "
                                 "le faux micro bipe dans les haut-parleurs")


if __name__ == "__main__":
    unittest.main()
