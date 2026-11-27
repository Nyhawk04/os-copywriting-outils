"""Tests des décisions du confort de travail (static/confort.js), essayées sous node, et de la place de ce fichier dans
la version des membres.

Ce que seul un vrai navigateur sait (le piège du focus, Échap, l'Espace sur la vidéo, le défilement) est dans
`tests/essai_confort.mjs`, à part.
"""
import json
import shutil
import subprocess
import unittest
from pathlib import Path


ICI = Path(__file__).resolve().parent
NODE = shutil.which("node")

PURES = {
    "touche : la vidéo garde Espace et les flèches gauche et droite quand elle est la cible",
    "touche : sur la vidéo, C et les lettres des outils restent à la page",
    "touche : sur un autre élément, Espace et les flèches sont gérées par la page",
    "suivi : « Suivre » décoché ou la landing affichée, rien ne défile, même après un saut",
    "suivi : un saut défile même si la molette a bougé il y a une seconde (la pause n'y change rien)",
    "suivi : sans saut, la molette garde la main 4 s, puis la rend",
    "liste : un élément déjà visible ne fait pas défiler",
    "liste : un élément sous le bas défile vers le bas, un élément au-dessus défile vers le haut",
    "liste : un élément plus haut que la liste s'aligne sur son haut",
    "commentaire courant : le dernier dont le timecode est passé, aucun avant le premier",
    "commentaire courant : liste non triée, deux commentaires au même instant, liste vide",
    "Voir tout : seulement quand le texte dépasse de plus d'un pixel les 8 lignes visibles",
    "normaliser : sans accents ni majuscules, espaces compactés",
    "filtrer : titre, auteur, lien et texte des remarques, sans accent ni casse",
    "filtrer : plusieurs mots = tous doivent être là, dans n'importe quel champ",
    "filtrer : une recherche vide rend tout, un champ absent ou nul ne casse rien",
    "trier : récentes par date de création décroissante, stable à égalité",
    "trier : titre alphabétique sans tenir compte des accents ni de la casse, repli sur le lien",
    "trier : durée décroissante, une analyse sans durée à la fin",
    "trier : la liste d'origine n'est pas modifiée, un tri inconnu vaut « récentes »",
    "compteur : « 12 analyses » sans filtre, « 3 analyses sur 12 » avec, accordé au singulier",
    "mémoire : la recherche et le tri se relisent, un texte absent, illisible ou inconnu rend les valeurs par défaut",
    "Tab : à la fin on revient au début, Maj+Tab au début va à la fin",
    "Tab : au milieu la page laisse faire, la fenêtre elle-même ou le dehors entrent par le bon bout",
    "Tab : une fenêtre sans rien de focalisable garde le focus sur elle-même",
    "fond : un clic sur le fond ferme, pas un glisser parti de la carte ni un clic sur la carte",
}


@unittest.skipUnless(NODE, "node n'est pas installé : les décisions du confort ne sont pas essayées")
class TestDecisionsPures(unittest.TestCase):
    def test_chaque_scenario_passe(self):
        fini = subprocess.run([NODE, str(ICI / "confort_pur.js")], capture_output=True, text=True, timeout=60,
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
