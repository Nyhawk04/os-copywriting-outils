"""Test de la page d'attente du bouton « Ranger dans mon swipe » et du clic qui l'ouvre, dans un faux navigateur Node.

Deux scripts Node (`attente_swipe.js` pour `static/attente-swipe.html`, `bouton_swipe.js` pour le clic de
`static/app.js`) écrivent une ligne JSON par scénario ; ce test les lance et vérifie que chaque scénario attendu a
tourné et réussi. Sans `node` sur le Mac, le test saute : le reste de la suite ne dépend pas de lui.
"""
import json
import shutil
import subprocess
import unittest
from pathlib import Path

ICI = Path(__file__).resolve().parent
NODE = shutil.which("node")

PAGE_ATTENTE = {
    "fini : la fiche est rangée, son chemin est affiché, le suivi s'arrête",
    "en cours : attend, ne s'arrête pas",
    "état erreur : le détail est affiché, le suivi s'arrête",
    "un 500 passager, puis fini : la fin s'affiche",
    "une panne réseau passagère, puis fini : la fin s'affiche",
    "404 : le suivi s'arrête",
    "un 500 qui dure : le suivi réessaie sans s'arrêter",
    "aucun état : « Démarrage… »",
}

BOUTON = {
    "clic : l'onglet s'ouvre tout de suite sur about:blank, puis reçoit sa page après la réponse OK",
    "clic : le rangement est refusé, l'onglet vide est refermé et ne reçoit jamais de page",
    "clic : l'app est coupée, l'onglet vide est refermé",
    "clic : le navigateur bloque l'onglet, un toast le dit et le rangement part quand même",
}


def lancer(script):
    """Les lignes JSON qu'écrit un script Node, et sa sortie d'erreur."""
    fini = subprocess.run([NODE, str(ICI / script)], capture_output=True, text=True, timeout=60, cwd=str(ICI.parent))
    lignes = [json.loads(l) for l in fini.stdout.splitlines() if l.startswith("{")]
    return lignes, fini.stderr


@unittest.skipUnless(NODE, "node n'est pas installé : la page d'attente n'est pas essayée")
class TestPageDAttente(unittest.TestCase):
    def test_chaque_scenario_passe(self):
        lignes, erreur = lancer("attente_swipe.js")
        self.assertEqual(erreur, "")
        self.assertEqual({l["nom"] for l in lignes}, PAGE_ATTENTE)
        for l in lignes:
            with self.subTest(l["nom"]):
                self.assertTrue(l["ok"], l["detail"])


@unittest.skipUnless(NODE, "node n'est pas installé : le clic du bouton n'est pas essayé")
class TestClicDuBouton(unittest.TestCase):
    def test_chaque_scenario_passe(self):
        lignes, erreur = lancer("bouton_swipe.js")
        self.assertEqual(erreur, "")
        self.assertEqual({l["nom"] for l in lignes}, BOUTON)
        for l in lignes:
            with self.subTest(l["nom"]):
                self.assertTrue(l["ok"], l["detail"])


if __name__ == "__main__":
    unittest.main()
