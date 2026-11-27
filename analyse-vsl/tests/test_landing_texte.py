"""Tests du texte de la landing (landing.contenu) : l'ordre de lecture, les blocs, la troncature et les annotations."""
import contextlib
import copy
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pipeline as P

import landing as LA
from tests import fixtures as F


class TestOrdreDeLecture(unittest.TestCase):
    def test_le_texte_suit_l_ordre_de_lecture_pas_celui_du_fichier(self):
        c = LA.contenu(F.landing_essai(), {})
        self.assertEqual(c["texte"], F.texte_landing_essai())
        self.assertEqual(c["blocs"], F.texte_landing_essai().split("\n\n"))

    def test_deux_morceaux_sur_la_meme_ligne_visuelle_se_joignent_par_un_espace(self):
        c = LA.contenu(F.landing_essai(), {})
        # « change ta vie. » est à 1 px sous « Le programme en ligne qui » : même ligne, rangé par x et non par y
        self.assertIn("Le programme en ligne qui change ta vie.", c["texte"])

    def test_ligne_vide_quand_l_ecart_depasse_une_fois_et_demie_la_hauteur_de_ligne(self):
        donnees = F.landing_essai()
        # lignes de 16 px : à 24 px du début de la ligne d'avant (1,5 fois sa hauteur) on reste dans le paragraphe,
        # au-delà (25 px) un bloc nouveau commence
        donnees["textes"] = [
            {"page": 0, "x": 0, "y": 0, "l": 100, "h": 16, "texte": "a"},
            {"page": 0, "x": 0, "y": 24, "l": 100, "h": 16, "texte": "b"},
            {"page": 0, "x": 0, "y": 49, "l": 100, "h": 16, "texte": "c"},
        ]
        self.assertEqual(LA.contenu(donnees, {})["blocs"], ["a\nb", "c"])

    def test_un_changement_de_page_ouvre_un_bloc(self):
        donnees = F.landing_essai()
        donnees["textes"] = [{"page": 0, "x": 0, "y": 880, "l": 100, "h": 16, "texte": "fin de page"},
                             {"page": 1, "x": 0, "y": 0, "l": 100, "h": 16, "texte": "début de page"}]
        self.assertEqual(LA.contenu(donnees, {})["blocs"], ["fin de page", "début de page"])

    def test_une_ligne_vide_ou_sans_texte_est_ignoree(self):
        donnees = F.landing_essai()
        donnees["textes"] += [{"page": 0, "x": 0, "y": 300, "l": 1, "h": 16, "texte": "  "},
                              {"page": 0, "x": 0, "y": 320, "l": 1, "h": 16, "texte": None},
                              {"page": 0, "x": 0, "y": 340, "l": 1, "h": 16}, "pas une ligne", None]
        self.assertEqual(LA.contenu(donnees, {})["texte"], F.texte_landing_essai())

    def test_pas_de_landing_ni_de_texte_donne_none(self):
        for donnees in (None, {}, {"pages": [{"h": 900}], "textes": []}, {"textes": None}, {"textes": "x"}):
            self.assertIsNone(LA.contenu(donnees, {}), donnees)

    def test_l_entree_n_est_pas_modifiee(self):
        donnees, notes = F.landing_essai(), F.notes_landing_essai()
        avant = copy.deepcopy((donnees, notes))
        LA.contenu(donnees, notes)
        self.assertEqual((donnees, notes), avant)

    def test_les_champs_de_la_capture_sont_repris(self):
        c = LA.contenu(F.landing_essai(), {})
        self.assertEqual((c["url"], c["titre"], c["pages"], c["tronquee"]),
                         ("https://exemple.com/zone-de-genie", "Zone de génie", 2, False))
        donnees = F.landing_essai()
        donnees["tronquee"] = True
        self.assertTrue(LA.contenu(donnees, {})["tronquee"])


