"""Tests de ce que « Mes vidéos » montre pour la transcription d'une prise (static/transcription-prises.js), essayés sous
node : le bouton (« Transcrire », « Retranscrire »), la progression « environ N min » et le lien, en fonctions pures.

Le clic lui-même, dans une vraie liste, est essayé par `enregistreur_boutons.js` (tests/test_notes_front.py).
"""
import json
import shutil
import subprocess
import unittest
from pathlib import Path

ICI = Path(__file__).resolve().parent
NODE = shutil.which("node")

PURES = {
    "jamais transcrite : « Transcrire », actif, ni texte ni lien",
    "une ancienne prise sans `transcription` se comporte comme une prise jamais transcrite",
    "une autre transcription tourne : le bouton est désactivé, partout",
    "en cours : « Transcription… environ N min », N = ce qui reste de l'estimation, arrondi à la minute au-dessus",
    "en cours : le bouton est désactivé, il n'y a ni erreur ni lien",
    "en cours, estimation dépassée : on ne promet plus de minutes",
    "en cours, début ou estimation illisibles : « Transcription… » seul, sans chiffre inventé",
    "une horloge en retard sur le serveur ne donne jamais plus que l'estimation",
    "prête : « Retranscrire » et le lien « Voir la transcription »",
    "en erreur : « Transcrire » à nouveau, la raison du serveur, pas de lien",
    "en erreur sans raison écrite : une phrase par défaut qui dit de relancer",
    "pas de bouton pour une prise en cours d'enregistrement, ni pour une prise dont la vidéo est abîmée",
    "une prise interrompue mais réparée (sans erreur) se transcrit comme les autres",
    "unEnCours : vrai dès qu'une prise de la liste est en cours, faux sinon (liste vide, états finis)",
    "l'état d'une prise n'est jamais modifié par le calcul",
}


@unittest.skipUnless(NODE, "node n'est pas installé : la transcription des prises n'est pas essayée")
class TestDecisionsPures(unittest.TestCase):
    def test_chaque_scenario_passe(self):
        fini = subprocess.run([NODE, str(ICI / "transcription_pure.js")], capture_output=True, text=True, timeout=60,
                              cwd=str(ICI.parent))
        lignes = [json.loads(l) for l in fini.stdout.splitlines() if l.startswith("{")]
        self.assertEqual(fini.stderr, "")
        self.assertEqual({l["nom"] for l in lignes}, PURES)
        self.assertEqual(len(lignes), len(PURES))
        for l in lignes:
            with self.subTest(l["nom"]):
                self.assertTrue(l["ok"], l["detail"])


if __name__ == "__main__":
    unittest.main()
