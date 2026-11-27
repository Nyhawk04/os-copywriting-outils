"""Tests de mesures : les chiffres de la fiche (mots, rythme, parts de la VSL), calculés sans IA, jamais inventés."""
import copy
import unittest

import mesures as M
from tests import fixtures as F


class TestMesurer(unittest.TestCase):
    def mesurer(self, resume=None, transcript=None, duree=184.7):
        return M.mesurer(F.transcript_essai() if transcript is None else transcript,
                         F.resume_essai() if resume is None else resume, duree)

    def test_les_chiffres_de_la_fixture(self):
        m = self.mesurer()
        self.assertEqual(m["mots"], 92)                       # les mots de l'original, paragraphe par paragraphe
        self.assertEqual(m["duree"], 184.7)
        self.assertEqual(m["mots_par_minute"], 30)            # 92 mots / 3,08 min = 29,9, arrondi à l'unité
        self.assertEqual(m["avant_appel_action"], 97)         # l'appel à l'action est dit à 180 s sur 184,7 : 97,5 %
        self.assertEqual(m["avant_prix"], "-")                # le prix n'est pas dit (t = -1)
        self.assertEqual(m["avant_garantie"], "-")
        self.assertEqual(m["etapes"], [{"etape": "Accroche", "part": 6}, {"etape": "Preuve", "part": 7},
                                       {"etape": "Tension", "part": 2}])

    def test_un_fait_n_est_compte_que_s_il_est_date(self):
        resume = F.resume_essai()
        resume["faits"]["prix"] = {"valeur": "97 € une fois", "t": 92.35}      # pile la moitié
        resume["faits"]["garantie"] = {"valeur": "30 jours", "t": 0}            # t = 0 compte : la VSL commence par là
        m = self.mesurer(resume)
        self.assertEqual((m["avant_prix"], m["avant_garantie"]), (50, 0))

    def test_t_negatif_ou_valeur_non_dite_donnent_un_tiret(self):
        resume = F.resume_essai()
        resume["faits"]["prix"] = {"valeur": "97 € une fois", "t": -1}
        resume["faits"]["garantie"] = {"valeur": "non dit dans la VSL", "t": 40.0}   # incohérent : la valeur dit « non dit »
        m = self.mesurer(resume)
        self.assertEqual((m["avant_prix"], m["avant_garantie"]), ("-", "-"))

    def test_les_pourcentages_sont_arrondis_a_l_unite_vers_le_haut_a_la_moitie(self):
        resume = F.resume_essai()
        resume["faits"]["prix"] = {"valeur": "x", "t": 12.5}                    # 12,5 % de 100 s
        resume["faits"]["garantie"] = {"valeur": "x", "t": 12.4}                # 12,4 %
        m = self.mesurer(resume, duree=100)
        self.assertEqual((m["avant_prix"], m["avant_garantie"]), (13, 12))

    def test_sans_duree_aucun_pourcentage_ni_rythme(self):
        for duree in (None, 0, -3, "x"):
            with self.subTest(duree=duree):
                m = self.mesurer(duree=duree)
                self.assertEqual(m["duree"], "-")
                self.assertEqual((m["mots_par_minute"], m["avant_appel_action"]), ("-", "-"))
                self.assertEqual([e["part"] for e in m["etapes"]], ["-", "-", "-"])
                self.assertEqual(m["mots"], 92)                                 # le nombre de mots ne dépend pas de la durée

    def test_un_instant_hors_de_la_duree_n_est_pas_un_pourcentage(self):
        resume = F.resume_essai()
        resume["faits"]["prix"] = {"valeur": "x", "t": 250.0}
        m = self.mesurer(resume)
        self.assertEqual(m["avant_prix"], "-")

    def test_etapes_abimees_ou_absentes(self):
        resume = F.resume_essai()
        resume["structure"] = [{"debut": 0, "fin": 50, "etape": "Début", "resume": ""},
                               {"debut": "a", "fin": 10, "etape": "Sans début", "resume": ""},
                               {"debut": 60, "fin": 40, "etape": "À l'envers", "resume": ""},
                               "pas une étape", None]
        m = self.mesurer(resume, duree=100)
        self.assertEqual(m["etapes"], [{"etape": "Début", "part": 50}, {"etape": "Sans début", "part": "-"},
                                       {"etape": "À l'envers", "part": "-"}])
        for structure in (None, "x", []):
            self.assertEqual(self.mesurer({**F.resume_essai(), "structure": structure})["etapes"], [])
        sans = {k: v for k, v in F.resume_essai().items() if k != "structure"}
        self.assertEqual(self.mesurer(sans)["etapes"], [])

    def test_resume_sans_faits_ni_transcript(self):
        m = M.mesurer({}, {}, 120)
        self.assertEqual(m, {"mots": 0, "duree": 120, "mots_par_minute": 0, "avant_appel_action": "-",
                             "avant_prix": "-", "avant_garantie": "-", "etapes": []})
        m = M.mesurer({"paragraphes": [{"id": "p1"}, {"id": "p2", "texte": None}]}, {"faits": None}, None)
        self.assertEqual((m["mots"], m["avant_appel_action"]), (0, "-"))

    def test_l_entree_n_est_pas_modifiee(self):
        t, r = F.transcript_essai(), F.resume_essai()
        avant = copy.deepcopy((t, r))
        M.mesurer(t, r, 184.7)
        self.assertEqual((t, r), avant)


if __name__ == "__main__":
    unittest.main()