class TestTroncature(unittest.TestCase):
    def donnees(self, mots):
        """Une landing de `mots` mots, 10 par ligne, un bloc de 3 lignes puis un écart."""
        textes = []
        for i in range(mots // 10):
            y = i * 20 + (i // 3) * 40
            textes.append({"page": 0, "x": 0, "y": y, "l": 100, "h": 16,
                           "texte": " ".join(f"m{i * 10 + j}" for j in range(10))})
        return {"textes": textes, "pages": [{"h": 5000}]}

    def test_une_landing_courte_n_est_pas_coupee(self):
        c = LA.contenu(self.donnees(100), {})
        texte, coupe = LA.texte_tronque(c, 6000)
        self.assertEqual((texte, coupe), (c["texte"], False))

    def test_au_dela_de_la_limite_le_texte_est_coupe_au_mot_pres(self):
        c = LA.contenu(self.donnees(100), {})
        texte, coupe = LA.texte_tronque(c, 25)
        self.assertTrue(coupe)
        self.assertEqual(len(texte.split()), 25)
        self.assertTrue(texte.startswith("m0 m1 m2"))
        self.assertTrue(texte.endswith("m24"))
        self.assertIn("m0 m1 m2 m3 m4 m5 m6 m7 m8 m9\nm10", texte)   # les retours à la ligne d'avant la coupe restent

    def test_la_limite_par_defaut_est_de_6000_mots(self):
        c = LA.contenu(self.donnees(6100), {})
        texte, coupe = LA.texte_tronque(c)
        self.assertEqual((len(texte.split()), coupe), (6000, True))
        self.assertEqual(LA.MOTS_MAX, 6000)

    def test_pile_a_la_limite_n_est_pas_coupe(self):
        c = LA.contenu(self.donnees(60), {})
        self.assertEqual(LA.texte_tronque(c, 60)[1], False)
        self.assertEqual(LA.texte_tronque(c, 59)[1], True)


class TestAnnotations(unittest.TestCase):
    def annotations(self, notes=None):
        return LA.contenu(F.landing_essai(), F.notes_landing_essai() if notes is None else notes)["annotations"]

    def test_surlignages_notes_et_textes_dans_l_ordre_de_lecture(self):
        self.assertEqual(self.annotations(), [
            {"page": 1, "genre": "passage", "texte": "Promesse floue", "citation": "programme"},
            {"page": 1, "genre": "note", "texte": "Prix bas, à comparer à la VSL.", "citation": "Seulement 97 € une fois."},
            {"page": 2, "genre": "texte", "texte": "La garantie est tout en bas.", "citation": ""},
            {"page": 2, "genre": "passage", "texte": "", "citation": "remboursé 🔥"},
        ])

    def test_les_positions_sont_en_unites_utf16_comme_dans_le_navigateur(self):
        """« remboursé 🔥 » se termine après l'emoji, qui vaut 2 unités en JavaScript : un découpage naïf perdrait l'emoji."""
        passage = [a for a in self.annotations() if a["genre"] == "passage" and a["page"] == 2][0]
        self.assertEqual(passage["citation"], "remboursé 🔥")

    def test_les_remarques_du_transcript_ne_sont_pas_des_annotations_de_landing(self):
        self.assertEqual(self.annotations(F.notes_essai()), [])

    def test_un_dessin_ou_un_texte_vide_n_est_pas_une_annotation(self):
        notes = F.notes_landing_essai()
        notes["objets"] += [{"id": "o10", "type": "forme", "ancre": "lt1", "dy": 1, "texte": ""},
                            {"id": "o11", "type": "note", "ancre": "lt1", "dy": 2, "texte": "  \n "}]
        self.assertEqual(len(self.annotations(notes)), 4)

    def test_un_passage_en_plusieurs_morceaux_est_un_seul_passage(self):
        notes = {"commentaires": [], "objets": [], "surlignages": [
            {"id": "a", "groupe": "g", "cellule": "lt4:o", "debut": 0, "fin": 2, "note": ""},
            {"id": "b", "groupe": "g", "cellule": "lt5:o", "debut": 0, "fin": 7, "note": "Les deux ensemble"},
        ]}
        self.assertEqual(self.annotations(notes), [
            {"page": 1, "genre": "passage", "texte": "Les deux ensemble", "citation": "Le … Rejoins"}])

    def test_ancres_et_cellules_hors_de_la_landing_sont_ignorees(self):
        notes = {"commentaires": [], "surlignages": [{"id": "a", "cellule": "lt99:o", "debut": 0, "fin": 2, "note": "x"},
                                                      {"id": "b", "cellule": "p2:o", "debut": 0, "fin": 2, "note": "y"}],
                 "objets": [{"id": "c", "type": "note", "ancre": "lt99", "dy": 0, "texte": "z"},
                            {"id": "d", "type": "note", "ancre": "lp0", "dy": 0, "texte": "w"},
                            {"id": "e", "type": "note", "ancre": "p1", "dy": 0, "texte": "v"}]}
        self.assertEqual(self.annotations(notes), [])

    def test_sans_notes_aucune_annotation(self):
        self.assertEqual(self.annotations({}), [])


class TestLandingAbimee(unittest.TestCase):
    """Un landing.json ou des notes abîmés ne font jamais échouer le rangement : la partie landing se dégrade, le reste vit."""

    def notes_avec(self, debut, fin):
        notes = F.notes_landing_essai()
        s3 = next(s for s in notes["surlignages"] if s["id"] == "s3")
        s3["debut"], s3["fin"] = debut, fin
        return notes

    def test_des_positions_de_surlignage_abimees_ne_font_pas_planter_le_texte_de_la_page(self):
        for debut, fin in (("abc", 5), (None, None), (float("nan"), 3), (float("inf"), float("inf")), (True, 4), ([], {}),
                           (-5, 7), (10**400, 3)):
            with self.subTest(debut=debut, fin=fin):
                c = LA.contenu(F.landing_essai(), self.notes_avec(debut, fin))
                self.assertEqual(c["texte"], F.texte_landing_essai())    # la page, elle, est intacte
                self.assertTrue(any(a["genre"] == "passage" for a in c["annotations"]))

    def test_des_positions_correctes_donnent_toujours_la_meme_citation(self):
        c = LA.contenu(F.landing_essai(), self.notes_avec(3, 12))
        self.assertEqual(next(a for a in c["annotations"] if a["texte"] == "Promesse floue")["citation"], "programme")

    def test_des_pages_qui_ne_sont_pas_une_liste_ne_font_pas_planter(self):
        for pages in (5, "deux", {"h": 900}, None):
            with self.subTest(pages=pages):
                donnees = F.landing_essai()
                donnees["pages"] = pages
                c = LA.contenu(donnees, F.notes_landing_essai())
                self.assertEqual(c["pages"], 0)
                self.assertEqual(c["texte"], F.texte_landing_essai())


class TestContenuDe(unittest.TestCase):
    """`contenu_de(ident, notes)` : le contenu de la landing de l'analyse, ou rien et le problème (jamais une exception)."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        patch = mock.patch.object(P, "DATA", Path(tmp.name))
        patch.start()
        self.addCleanup(patch.stop)
        (P.dossier("essai") / "landing").mkdir(parents=True)
        P.ecrire_json(P.dossier("essai") / "landing" / "landing.json", F.landing_essai())

    def test_une_landing_lisible(self):
        contenu, probleme = LA.contenu_de("essai", F.notes_landing_essai())
        self.assertIsNone(probleme)
        self.assertEqual(contenu["texte"], F.texte_landing_essai())

    def test_pas_de_landing(self):
        self.assertEqual(LA.contenu_de("sans-landing", {}), (None, None))

    def test_un_defaut_inattendu_rend_le_probleme_et_le_met_au_journal(self):
        journal = io.StringIO()
        with mock.patch.object(LA, "contenu", side_effect=KeyError("texte")), contextlib.redirect_stderr(journal):
            contenu, probleme = LA.contenu_de("essai", {})
        self.assertIsNone(contenu)
        self.assertIsInstance(probleme, KeyError)
        self.assertIn("KeyError", journal.getvalue())


if __name__ == "__main__":
    unittest.main()
