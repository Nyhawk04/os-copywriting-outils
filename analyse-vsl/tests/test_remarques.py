"""La liste des analyses porte le texte des remarques (`remarques_texte`) : la recherche de la bibliothèque le parcourt.

Rien ici ne touche au vrai data/ : `P.DATA` est un dossier jetable, le serveur est local sur un port choisi par le système.
"""
import unittest

import pipeline as P
from tests import fixtures as F
from tests.test_app_enregistrements import ServeurEssai
from tests.test_swipe import IDENT


class TestRemarquesDeLaBibliotheque(ServeurEssai):
    def liste(self):
        code, liste = self.appeler("GET", "/api/analyses")
        self.assertEqual(code, 200)
        return {m["id"]: m for m in liste}

    def test_le_texte_des_remarques_est_dans_la_liste(self):
        self.assertEqual(self.liste()[IDENT]["remarques_texte"], F.notes_essai()["commentaires"][0]["texte"])

    def test_plusieurs_remarques_sont_jointes_par_un_retour_a_la_ligne_dans_l_ordre_du_fichier(self):
        notes = F.notes_essai()
        notes["commentaires"] = [{"id": "a", "t": 9, "texte": "premier écrit"}, {"id": "b", "t": 2, "texte": "second écrit"}]
        P.ecrire_json(P.dossier(IDENT) / "notes.json", notes)
        self.assertEqual(self.liste()[IDENT]["remarques_texte"], "premier écrit\nsecond écrit")

    def test_sans_remarque_ou_sans_liste_le_texte_est_vide(self):
        notes = F.notes_essai()
        notes["commentaires"] = []
        P.ecrire_json(P.dossier(IDENT) / "notes.json", notes)
        self.assertEqual(self.liste()[IDENT]["remarques_texte"], "")
        P.ecrire_json(P.dossier(IDENT) / "notes.json", {"surlignages": [], "objets": []})   # un ancien fichier : liste absente
        self.assertEqual(self.liste()[IDENT]["remarques_texte"], "")

    def test_le_texte_est_coupe_a_20_000_caracteres(self):
        notes = F.notes_essai()
        notes["commentaires"] = [{"id": "a", "t": 1, "texte": "x" * 15_000}, {"id": "b", "t": 2, "texte": "y" * 15_000}]
        P.ecrire_json(P.dossier(IDENT) / "notes.json", notes)
        texte = self.liste()[IDENT]["remarques_texte"]
        self.assertEqual(len(texte), 20_000)
        self.assertTrue(texte.startswith("x" * 15_000 + "\n" + "y"))

    def test_les_compteurs_et_le_reste_de_la_liste_ne_changent_pas(self):
        m = self.liste()[IDENT]
        self.assertEqual(m["compteurs"], {"commentaires": 1, "surlignages": 2, "objets": 3})
        self.assertEqual(m["titre"], F.meta_essai()["titre"])


if __name__ == "__main__":
    unittest.main()
