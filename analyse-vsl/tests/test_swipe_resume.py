"""Tests de swipe_resume : les remarques de Marie, l'empreinte du cache et le contrôle des formules."""
import copy
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import landing as LA
import pipeline as P
import swipe_os as Q
import swipe_resume as S
from tests import fixtures as F


class TestRemarques(unittest.TestCase):
    def test_remarques_tri_et_genres(self):
        rem = S.remarques(F.transcript_essai(), F.notes_essai())
        self.assertEqual([(r["t"], r["genre"]) for r in rem],
                         [(0.0, "note"), (12.0, "passage"), (50, "commentaire")])
        note, passage, commentaire = rem
        self.assertEqual(note["texte"], "Ouverture par la mort : choc immédiat.")
        # le texte du passage est la note du 2e morceau, le seul à en porter une
        self.assertEqual(passage["texte"], "Preuve concrète : l'empreinte digitale.")
        self.assertEqual(passage["citation"], "no one had the same fingerprint as you. … It's one of a kind.")
        self.assertEqual(commentaire["texte"], "Le prix arrive ici, après toute la preuve.")
        for r in rem:
            self.assertEqual(set(r), {"t", "genre", "texte", "citation"})

    def test_remarques_ignore_dessins_et_textes_vides(self):
        notes = F.notes_essai()
        notes["objets"] += [
            {"id": "o4", "type": "forme", "ancre": "p3", "dy": 1, "texte": ""},
            {"id": "o5", "type": "trait", "ancre": "p1", "dy": 2, "texte": "texte d'un dessin"},
            {"id": "o6", "type": "note", "ancre": "p2", "dy": 3, "texte": " \n "},
        ]
        rem = S.remarques(F.transcript_essai(), notes)
        # la fixture contient déjà un trait et un texte vide : il reste seulement les 3 vraies remarques
        self.assertEqual([r["genre"] for r in rem], ["note", "passage", "commentaire"])

    def test_remarques_morceaux_tries_et_notes_de_la_traduction(self):
        t = F.transcript_essai()
        notes = F.notes_essai()
        notes["surlignages"].reverse()  # l'ordre de stockage ne compte pas
        passage = [r for r in S.remarques(t, notes) if r["genre"] == "passage"][0]
        self.assertEqual(passage["citation"], "no one had the same fingerprint as you. … It's one of a kind.")
        # un surlignage seul (sans groupe) sur la traduction de p3 : t = début de p3
        tr = t["paragraphes"][2]["traduction"]
        notes["surlignages"].append({"id": "s9", "cellule": "p3:t", "debut": 0, "fin": 11,
                                     "couleur": "jaune", "style": "souligne", "note": "Le doute"})
        rem = S.remarques(t, notes)
        p3 = [r for r in rem if r["t"] == 30.0]
        self.assertEqual(p3, [{"t": 30.0, "genre": "passage", "texte": "Le doute", "citation": tr[0:11]}])

    def test_remarques_ordre_des_genres_a_t_egal(self):
        t = F.transcript_essai()
        notes = {
            "commentaires": [{"id": "c1", "t": 12.0, "texte": "commentaire"}],
            "surlignages": [{"id": "s1", "groupe": "g1", "cellule": "p2:o", "debut": 0, "fin": 6,
                             "couleur": "jaune", "style": "surligne", "note": "passage"}],
            "objets": [
                {"id": "o2", "type": "texte", "ancre": "p2", "dy": 5, "texte": "texte"},
                {"id": "o1", "type": "note", "ancre": "p2", "dy": 9, "texte": "note"},
            ],
        }
        rem = S.remarques(t, notes)
        self.assertEqual([r["genre"] for r in rem], ["commentaire", "passage", "note", "texte"])

    def test_remarques_notes_vides(self):
        self.assertEqual(S.remarques(F.transcript_essai(), {"commentaires": [], "surlignages": [], "objets": []}), [])
        self.assertEqual(S.remarques(F.transcript_essai(), {}), [])

    def test_remarques_ignore_commentaires_vides(self):
        notes = F.notes_essai()
        base = S.remarques(F.transcript_essai(), notes)
        notes["commentaires"] += [{"id": "c2", "t": 5, "texte": ""},
                                  {"id": "c3", "t": 6, "texte": "  \n "},
                                  {"id": "c4", "t": 7}]
        self.assertEqual(S.remarques(F.transcript_essai(), notes), base)
        # un commentaire vide ne change pas l'empreinte : le résumé n'est pas refait pour rien
        self.assertEqual(S.empreinte(F.transcript_essai(), notes), S.empreinte(F.transcript_essai(), F.notes_essai()))


class TestEmpreinte(unittest.TestCase):
    def test_empreinte_stable_et_sensible(self):
        t, n = F.transcript_essai(), F.notes_essai()
        base = S.empreinte(t, n)
        self.assertEqual(base, S.empreinte(F.transcript_essai(), F.notes_essai()))
        self.assertRegex(base, r"^[0-9a-f]{64}$")

        # un dessin ajouté ne la change pas
        avec_trait = copy.deepcopy(n)
        avec_trait["objets"].append({"id": "o9", "type": "trait", "ancre": "p1", "dy": 7, "texte": ""})
        self.assertEqual(base, S.empreinte(t, avec_trait))

        # une note de commentaire modifiée la change
        modif = copy.deepcopy(n)
        modif["commentaires"][0]["texte"] += " (modifié)"
        self.assertNotEqual(base, S.empreinte(t, modif))

    def test_empreinte_suit_le_transcript_et_la_version(self):
        t, n = F.transcript_essai(), F.notes_essai()
        base = S.empreinte(t, n)
        autre = copy.deepcopy(t)
        autre["paragraphes"][1]["traduction"] += " "
        self.assertNotEqual(base, S.empreinte(autre, n))
        with mock.patch.object(S, "VERSION_RESUME", S.VERSION_RESUME + 1):
            self.assertNotEqual(base, S.empreinte(t, n))


class TestNormaliser(unittest.TestCase):
    def test_normaliser(self):
        self.assertEqual(S.normaliser("  One in ONE!   That’s  guaranteed. "), "one in one that's guaranteed")
        self.assertEqual(S.normaliser("‘Quoted’, “words”—and-more"), "quoted words and more")


class TestVerifierFormules(unittest.TestCase):
    def test_verifier_formules(self):
        t = F.transcript_essai()
        resume = F.resume_essai()
        # la même formule avec d'autres majuscules, une ponctuation différente et une apostrophe typographique
        resume["formules"].append({"t": 2.4, "original": "ONE in one - THAT’S guaranteed!",
                                   "traduction": "", "pourquoi": ""})
        avant = copy.deepcopy(resume)
        res = S.verifier_formules(resume, t, 184.7)
        self.assertEqual([f["original"] for f in res["formules"]],
                         ["One in one. That's guaranteed.", "ONE in one - THAT’S guaranteed!"])
        # le reste du résumé est intact et l'entrée n'est pas modifiée
        self.assertEqual({k: v for k, v in res.items() if k != "formules"},
                         {k: v for k, v in avant.items() if k != "formules"})
        self.assertEqual(resume, avant)

    def test_formule_hors_duree_ou_vide_retiree(self):
        t = F.transcript_essai()
        resume = F.resume_essai()
        resume["formules"] = [
            {"t": 0, "original": "Do you know what are the odds of you dying?", "traduction": "", "pourquoi": ""},
            {"t": 184.7, "original": "Zero.", "traduction": "", "pourquoi": ""},
            {"t": -1, "original": "Zero.", "traduction": "", "pourquoi": ""},
            {"t": 184.8, "original": "Zero.", "traduction": "", "pourquoi": ""},
            {"t": 5, "original": " ... ", "traduction": "", "pourquoi": ""},
            {"t": 5, "original": "one in", "traduction": "", "pourquoi": ""},
            {"t": 5, "original": "ne in one", "traduction": "", "pourquoi": ""},  # un bout de mot : pas dans le transcript
        ]
        res = S.verifier_formules(resume, t, 184.7)
        self.assertEqual([(f["t"], f["original"]) for f in res["formules"]],
                         [(0, "Do you know what are the odds of you dying?"), (184.7, "Zero."), (5, "one in")])

    def test_verifier_formules_sortie_du_modele_abimee(self):
        t = F.transcript_essai()
        # formules absentes ou nulles : rien à garder, pas d'erreur
        self.assertEqual(S.verifier_formules({"titre_court": "x"}, t, 184.7), {"titre_court": "x", "formules": []})
        self.assertEqual(S.verifier_formules({"formules": None}, t, 184.7), {"formules": []})
        resume = F.resume_essai()
        resume["formules"] = [
            "One in one.",                                           # pas un dictionnaire
            None,
            {"t": 2.4, "original": None},                            # original absent de sens
            {"t": 2.4, "original": 42},                              # original qui n'est pas un texte
            {"t": 2.4},                                              # original manquant
            {"t": 2.4, "original": "One in one. That's guaranteed.", "traduction": "", "pourquoi": ""},
        ]
        res = S.verifier_formules(resume, t, 184.7)
        self.assertEqual([f["original"] for f in res["formules"]], ["One in one. That's guaranteed."])

    def test_verifier_formules_sans_duree(self):
        t = F.transcript_essai()
        resume = F.resume_essai()
        resume["formules"] = [
            {"t": 999, "original": "Zero.", "traduction": "", "pourquoi": ""},   # pas de durée : pas de plafond
            {"t": -1, "original": "Zero.", "traduction": "", "pourquoi": ""},    # mais jamais négatif
        ]
        res = S.verifier_formules(resume, t, None)
        self.assertEqual([f["t"] for f in res["formules"]], [999])


class TestTimecodesDansLaDuree(unittest.TestCase):
    """Chaque timecode du résumé tombe dans la durée de la vidéo (184,7 s dans les fixtures)."""

    def test_un_fait_date_hors_duree_devient_un_tiret(self):
        t = F.transcript_essai()
        resume = F.resume_essai()
        resume["faits"]["offre"]["t"] = 250.0          # après la fin de la vidéo
        resume["faits"]["appel_action"]["t"] = 184.7   # pile à la fin : gardé
        avant = copy.deepcopy(resume)
        res = S.verifier_formules(resume, t, 184.7)
        self.assertEqual(res["faits"]["offre"], {"valeur": "Programme e-commerce en ligne", "t": -1})
        self.assertEqual(res["faits"]["appel_action"]["t"], 184.7)
        self.assertEqual(res["faits"]["marque"], resume["faits"]["marque"])
        self.assertEqual(resume, avant)                 # l'entrée n'est pas modifiée
        # sur la fiche, le moment d'un tel fait s'écrit « - » (la valeur, elle, reste)
        self.assertEqual(Q._moment(res["faits"]["offre"]), "-")
        self.assertEqual(Q._moment(res["faits"]["appel_action"]), "03:04")

    def test_les_etapes_de_la_structure_sont_bornees_a_la_duree(self):
        t = F.transcript_essai()
        resume = F.resume_essai()
        resume["structure"] = [
            {"debut": -3.0, "fin": 11.42, "etape": "Accroche", "resume": "a"},
            {"debut": 12.0, "fin": 190.0, "etape": "Preuve", "resume": "b"},
            {"debut": 300.0, "fin": 400.0, "etape": "Hors vidéo", "resume": "c"},
        ]
        avant = copy.deepcopy(resume)
        res = S.verifier_formules(resume, t, 184.7)
        self.assertEqual([(e["debut"], e["fin"]) for e in res["structure"]],
                         [(0, 11.42), (12.0, 184.7), (184.7, 184.7)])
        self.assertEqual([e["etape"] for e in res["structure"]], ["Accroche", "Preuve", "Hors vidéo"])
        self.assertEqual(resume, avant)

    def test_sans_duree_connue_seul_le_negatif_est_ramene_a_zero(self):
        t = F.transcript_essai()
        resume = F.resume_essai()
        resume["faits"]["offre"]["t"] = 999.0
        resume["structure"][0]["debut"] = -5.0
        resume["structure"][1]["fin"] = 999.0
        res = S.verifier_formules(resume, t, None)
        self.assertEqual(res["faits"]["offre"]["t"], 999.0)
        self.assertEqual((res["structure"][0]["debut"], res["structure"][1]["fin"]), (0, 999.0))

    def test_faits_et_structure_abimes_ne_font_pas_d_erreur(self):
        t = F.transcript_essai()
        resume = {"faits": {"marque": "Marque", "prix": None, "offre": {"valeur": "x", "t": "tard"},
                            "garantie": {"valeur": "y", "t": True}},
                  "structure": ["texte", None, {"etape": "sans bornes"}, {"debut": "a", "fin": None}]}
        res = S.verifier_formules(resume, t, 184.7)
        self.assertEqual(res["faits"], resume["faits"])
        self.assertEqual(res["structure"][:2], ["texte", None])
        self.assertEqual(res["structure"][2], {"etape": "sans bornes"})
        self.assertEqual(res["structure"][3], {"debut": "a", "fin": None})
        self.assertEqual(S.verifier_formules({"faits": None, "structure": "x"}, t, 184.7),
                         {"faits": None, "structure": "x", "formules": []})


class TestTc(unittest.TestCase):
    def test_tc(self):
        self.assertEqual(S.tc(12.0), "00:12")
        self.assertEqual(S.tc(0), "00:00")
        self.assertEqual(S.tc(65.9), "01:05")        # les secondes tombent, elles ne s'arrondissent pas
        self.assertEqual(S.tc(3599.9), "59:59")
        self.assertEqual(S.tc(3600), "1:00:00")      # l'heure apparaît à partir d'une heure
        self.assertEqual(S.tc(3725), "1:02:05")
        self.assertEqual(S.tc(-5), "00:00")          # comme le timecode de la page


class TestEntree(unittest.TestCase):
    def test_entree_contient_remarques_et_timecodes(self):
        t, n, m = F.transcript_essai(), F.notes_essai(), F.meta_essai()
        entree = S.entree_resume(m, t, S.remarques(t, n))
        # métadonnées
        for attendu in ("Marque Essai is officially live", "Marque Essai", "03:04",
                        "https://x.com/marqueessai/status/2114764112895037679?s=20"):
            self.assertIn(attendu, entree)
        # paragraphes : une ligne par phrase avec son repère [mm:ss | N s], puis la traduction du paragraphe
        p2 = t["paragraphes"][1]
        self.assertIn("[00:12 | 12.0 s] Out of the 117 million people born on this planet,\n"
                      "[00:16 | 16.1 s] no one had the same fingerprint as you.\n"
                      "[00:18 | 18.7 s] It's one of a kind.\n", entree)
        self.assertIn(f"[00:22 | 22.6 s] There's something else inside you, just as unique.\nTraduction : {p2['traduction']}\n",
                      entree)
        self.assertIn("[00:30 | 30.0 s] The problem is, you just can't see it.", entree)
        # remarques : [mm:ss] genre : citation → texte
        self.assertIn("[00:12] passage : no one had the same fingerprint as you. … It's one of a kind."
                      " → Preuve concrète : l'empreinte digitale.", entree)
        self.assertIn("[00:00] note : Ouverture par la mort : choc immédiat.", entree)
        self.assertIn("[00:50] commentaire : Le prix arrive ici, après toute la preuve.", entree)

    def test_entree_sans_traduction_ni_remarque(self):
        t = F.transcript_essai()
        for p in t["paragraphes"]:
            del p["traduction"]
        entree = S.entree_resume(F.meta_essai(), t, [])
        self.assertNotIn("Traduction :", entree)
        self.assertIn("[00:16 | 16.1 s] no one had the same fingerprint as you.", entree)
        self.assertNotIn("[00:12] passage", entree)
        self.assertTrue(entree.endswith("aucune\n"))

    def test_entree_paragraphe_sans_phrases_minutees(self):
        t = F.transcript_essai()
        for p in t["paragraphes"]:
            del p["segments"]
        entree = S.entree_resume(F.meta_essai(), t, [])
        # repli : le paragraphe entier sur une ligne, à son début, puis sa traduction
        p2 = t["paragraphes"][1]
        self.assertIn(f"[00:12 | 12.0 s] {p2['texte']}\nTraduction : {p2['traduction']}\n", entree)
        self.assertNotIn("16.1 s", entree)

    def test_systeme_demande_des_secondes_prises_sur_la_ligne(self):
        self.assertIn("`| N s]`", S.systeme_resume())
        self.assertIn("en secondes", S.systeme_resume())

    def test_systeme_demande_le_premier_appel_a_l_action(self):
        """La fiche dit « part de la VSL avant le premier appel à l'action » : le fait `appel_action` et son instant `t` doivent
        donc être ceux du PREMIER appel, pas du dernier ni de « un » appel. La phrase est dans la consigne des faits."""
        systeme = S.systeme_resume()
        self.assertIn("PREMIER appel à l'action", systeme)
        debut, fin = systeme.index("Les faits ("), systeme.index("L'analyse (thématique")
        faits = " ".join(systeme[debut:fin].split())   # les retours à la ligne du prompt ne comptent pas
        self.assertIn("PREMIER appel à l'action", faits)
        self.assertIn("les appels suivants ne comptent pas", faits)
        self.assertNotIn("PREMIER appel", S._SYSTEME_LANDING)   # la consigne de la landing n'est pas concernée

    def test_systeme_demande_5_a_15_formules_sans_en_inventer(self):
        self.assertIn("5 à 15", S.systeme_resume())
        self.assertIn("N'en invente jamais une pour atteindre 5", S.systeme_resume())
        # le schéma, lui, accepte 3 formules : une VSL courte ne force pas à en fabriquer
        self.assertEqual(S.SCHEMA_RESUME["properties"]["formules"]["minItems"], 3)
        self.assertEqual(S.SCHEMA_RESUME["properties"]["formules"]["maxItems"], 15)


class TestSecteurs(unittest.TestCase):
    """Les tags « Secteur » : la liste proposée au modèle, ce qu'il en rend, et la forme du schéma."""
    TOUS = ["MakeMoney", "E-commerce", "Business en ligne", "IA", "Formation", "Coaching", "Copywriting", "Marketing",
            "Agence", "Santé", "Perte de poids", "Fitness", "Beauté", "Bien-être", "Finance", "Crypto", "Immobilier",
            "Relations", "Développement personnel", "SaaS", "B2B"]

    def test_la_liste_du_code_a_les_21_tags_dans_l_ordre(self):
        self.assertEqual(list(S.SECTEURS), self.TOUS)

    def test_les_resumes_deja_gardes_se_refont(self):
        """Un résumé sans `secteurs` est périmé : la version est dans l'empreinte, donc le cache ne le rend plus."""
        self.assertGreaterEqual(S.VERSION_RESUME, 2)

    def test_l_entree_donne_la_liste_au_modele(self):
        t, m = F.transcript_essai(), F.meta_essai()
        par_defaut = S.entree_resume(m, t, [])
        self.assertIn("# Tags Secteur existants : " + ", ".join(self.TOUS) + "\n", par_defaut)
        donnee = S.entree_resume(m, t, [], ["Pizza", "IA"])
        self.assertIn("# Tags Secteur existants : Pizza, IA\n", donnee)
        self.assertNotIn("MakeMoney", donnee)
        self.assertLess(donnee.index("# Tags Secteur existants"), donnee.index("# Transcript"))

    def test_le_systeme_demande_des_tags_choisis_dans_la_liste(self):
        self.assertIn("« Tags Secteur existants »", S.systeme_resume())
        self.assertIn("Un seul tag nouveau est permis", S.systeme_resume())
        self.assertIn("3 mots au plus, sans virgule", S.systeme_resume())

    def test_schema_secteurs_de_1_a_3_tags(self):
        sch = S.SCHEMA_RESUME["properties"]["secteurs"]
        self.assertEqual((sch["type"], sch["items"], sch["minItems"], sch["maxItems"]),
                         ("array", {"type": "string"}, 1, 3))

    def test_secteurs_du_resume_propres(self):
        self.assertEqual(S.secteurs_du_resume({"secteurs": ["MakeMoney", " E-commerce ", "makemoney", "Perte  de poids", "IA"]}),
                         ["MakeMoney", "E-commerce", "Perte de poids"])   # doublon retiré, espaces réduits, 3 au plus
        for abime in ({}, {"secteurs": None}, {"secteurs": "IA"}, {"secteurs": [None, 3, "", " , "]}, None):
            self.assertEqual(S.secteurs_du_resume(abime), [], abime)

    def test_la_virgule_coupe_un_tag_en_deux(self):
        """Un tag ne porte pas de virgule : « Santé, Bien-être » est deux tags, pas un tag « Santé Bien-être »."""
        self.assertEqual(S.secteurs_du_resume({"secteurs": ["Santé, Bien-être"]}), ["Santé", "Bien-être"])
        self.assertEqual(S.secteurs_du_resume({"secteurs": ["Santé,Bien-être, santé", "IA", "SaaS"]}),
                         ["Santé", "Bien-être", "IA"])   # le doublon est retiré, puis 3 au plus

    def test_les_tags_de_la_liste_sont_gardes_plus_un_seul_tag_hors_liste_de_3_mots_au_plus(self):
        liste = ["MakeMoney", "E-commerce", "IA", "Formation"]
        garde = lambda *tags: S.secteurs_du_resume({"secteurs": list(tags)}, liste)
        self.assertEqual(garde("MakeMoney", "Pizza", "E-commerce"), ["MakeMoney", "Pizza", "E-commerce"])
        self.assertEqual(garde("Pizza", "Burger", "IA"), ["Pizza", "IA"])                  # un seul tag nouveau
        self.assertEqual(garde("Un tag bien trop long", "IA"), ["IA"])                     # 4 mots : refusé
        self.assertEqual(garde("Trois mots seulement", "IA"), ["Trois mots seulement", "IA"])
        self.assertEqual(garde("Un tag bien trop long", "Pizza", "IA"), ["Pizza", "IA"])   # le refusé ne compte pas
        self.assertEqual(garde("IA", "MakeMoney", "E-commerce", "Formation"), ["IA", "MakeMoney", "E-commerce"])
        self.assertEqual(garde("Pizza", "Burger"), ["Pizza"])
        self.assertEqual(garde("Un tag bien trop long"), [])

    def test_la_casse_de_la_liste_est_reprise_une_fois(self):
        liste = ["MakeMoney", "E-commerce"]
        self.assertEqual(S.secteurs_du_resume({"secteurs": ["makemoney", "E-COMMERCE", "Pizza"]}, liste),
                         ["MakeMoney", "E-commerce", "Pizza"])
        self.assertEqual(S.secteurs_du_resume({"secteurs": ["makemoney", "MAKEMONEY"]}, liste), ["MakeMoney"])

    def test_sans_liste_aucun_tag_n_est_juge_hors_liste(self):
        self.assertEqual(S.secteurs_du_resume({"secteurs": ["Pizza", "Burger"]}), ["Pizza", "Burger"])

    def test_l_entree_donne_les_marques_existantes_au_modele(self):
        t, m = F.transcript_essai(), F.meta_essai()
        donnee = S.entree_resume(m, t, [], None, ["Marque Essai", "Autre marque"])
        self.assertIn("# Marques existantes : Marque Essai, Autre marque\n", donnee)
        self.assertLess(donnee.index("# Marques existantes"), donnee.index("# Transcript"))
        self.assertIn("# Marques existantes : aucune\n", S.entree_resume(m, t, []))
        self.assertIn("« Marques existantes »", S.systeme_resume())
        self.assertIn("reprends son nom exactement comme dans la liste", " ".join(S.systeme_resume().split()))


class TestCitations(unittest.TestCase):
    """`a_reprendre`, `a_eviter`, `decisions` : seuls restent les éléments recopiés mot pour mot d'une remarque de
    l'utilisateur ; le modèle ne fait jamais dire à l'utilisateur ce qu'il n'a pas écrit."""

    def rem(self):
        return S.remarques(F.transcript_essai(), F.notes_essai())

    def verifier(self, **listes):
        resume = {**F.resume_essai(), **{k: listes.get(k, []) for k in S.LISTES_REMARQUES}}
        return S.verifier_citations(resume, self.rem())

    def rem_a_la_main(self, *textes):
        return [{"t": float(i * 10), "genre": "commentaire", "texte": t, "citation": ""} for i, t in enumerate(textes)]

    def test_un_element_recopie_est_garde_avec_l_instant_de_la_remarque(self):
        resume, retires = self.verifier(a_reprendre=[{"t": 999, "texte": "Ouverture par la mort : choc immédiat."}])
        # le t du modèle n'est pas cru : c'est celui de la remarque (la note posée sur p1, à 0 s)
        self.assertEqual(resume["a_reprendre"], [{"t": 0.0, "texte": "Ouverture par la mort : choc immédiat."}])
        self.assertEqual(retires, 0)

    def test_un_morceau_de_remarque_suffit_sans_casse_ni_ponctuation(self):
        resume, _ = self.verifier(decisions=[{"t": 0, "texte": "LE PRIX arrive ici"},
                                             {"t": 0, "texte": "apres toute la preuve"}])   # sans accent : refusé
        self.assertEqual([(d["t"], d["texte"]) for d in resume["decisions"]], [(50, "Le prix arrive ici")])    # la casse de la remarque

    def test_ce_qui_n_est_pas_dans_une_remarque_est_retire_et_compte(self):
        resume, retires = self.verifier(
            a_reprendre=[{"t": 12, "texte": "Marie juge l'ouverture intéressante."},       # invention
                         {"t": 12, "texte": "no one had the same fingerprint as you."},      # le texte de la VSL, pas une remarque
                         {"t": 12, "texte": "Preuve concrète : l'empreinte digitale."}],
            a_eviter=[{"t": 0, "texte": ""}, {"t": 0, "texte": " ... "}, {"t": 0, "texte": None}])
        self.assertEqual([a["texte"] for a in resume["a_reprendre"]], ["Preuve concrète : l'empreinte digitale."])
        self.assertEqual(resume["a_eviter"], [])
        self.assertEqual(retires, 5)

    def test_un_bout_de_mot_n_est_pas_un_morceau_de_remarque(self):
        resume, retires = self.verifier(a_reprendre=[{"t": 0, "texte": "ouverture par la mor"},
                                                     {"t": 0, "texte": "uverture par la mort"}])
        self.assertEqual((resume["a_reprendre"], retires), ([], 2))

    def test_un_element_commence_et_finit_sur_une_frontiere_de_proposition(self):
        """« l'empreinte digitale » est une proposition entière de la remarque ; « empreinte digitale » en coupe le début
        (après l'élision), « l'empreinte » en coupe la fin : ce ne sont pas ses mots à elle."""
        resume, retires = self.verifier(a_reprendre=[{"t": 0, "texte": "empreinte digitale"},
                                                     {"t": 0, "texte": "l'empreinte digitale"},
                                                     {"t": 0, "texte": "l’empreinte"},
                                                     {"t": 0, "texte": "mpreinte digitale"}])
        self.assertEqual([a["texte"] for a in resume["a_reprendre"]], ["l'empreinte digitale"])
        self.assertEqual(retires, 3)

    def test_un_fragment_qui_renverse_le_sens_est_retire(self):
        rem = self.rem_a_la_main("Ne pas reprendre cette formule, elle est faible.", "Pas génial du tout.")
        resume, retires = S.verifier_citations({"a_reprendre": [{"t": 0, "texte": "reprendre cette formule"},
                                                               {"t": 10, "texte": "génial"},
                                                               {"t": 10, "texte": "génial du tout"}]}, rem)
        self.assertEqual((resume["a_reprendre"], retires), ([], 3))

    def test_une_proposition_entiere_d_une_remarque_est_gardee(self):
        rem = self.rem_a_la_main("Ne pas reprendre cette formule, elle est faible.", "bizarre le teasing du secret, pas évident",
                                 "excellent", "Le hook\nest fort ; la chute aussi !")
        resume, retires = S.verifier_citations({"a_eviter": [
            {"t": 0, "texte": "Ne pas reprendre cette formule"},      # début de la remarque, fin avant la virgule
            {"t": 0, "texte": "elle est faible"},                     # après la virgule, fin de la phrase
            {"t": 10, "texte": "bizarre le teasing du secret"},
            {"t": 20, "texte": "excellent"},                          # la remarque entière
            {"t": 30, "texte": "est fort"},                           # après un retour à la ligne, avant un point-virgule
            {"t": 30, "texte": "la chute aussi"},
            {"t": 30, "texte": "Le hook"}]}, rem)
        self.assertEqual([a["texte"] for a in resume["a_eviter"]],
                         ["Ne pas reprendre cette formule", "elle est faible", "bizarre le teasing du secret", "excellent",
                          "Le hook", "est fort", "la chute aussi"])
        self.assertEqual(retires, 0)

    def test_un_fragment_au_milieu_d_une_proposition_est_retire_meme_apres_un_retour_a_la_ligne(self):
        rem = self.rem_a_la_main("Le hook\nest fort ; la chute aussi !")
        resume, retires = S.verifier_citations({"a_reprendre": [{"t": 0, "texte": "hook"},
                                                               {"t": 0, "texte": "fort ; la chute"}]}, rem)
        self.assertEqual((resume["a_reprendre"], retires), ([], 2))

    def test_la_tranche_gardee_est_celle_de_la_remarque_pas_celle_du_modele(self):
        rem = self.rem_a_la_main("L’Ouverture  par la mort : CHOC immédiat.")
        resume, retires = S.verifier_citations({"a_reprendre": [{"t": 0, "texte": "l'ouverture par la mort"},
                                                               {"t": 0, "texte": "choc immédiat."}]}, rem)
        # casse, apostrophe typographique et double espace sont ceux de l'utilisateur
        self.assertEqual([a["texte"] for a in resume["a_reprendre"]], ["L’Ouverture  par la mort", "CHOC immédiat."])
        self.assertEqual(retires, 0)

    def test_la_ponctuation_finale_du_modele_ne_fait_pas_perdre_un_element(self):
        rem = self.rem_a_la_main("Une preuve concrète, avec un chiffre.")
        resume, _ = S.verifier_citations({"a_reprendre": [{"t": 0, "texte": "« avec un chiffre ! »"},
                                                         {"t": 0, "texte": "Une preuve concrète,"}]}, rem)
        self.assertEqual([a["texte"] for a in resume["a_reprendre"]], ["Une preuve concrète", "avec un chiffre"])

    def test_les_symboles_et_les_chiffres_comptent(self):
        rem = self.rem_a_la_main("Le prix : 97 € une fois.")
        resume, retires = S.verifier_citations({"decisions": [{"t": 0, "texte": "97 $ une fois"},
                                                             {"t": 0, "texte": "97 € une fois"}]}, rem)
        self.assertEqual([d["texte"] for d in resume["decisions"]], ["97 € une fois"])
        self.assertEqual(retires, 1)

    def test_un_texte_sans_lettre_ni_chiffre_n_est_pas_un_element(self):
        rem = self.rem_a_la_main("Bravo ... vraiment !")
        resume, retires = S.verifier_citations({"a_reprendre": [{"t": 0, "texte": "..."}, {"t": 0, "texte": " ! "}]}, rem)
        self.assertEqual((resume["a_reprendre"], retires), ([], 2))

    def test_le_meme_texte_de_la_meme_remarque_n_est_garde_qu_une_fois(self):
        resume, retires = self.verifier(a_reprendre=[{"t": 0, "texte": "Choc immédiat"},
                                                     {"t": 3, "texte": "choc immédiat !"},
                                                     {"t": 0, "texte": "Ouverture par la mort"}])
        # « Choc immédiat » deux fois : un seul ; « Ouverture par la mort » est le même passage mais un autre texte ;
        # le texte gardé est celui de la remarque (« choc » en minuscule), dans l'ordre où elle le dit
        self.assertEqual([a["texte"] for a in resume["a_reprendre"]], ["Ouverture par la mort", "choc immédiat"])
        self.assertEqual(retires, 1)

    def test_le_meme_texte_dans_deux_listes_reste_dans_chacune(self):
        resume, retires = self.verifier(a_reprendre=[{"t": 0, "texte": "Choc immédiat"}],
                                        decisions=[{"t": 0, "texte": "Choc immédiat"}])
        self.assertEqual((len(resume["a_reprendre"]), len(resume["decisions"]), retires), (1, 1, 0))

    def test_les_elements_sont_tries_par_instant(self):
        resume, _ = self.verifier(a_reprendre=[{"t": 50, "texte": "Le prix arrive ici"},
                                               {"t": 0, "texte": "choc immédiat"},
                                               {"t": 12, "texte": "l'empreinte digitale"}])
        self.assertEqual([a["t"] for a in resume["a_reprendre"]], [0.0, 12.0, 50])

    def test_sortie_du_modele_abimee(self):
        for liste in (None, "texte", 3, {}, ["texte seul", None, 4, {"t": 1}, {"texte": 5}]):
            with self.subTest(liste=liste):
                resume, retires = S.verifier_citations({"a_reprendre": liste}, self.rem())
                self.assertEqual((resume["a_reprendre"], resume["a_eviter"], resume["decisions"]), ([], [], []))
        resume, retires = S.verifier_citations({}, self.rem())      # champs absents : trois listes vides, rien à compter
        self.assertEqual((resume["decisions"], retires), ([], 0))

    def test_sans_remarque_rien_ne_reste(self):
        resume, retires = S.verifier_citations({"a_reprendre": [{"t": 0, "texte": "Choc immédiat"}]}, [])
        self.assertEqual((resume["a_reprendre"], retires), ([], 1))

    def test_le_reste_du_resume_et_l_entree_ne_changent_pas(self):
        resume = F.resume_essai()
        avant = copy.deepcopy(resume)
        res, _ = S.verifier_citations(resume, self.rem())
        self.assertEqual(resume, avant)
        self.assertEqual({k: v for k, v in res.items() if k not in S.LISTES_REMARQUES},
                         {k: v for k, v in avant.items() if k not in S.LISTES_REMARQUES})

    def test_la_fixture_passe_le_controle_telle_quelle(self):
        resume, retires = S.verifier_citations(F.resume_essai(), self.rem())
        self.assertEqual(resume, F.resume_essai())
        self.assertEqual(retires, 0)


class TestAttribution(unittest.TestCase):
    """Rien de ce que le modèle écrit n'attribue d'opinion à l'utilisateur : la phrase qui cite son prénom ou le juge
    à la troisième personne est retirée des champs libres."""

    def resume(self, **champs):
        return {**F.resume_essai(), **champs}

    def test_la_phrase_au_prenom_est_retiree(self):
        resume = self.resume(pourquoi_ca_marche="Marie juge le début intéressant. L'ouverture crée un choc. "
                                                "Et la chute boucle sur le hook.")
        res, retires = S.retirer_attributions(resume, "Marie")
        self.assertEqual(res["pourquoi_ca_marche"], "L'ouverture crée un choc. Et la chute boucle sur le hook.")
        self.assertEqual(retires, 1)

    def test_les_trois_champs_libres_sont_controles(self):
        resume = self.resume(
            pourquoi_ca_marche="Selon Marie, ça marche. Le choc ouvre.",
            a_imiter_quand="Quand la cible doute. Marie le fait déjà !",
            formules=[{"t": 1, "original": "x", "traduction": "", "pourquoi": "Une évidence calme. Marie adore ?"},
                      {"t": 2, "original": "y", "traduction": "", "pourquoi": "Phrase propre."}])
        res, retires = S.retirer_attributions(resume, "Marie")
        self.assertEqual(res["pourquoi_ca_marche"], "Le choc ouvre.")
        self.assertEqual(res["a_imiter_quand"], "Quand la cible doute.")
        self.assertEqual([f["pourquoi"] for f in res["formules"]], ["Une évidence calme.", "Phrase propre."])
        self.assertEqual(retires, 3)

    def test_le_copywriter_l_utilisateur_l_analyste_et_les_remarques_sont_des_attributions(self):
        for phrase in ("Le copywriter trouve le début intéressant.", "L'utilisateur juge la chute forte.",
                       "L’utilisateur aime ça.", "Pour l'analyste, c'est clair.", "Ses remarques disent que c'est fort.",
                       "Les remarques notent un choc.", "Tes remarques le montrent.", "Selon le copywriter, le prix tombe tard.",
                       "LE COPYWRITER adore."):
            with self.subTest(phrase=phrase):
                res, retires = S.retirer_attributions(self.resume(a_imiter_quand=f"Un cas. {phrase} Un autre."), "")
                self.assertEqual((res["a_imiter_quand"], retires), ("Un cas. Un autre.", 1))

    def test_les_deux_phrases_du_relecteur(self):
        for texte in ("Le copywriter trouve le début intéressant. Le choc ouvre.", "L'utilisateur juge la chute forte. Le choc ouvre."):
            res, retires = S.retirer_attributions(self.resume(pourquoi_ca_marche=texte), "Marie")
            self.assertEqual((res["pourquoi_ca_marche"], retires), ("Le choc ouvre.", 1))

    def test_il_ou_elle_suivi_d_un_jugement_part_avec_la_phrase_retiree_juste_avant(self):
        res, retires = S.retirer_attributions(
            self.resume(a_imiter_quand="Le copywriter aime X. Il juge Y. Elle note Z. Le choc ouvre."), "Marie")
        self.assertEqual((res["a_imiter_quand"], retires), ("Le choc ouvre.", 3))
        for verbe in ("juge", "trouve", "pense", "estime", "aime", "adore", "regrette", "note", "souligne", "préfère"):
            with self.subTest(verbe=verbe):
                res, retires = S.retirer_attributions(
                    self.resume(a_imiter_quand=f"Marie le dit. Il {verbe} que ça marche. Fin."), "Marie")
                self.assertEqual((res["a_imiter_quand"], retires), ("Fin.", 2))

    def test_il_juge_seul_ou_apres_une_phrase_gardee_n_est_pas_retire(self):
        for texte in ("Il juge le début intéressant.", "Un cas. Il juge ça faible.", "Le prospect arrive : il trouve enfin une solution.",
                      "Le narrateur raconte. Elle pense à son fils. Il part."):
            with self.subTest(texte=texte):
                res, retires = S.retirer_attributions(self.resume(a_imiter_quand=texte), "Marie")
                self.assertEqual((res["a_imiter_quand"], retires), (texte, 0))

    def test_une_phrase_qui_ne_commence_pas_par_il_un_verbe_de_jugement_apres_une_phrase_retiree_reste(self):
        res, retires = S.retirer_attributions(self.resume(a_imiter_quand="Marie aime ça. Il part tôt. Il juge le reste."), "Marie")
        # « Il part » n'est pas un jugement : gardé, et il remet à zéro ce qui précède « Il juge le reste »
        self.assertEqual((res["a_imiter_quand"], retires), ("Il part tôt. Il juge le reste.", 1))

    def test_les_formules_de_jugement_ailleurs_dans_une_phrase_ne_retirent_plus_rien(self):
        for phrase in ("Le prospect croit que selon lui, c'est cher.", "C'est mieux pour lui.", "D'après lui, le narrateur doute.",
                       "Le prospect voit que le héros dit : il trouve la solution.", "Selon le narrateur, ça marche."):
            with self.subTest(phrase=phrase):
                res, retires = S.retirer_attributions(self.resume(a_imiter_quand=f"Un cas. {phrase} Un autre."), "Marie")
                self.assertEqual((res["a_imiter_quand"], retires), (f"Un cas. {phrase} Un autre.", 0))

    def test_le_prenom_se_cherche_comme_un_mot_sans_casse(self):
        res, retires = S.retirer_attributions(self.resume(a_imiter_quand="marie aime ça. Mariebourg est une ville."), "Marie")
        self.assertEqual((res["a_imiter_quand"], retires), ("Mariebourg est une ville.", 1))
        res, _ = S.retirer_attributions(self.resume(a_imiter_quand="Chez Léa, ça marche. Éric aussi."), "Léa")
        self.assertEqual(res["a_imiter_quand"], "Éric aussi.")

    def test_un_champ_vide_apres_controle_reste_une_chaine_vide(self):
        res, retires = S.retirer_attributions(self.resume(pourquoi_ca_marche="Marie trouve ça beau."), "Marie")
        self.assertEqual((res["pourquoi_ca_marche"], retires), ("", 1))

    def test_un_texte_propre_reste_identique_a_l_octet(self):
        propre = "Un choc.  Puis une preuve ?\nEt un appel !"
        res, retires = S.retirer_attributions(self.resume(a_imiter_quand=propre), "Marie")
        self.assertEqual((res["a_imiter_quand"], retires), (propre, 0))

    def test_sans_prenom_seuls_les_mots_de_l_application_sont_cherches(self):
        res, retires = S.retirer_attributions(
            self.resume(a_imiter_quand="Marie aime ça. Le copywriter aime ça aussi. Il juge ça faible."), "")
        self.assertEqual((res["a_imiter_quand"], retires), ("Marie aime ça.", 2))

    def test_les_champs_qui_ne_sont_pas_des_textes_sont_laisses(self):
        resume = {"pourquoi_ca_marche": None, "a_imiter_quand": 3,
                  "formules": [None, "x", {"t": 1, "pourquoi": None}, {"t": 2}]}
        res, retires = S.retirer_attributions(resume, "Marie")
        self.assertEqual((res, retires), (resume, 0))
        self.assertEqual(S.retirer_attributions({}, "Marie"), ({}, 0))

    def test_l_entree_n_est_pas_modifiee(self):
        resume = self.resume(pourquoi_ca_marche="Marie juge ça fort. Un choc.")
        avant = copy.deepcopy(resume)
        S.retirer_attributions(resume, "Marie")
        self.assertEqual(resume, avant)

    def test_les_remarques_citees_dans_leurs_listes_ne_sont_pas_touchees(self):
        """Une remarque recopiée peut citer un prénom : c'est la sienne, mot pour mot, pas une phrase du modèle."""
        resume = self.resume(a_reprendre=[{"t": 0, "texte": "Marie, reprends ça."}])
        res, retires = S.retirer_attributions(resume, "Marie")
        self.assertEqual((res["a_reprendre"], retires), (resume["a_reprendre"], 0))


class TestLandingDuResume(unittest.TestCase):
    PAGE = F.texte_landing_essai()

    def test_une_valeur_recopiee_de_la_page_est_gardee(self):
        resume, retires = S.verifier_landing(F.resume_avec_landing(), self.PAGE)
        self.assertEqual(resume["landing"], F.resume_avec_landing()["landing"])
        self.assertEqual(retires, 0)

    def test_une_valeur_qui_n_est_pas_sur_la_page_devient_non_dit_sur_la_page(self):
        resume = F.resume_avec_landing()
        resume["landing"]["prix"] = "Seulement 47 € une fois."         # le prix inventé
        resume["landing"]["preuves"] = ""
        resume["landing"]["garantie"] = "garantie 30 jours SATISFAIT ou remboursé"   # la casse est tolérée
        res, retires = S.verifier_landing(resume, self.PAGE)
        self.assertEqual(res["landing"]["prix"], "non dit sur la page")
        self.assertEqual(res["landing"]["preuves"], "non dit sur la page")
        # la valeur gardée est la tranche de la page, pas la chaîne du modèle
        self.assertEqual(res["landing"]["garantie"], "Garantie 30 jours satisfait ou remboursé")
        self.assertEqual(retires, 1)       # la valeur vide n'est pas une invention : le modèle n'a rien trouvé

    def test_un_symbole_change_n_est_pas_la_page(self):
        resume = F.resume_avec_landing()
        resume["landing"]["prix"] = "Seulement 97 $ une fois."            # la page dit 97 €
        res, retires = S.verifier_landing(resume, self.PAGE)
        self.assertEqual((res["landing"]["prix"], retires), ("non dit sur la page", 1))

    def test_un_symbole_retrouve_est_garde_avec_les_caracteres_de_la_page(self):
        resume = F.resume_avec_landing()
        resume["landing"]["prix"] = "seulement 97 € une fois"             # sans le point final, sans majuscule
        res, retires = S.verifier_landing(resume, self.PAGE)
        self.assertEqual((res["landing"]["prix"], retires), ("Seulement 97 € une fois", 0))

    def test_la_page_ecrite_avec_des_guillemets_typographiques_se_retrouve(self):
        res, _ = S.verifier_landing({"landing": {"promesse": "l'élève \"zéro\" devient pro"}}, "L’élève “zéro” devient pro !")
        self.assertEqual(res["landing"]["promesse"], "L’élève “zéro” devient pro")

    def test_la_ponctuation_finale_du_modele_ne_fait_pas_perdre_la_valeur(self):
        resume = F.resume_avec_landing()
        resume["landing"]["garantie"] = "Garantie 30 jours satisfait ou remboursé."     # la page n'a pas ce point
        res, retires = S.verifier_landing(resume, self.PAGE)
        self.assertEqual((res["landing"]["garantie"], retires), ("Garantie 30 jours satisfait ou remboursé", 0))

    def test_non_dit_sur_la_page_du_modele_reste_tel_quel(self):
        resume = F.resume_avec_landing()
        resume["landing"]["garantie"] = "non dit sur la page"
        res, retires = S.verifier_landing(resume, self.PAGE)
        self.assertEqual((res["landing"]["garantie"], retires), (S.NON_DIT_PAGE, 0))
        self.assertEqual(S.NON_DIT_PAGE, "non dit sur la page")

    def test_un_morceau_de_mot_ou_un_champ_absent_ou_abime(self):
        for landing in ({"promesse": "ogramme en ligne"}, {}, None, "texte", {"prix": 97}):
            with self.subTest(landing=landing):
                res, _ = S.verifier_landing({**F.resume_essai(), "landing": landing}, self.PAGE)
                self.assertEqual(res["landing"], {c: "non dit sur la page" for c in ("promesse", "prix", "garantie", "preuves")})

    def test_un_passage_a_cheval_sur_deux_lignes_est_retrouve(self):
        resume = F.resume_avec_landing()
        resume["landing"]["promesse"] = "Le programme en ligne qui change ta vie. Rejoins 5 000 élèves aujourd'hui."
        res, retires = S.verifier_landing(resume, self.PAGE)
        # la valeur est la tranche de la page, avec le retour à la ligne de la page
        self.assertEqual((res["landing"]["promesse"], retires),
                         ("Le programme en ligne qui change ta vie.\nRejoins 5 000 élèves aujourd'hui.", 0))

    def test_l_entree_n_est_pas_modifiee(self):
        resume = F.resume_avec_landing()
        resume["landing"]["prix"] = "inventé"
        avant = copy.deepcopy(resume)
        S.verifier_landing(resume, self.PAGE)
        self.assertEqual(resume, avant)


class TestFormeV3(unittest.TestCase):
    def test_version_3(self):
        self.assertEqual(S.VERSION_RESUME, 3)

    def test_schema_sans_landing_est_le_schema_de_base(self):
        self.assertIs(S.schema_resume(False), S.SCHEMA_RESUME)
        self.assertNotIn("landing", S.SCHEMA_RESUME["properties"])
        for cle in S.LISTES_REMARQUES:
            self.assertEqual(S.SCHEMA_RESUME["properties"][cle]["type"], "array")
            self.assertEqual(S.SCHEMA_RESUME["properties"][cle]["items"]["required"], ["t", "texte"])

    def test_schema_avec_landing_ajoute_quatre_champs_texte(self):
        sch = S.schema_resume(True)
        self.assertEqual(list(sch["properties"]), list(S.SCHEMA_RESUME["properties"]) + ["landing"])
        self.assertEqual(sch["required"], list(S.SCHEMA_RESUME["required"]) + ["landing"])
        landing = sch["properties"]["landing"]
        self.assertEqual(landing["required"], ["promesse", "prix", "garantie", "preuves"])
        self.assertTrue(all(c == {"type": "string"} for c in landing["properties"].values()))
        self.assertNotIn("landing", S.SCHEMA_RESUME["properties"])    # le schéma de base n'a pas bougé

    def test_la_fixture_avec_landing_respecte_le_schema(self):
        sch = S.schema_resume(True)
        self.assertEqual(set(F.resume_avec_landing()), set(sch["properties"]))
        self.assertEqual(set(F.resume_avec_landing()["landing"]), set(sch["properties"]["landing"]["properties"]))

    def test_le_systeme_ne_donne_pas_le_prenom_et_interdit_l_attribution(self):
        systeme = S.systeme_resume()
        self.assertNotIn("Marie", systeme)           # le prénom des réglages d'essai
        self.assertIn("copywriter", systeme)
        plat = " ".join(systeme.split())
        self.assertIn("n'attribue jamais", plat.lower())
        for champ in ("pourquoi_ca_marche", "a_imiter_quand", "a_reprendre", "a_eviter", "decisions"):
            self.assertIn(champ, plat)
        self.assertIn("mot pour mot", plat)

    def test_la_consigne_des_champs_d_analyse_ne_nomme_pas_l_utilisateur(self):
        plat = " ".join(S.systeme_resume().split())
        debut = plat.index("`pourquoi_ca_marche`")
        fin = plat.index("`a_reprendre`, `a_eviter` et `decisions`")
        paragraphe = plat[debut:fin]
        self.assertIn("décrivent la VSL elle-même", paragraphe)
        self.assertIn("`pourquoi` de chaque formule", paragraphe)
        self.assertIn("jamais", paragraphe)
        for mot in ("copywriter", "utilisateur"):
            # ces mots ne figurent dans le paragraphe que pour être interdits
            self.assertEqual(paragraphe.count(mot), 1, mot)
            self.assertIn(f"pas de « le {mot} »" if mot == "copywriter" else "pas de « l'utilisateur »", paragraphe)
        self.assertIn("ni de ses remarques", paragraphe)

    def test_le_systeme_dit_ce_que_devient_une_etape_absente(self):
        plat = " ".join(S.systeme_resume().split())
        self.assertIn("étape absente", plat)

    def test_le_systeme_de_la_landing_n_est_donne_qu_avec_elle(self):
        sans, avec = S.systeme_resume(), S.systeme_resume(True)
        self.assertNotIn("non dit sur la page", sans)
        self.assertNotIn("landing", sans.lower())
        self.assertTrue(avec.startswith(sans))
        self.assertIn("« non dit sur la page »", avec)
        self.assertIn("d'un seul tenant", " ".join(avec.split()))

    def test_l_entree_ne_donne_pas_le_prenom(self):
        t, n, m = F.transcript_essai(), F.notes_essai(), F.meta_essai()
        entree = S.entree_resume(m, t, S.remarques(t, n))
        self.assertNotIn("Marie", entree)
        self.assertIn("# Remarques du copywriter : [mm:ss] genre : citation → texte", entree)

    def test_l_entree_avec_landing_donne_le_texte_avant_les_remarques(self):
        t, n, m = F.transcript_essai(), F.notes_essai(), F.meta_essai()
        landing = LA.contenu(F.landing_essai(), {})
        entree = S.entree_resume(m, t, S.remarques(t, n), None, None, landing)
        self.assertIn("# Landing : le texte de la page de vente, dans l'ordre de lecture\n" + F.texte_landing_essai() + "\n", entree)
        self.assertLess(entree.index("# Transcript"), entree.index("# Landing"))
        self.assertLess(entree.index("# Landing"), entree.index("# Remarques du copywriter"))
        self.assertNotIn("tronqué", entree)

    def test_l_entree_dit_que_la_page_est_tronquee(self):
        t, m = F.transcript_essai(), F.meta_essai()
        donnees = F.landing_essai()
        donnees["textes"] = [{"page": 0, "x": 0, "y": i * 20, "l": 100, "h": 16, "texte": f"mot{i}"} for i in range(30)]
        landing = LA.contenu(donnees, {})
        with mock.patch.object(LA, "MOTS_MAX", 10):
            entree = S.entree_resume(m, t, [], None, None, landing)
        self.assertIn("mot9", entree)
        self.assertNotIn("mot10", entree)
        self.assertIn("[Texte tronqué : seuls les 10 premiers mots de la page sur 30 sont donnés.]", entree)

    def test_sans_landing_l_entree_est_celle_d_avant(self):
        t, n, m = F.transcript_essai(), F.notes_essai(), F.meta_essai()
        self.assertNotIn("Landing", S.entree_resume(m, t, S.remarques(t, n)))
        self.assertNotIn("Landing", S.entree_resume(m, t, S.remarques(t, n), None, None, None))


class TestEmpreinteLanding(unittest.TestCase):
    def test_sans_landing_l_empreinte_ne_la_mentionne_pas(self):
        t, n = F.transcript_essai(), F.notes_essai()
        self.assertEqual(S.empreinte(t, n), S.empreinte(t, n, None))

    def test_le_texte_de_la_landing_change_l_empreinte(self):
        t, n = F.transcript_essai(), F.notes_essai()
        base = S.empreinte(t, n, LA.contenu(F.landing_essai(), n))
        self.assertNotEqual(base, S.empreinte(t, n))
        self.assertEqual(base, S.empreinte(t, n, LA.contenu(F.landing_essai(), n)))
        donnees = F.landing_essai()
        donnees["textes"][0]["texte"] = "Seulement 47 € une fois."
        self.assertNotEqual(base, S.empreinte(t, n, LA.contenu(donnees, n)))

    def test_annoter_la_landing_change_l_empreinte(self):
        t = F.transcript_essai()
        sans, avec = F.notes_essai(), F.notes_landing_essai()
        base = S.empreinte(t, avec, LA.contenu(F.landing_essai(), avec))
        self.assertNotEqual(S.empreinte(t, sans, LA.contenu(F.landing_essai(), sans)), base)
        modif = copy.deepcopy(avec)
        modif["objets"][-3]["texte"] += " (modifiée)"                  # la note posée sur la ligne du prix
        self.assertNotEqual(S.empreinte(t, modif, LA.contenu(F.landing_essai(), modif)), base)
        # un dessin sur la landing n'est pas une annotation : le résumé n'est pas refait pour un trait
        trait = copy.deepcopy(avec)
        trait["objets"].append({"id": "o20", "type": "trait", "ancre": "lt0", "dy": 1, "texte": ""})
        self.assertEqual(S.empreinte(t, trait, LA.contenu(F.landing_essai(), trait)), base)


class TestGenererResume(unittest.TestCase):
    """Le résumé et son cache, sur un dossier de données jetable (jamais le vrai data/)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patch = mock.patch.object(P, "DATA", Path(self.tmp.name))
        patch.start()
        self.addCleanup(patch.stop)
        self.d = P.dossier("essai")
        self.d.mkdir()
        P.ecrire_json(self.d / "meta.json", F.meta_essai())
        P.ecrire_json(self.d / "transcript.json", F.transcript_essai())
        P.ecrire_json(self.d / "notes.json", F.notes_essai())
        self.appels = []

    def appel(self, systeme, entree, schema):
        self.appels.append((systeme, entree, schema))
        return F.resume_essai()

    def test_resume_cache_reutilise(self):
        premier = S.generer_resume("essai", appel=self.appel)
        second = S.generer_resume("essai", appel=self.appel)
        self.assertEqual(len(self.appels), 1)
        self.assertEqual(premier, second)
        cache = P.lire_json(self.d / "resume.json")
        self.assertEqual(set(cache), {"empreinte", "genere", "resume"})
        self.assertEqual(cache["empreinte"], S.empreinte(F.transcript_essai(), F.notes_essai()))
        self.assertEqual(cache["resume"], second)

    def test_resume_regenere_si_note_change(self):
        S.generer_resume("essai", appel=self.appel)
        notes = F.notes_essai()
        notes["commentaires"][0]["texte"] += " (modifié)"
        P.ecrire_json(self.d / "notes.json", notes)
        S.generer_resume("essai", appel=self.appel)
        self.assertEqual(len(self.appels), 2)
        self.assertIn("(modifié)", self.appels[1][1])

    def test_resume_filtre_formules(self):
        S.generer_resume("essai", appel=self.appel)
        ecrit = P.lire_json(self.d / "resume.json")["resume"]
        originaux = [f["original"] for f in ecrit["formules"]]
        # l'inventée (absente du transcript) et celle à 999 s (hors de la durée 184,7 s) sont retirées
        self.assertEqual(originaux, ["One in one. That's guaranteed."])

    def test_resume_sans_notes_ni_cache_corrompu(self):
        (self.d / "notes.json").unlink()
        (self.d / "resume.json").write_text("{pas du json", encoding="utf-8")
        S.generer_resume("essai", appel=self.appel)
        self.assertEqual(len(self.appels), 1)
        self.assertEqual(P.lire_json(self.d / "resume.json")["empreinte"], S.empreinte(F.transcript_essai(), {}))
        self.assertIn("aucune", self.appels[0][1])  # pas de remarque : le modèle le lit

    def test_resume_appel_recoit_systeme_entree_et_schema(self):
        S.generer_resume("essai", appel=self.appel)
        systeme, entree, schema = self.appels[0]
        self.assertEqual(systeme, S.systeme_resume())
        self.assertIs(schema, S.SCHEMA_RESUME)
        self.assertIn("[00:12]", entree)
        self.assertIn("Preuve concrète : l'empreinte digitale.", entree)

    def test_resume_appel_recoit_la_liste_des_secteurs_donnee(self):
        S.generer_resume("essai", appel=self.appel, secteurs=["Tag de Marie", "IA"])
        self.assertIn("# Tags Secteur existants : Tag de Marie, IA\n", self.appels[0][1])

    def test_resume_sans_liste_propose_celle_du_code(self):
        S.generer_resume("essai", appel=self.appel)
        self.assertIn("# Tags Secteur existants : " + ", ".join(S.SECTEURS) + "\n", self.appels[0][1])

    def test_resume_appel_recoit_les_marques_existantes(self):
        S.generer_resume("essai", appel=self.appel, marques=["Marque Essai", "Autre"])
        self.assertIn("# Marques existantes : Marque Essai, Autre\n", self.appels[0][1])

    def test_resume_garde_les_secteurs_du_modele(self):
        S.generer_resume("essai", appel=self.appel)
        self.assertEqual(P.lire_json(self.d / "resume.json")["resume"]["secteurs"], ["E-commerce", "Formation"])

    def test_resume_reconcilie_la_casse_des_secteurs_une_fois_contre_la_liste_recue(self):
        """Le résumé gardé et rendu dit les tags comme la base : la fiche lit la même chose."""
        def appel(systeme, entree, schema):
            return {**F.resume_essai(), "secteurs": ["e-commerce", "FORMATION", "Pizza", "Burger"]}

        rendu = S.generer_resume("essai", appel=appel, secteurs=["Formation", "E-commerce", "IA"])
        self.assertEqual(rendu["secteurs"], ["E-commerce", "Formation", "Pizza"])     # un seul tag nouveau
        self.assertEqual(P.lire_json(self.d / "resume.json")["resume"]["secteurs"], ["E-commerce", "Formation", "Pizza"])

    def test_resume_deja_garde_est_aussi_reconcilie_sans_nouvel_appel(self):
        """Marie change la casse d'un tag entre deux rangements : le cache suit, sans refaire le résumé."""
        def appel(systeme, entree, schema):
            return {**F.resume_essai(), "secteurs": ["e-commerce", "formation"]}

        S.generer_resume("essai", appel=appel, secteurs=["e-commerce", "formation"])
        rendu = S.generer_resume("essai", appel=self.appel, secteurs=["Formation", "E-commerce"])
        self.assertEqual(self.appels, [])
        self.assertEqual(rendu["secteurs"], ["E-commerce", "Formation"])

    def test_resume_sans_secteurs_est_incomplet(self):
        sans = {k: v for k, v in F.resume_essai().items() if k != "secteurs"}
        with self.assertRaises(RuntimeError) as c:
            S.generer_resume("essai", appel=lambda systeme, entree, schema: sans)
        self.assertIn("secteurs", str(c.exception))
        self.assertFalse((self.d / "resume.json").exists())

    def test_resume_appel_par_defaut_passe_par_claude_json(self):
        vu = {}

        def faux_claude_json(systeme, entree, schema, travail, effort="low", delai=420, essais=2):
            vu.update(systeme=systeme, schema=schema, effort=effort, delai=delai,
                      travail=Path(travail), existait=Path(travail).is_dir())
            return F.resume_essai()

        with mock.patch.object(P, "claude_json", faux_claude_json):
            S.generer_resume("essai")
        self.assertEqual((vu["effort"], vu["delai"]), ("medium", 600))
        self.assertEqual(vu["systeme"], S.systeme_resume())
        self.assertIs(vu["schema"], S.SCHEMA_RESUME)
        self.assertTrue(vu["existait"])
        self.assertTrue(vu["travail"].name.startswith("resume-vsl-"))
        self.assertFalse(vu["travail"].exists())  # le dossier de travail disparaît après l'appel

    def test_resume_echec_de_l_appel_n_ecrit_rien(self):
        def en_echec(systeme, entree, schema):
            raise RuntimeError("claude a dépassé 600 s et a été arrêté")
        with self.assertRaises(RuntimeError):
            S.generer_resume("essai", appel=en_echec)
        self.assertFalse((self.d / "resume.json").exists())


    def test_resume_incomplet_n_est_pas_mis_en_cache(self):
        for incomplet in ({}, None, {k: v for k, v in F.resume_essai().items() if k != "faits"}):
            with self.subTest(incomplet=incomplet):
                with self.assertRaises(RuntimeError) as c:
                    S.generer_resume("essai", appel=lambda systeme, entree, schema: incomplet)
                self.assertIn("incomplet", str(c.exception))
                self.assertFalse((self.d / "resume.json").exists())


class TestGenererResumeV3(unittest.TestCase):
    """Les contrôles du résumé v3 dans `generer_resume`, la landing, l'ancien cache et le journal."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patch = mock.patch.object(P, "DATA", Path(self.tmp.name))
        patch.start()
        self.addCleanup(patch.stop)
        self.d = P.dossier("essai")
        self.d.mkdir()
        P.ecrire_json(self.d / "meta.json", F.meta_essai())
        P.ecrire_json(self.d / "transcript.json", F.transcript_essai())
        P.ecrire_json(self.d / "notes.json", F.notes_essai())
        self.appels, self.reponse = [], F.resume_essai
        journal = mock.patch.object(P, "journaliser")
        self.journal = journal.start()
        self.addCleanup(journal.stop)

    def appel(self, systeme, entree, schema):
        self.appels.append((systeme, entree, schema))
        return self.reponse()

    def poser_la_landing(self, notes=None):
        (self.d / "landing").mkdir()
        P.ecrire_json(self.d / "landing" / "landing.json", F.landing_essai())
        if notes is not None:
            P.ecrire_json(self.d / "notes.json", notes)

    def test_sans_landing_le_schema_et_le_systeme_sont_ceux_de_base(self):
        S.generer_resume("essai", appel=self.appel)
        systeme, entree, schema = self.appels[0]
        self.assertIs(schema, S.SCHEMA_RESUME)
        self.assertEqual(systeme, S.systeme_resume())
        self.assertNotIn("Landing", entree)

    def test_les_listes_de_remarques_sont_controlees_et_leur_t_est_celui_de_la_remarque(self):
        def reponse():
            return {**F.resume_essai(),
                    "a_reprendre": [{"t": 1, "texte": "choc immédiat"}, {"t": 2, "texte": "Une invention du modèle"}],
                    "decisions": [{"t": 3, "texte": "Le prix arrive ici"}]}
        self.reponse = reponse
        resume = S.generer_resume("essai", appel=self.appel)
        self.assertEqual(resume["a_reprendre"], [{"t": 0.0, "texte": "choc immédiat"}])
        self.assertEqual(resume["decisions"], [{"t": 50, "texte": "Le prix arrive ici"}])
        self.assertEqual(P.lire_json(self.d / "resume.json")["resume"]["a_reprendre"], resume["a_reprendre"])

    def test_les_phrases_qui_attribuent_une_opinion_sont_retirees_du_resume_garde(self):
        def reponse():
            return {**F.resume_essai(), "pourquoi_ca_marche": "Marie juge le début intéressant. Le choc ouvre.",
                    "formules": [{**F.resume_essai()["formules"][0], "pourquoi": "Selon Marie, c'est calme. Évident."}]}
        self.reponse = reponse
        resume = S.generer_resume("essai", appel=self.appel)
        self.assertEqual(resume["pourquoi_ca_marche"], "Le choc ouvre.")
        self.assertEqual(resume["formules"][0]["pourquoi"], "Évident.")
        self.assertEqual(P.lire_json(self.d / "resume.json")["resume"]["pourquoi_ca_marche"], "Le choc ouvre.")

    def test_le_copywriter_et_les_fragments_qui_renversent_le_sens_sont_retires_du_resume_garde(self):
        def reponse():
            return {**F.resume_essai(),
                    "pourquoi_ca_marche": "Le copywriter trouve le début intéressant. Le choc ouvre.",
                    "a_imiter_quand": "L'utilisateur juge la chute forte. Il aime l'ouverture. Le prospect doute : il trouve cher.",
                    "a_reprendre": [{"t": 50, "texte": "reprendre"},                      # « Le prix arrive ici, après toute… »
                                    {"t": 50, "texte": "le prix arrive ici"}]}
        self.reponse = reponse
        resume = S.generer_resume("essai", appel=self.appel)
        self.assertEqual(resume["pourquoi_ca_marche"], "Le choc ouvre.")
        self.assertEqual(resume["a_imiter_quand"], "Le prospect doute : il trouve cher.")
        self.assertEqual(resume["a_reprendre"], [{"t": 50.0, "texte": "Le prix arrive ici"}])    # la casse de la remarque
        self.journal.assert_called_once()
        self.assertIn("1 dans les listes de remarques", self.journal.call_args[0][1])
        self.assertIn("3 phrases", self.journal.call_args[0][1])

    def test_ce_qui_est_retire_est_compte_dans_le_journal(self):
        def reponse():
            return {**F.resume_essai(), "a_reprendre": [{"t": 1, "texte": "invention"}],
                    "pourquoi_ca_marche": "Marie juge ça fort. Un choc."}
        self.reponse = reponse
        S.generer_resume("essai", appel=self.appel)
        self.journal.assert_called_once()
        source, brut = self.journal.call_args[0]
        self.assertEqual(source, "résumé")
        self.assertIn("2 éléments retirés", brut)
        self.assertIn("1 dans les listes de remarques", brut)
        self.assertIn("1 phrase", brut)

    def test_rien_a_retirer_rien_dans_le_journal(self):
        S.generer_resume("essai", appel=self.appel)
        self.journal.assert_not_called()

    def test_avec_landing_le_modele_recoit_son_texte_son_schema_et_sa_consigne(self):
        self.poser_la_landing()
        self.reponse = F.resume_avec_landing
        S.generer_resume("essai", appel=self.appel)
        systeme, entree, schema = self.appels[0]
        self.assertEqual(systeme, S.systeme_resume(True))
        self.assertEqual(schema, S.schema_resume(True))
        self.assertIn(F.texte_landing_essai(), entree)

    def test_les_valeurs_de_la_landing_sont_verifiees_contre_la_page(self):
        self.poser_la_landing()

        def reponse():
            resume = F.resume_avec_landing()
            resume["landing"]["prix"] = "Seulement 47 € une fois."
            return resume
        self.reponse = reponse
        resume = S.generer_resume("essai", appel=self.appel)
        self.assertEqual(resume["landing"]["prix"], "non dit sur la page")
        self.assertEqual(resume["landing"]["garantie"], "Garantie 30 jours satisfait ou remboursé")
        self.journal.assert_called_once()
        self.assertIn("1 dans la landing", self.journal.call_args[0][1])

    def test_un_resume_sans_le_champ_landing_est_incomplet_quand_la_landing_existe(self):
        self.poser_la_landing()
        with self.assertRaises(RuntimeError) as c:
            S.generer_resume("essai", appel=self.appel)     # la réponse n'a pas `landing`
        self.assertIn("landing", str(c.exception))
        self.assertFalse((self.d / "resume.json").exists())

    def test_un_champ_landing_sans_landing_est_ecarte(self):
        self.reponse = F.resume_avec_landing
        resume = S.generer_resume("essai", appel=self.appel)
        self.assertNotIn("landing", resume)
        self.assertNotIn("landing", P.lire_json(self.d / "resume.json")["resume"])

    def test_annoter_la_landing_refait_le_resume(self):
        self.poser_la_landing()
        self.reponse = F.resume_avec_landing
        S.generer_resume("essai", appel=self.appel)
        S.generer_resume("essai", appel=self.appel)
        self.assertEqual(len(self.appels), 1)                       # rien n'a changé : le cache sert
        P.ecrire_json(self.d / "notes.json", F.notes_landing_essai())
        S.generer_resume("essai", appel=self.appel)
        self.assertEqual(len(self.appels), 2)

    def test_capturer_la_landing_apres_coup_refait_le_resume(self):
        S.generer_resume("essai", appel=self.appel)
        self.poser_la_landing()
        self.reponse = F.resume_avec_landing
        resume = S.generer_resume("essai", appel=self.appel)
        self.assertEqual(len(self.appels), 2)
        self.assertIn("landing", resume)

    def test_un_ancien_resume_de_version_2_est_refait(self):
        ancien = {k: v for k, v in F.resume_essai().items() if k not in S.LISTES_REMARQUES}
        # l'empreinte d'avant : même contenu, version 2
        with mock.patch.object(S, "VERSION_RESUME", 2):
            cle = S.empreinte(F.transcript_essai(), F.notes_essai())
        P.ecrire_json(self.d / "resume.json", {"empreinte": cle, "genere": "2026-11-20T10:00:00", "resume": ancien})
        resume = S.generer_resume("essai", appel=self.appel)
        self.assertEqual(len(self.appels), 1)                       # l'empreinte de la v3 n'est pas celle de la v2
        self.assertEqual(resume["a_reprendre"], F.resume_essai()["a_reprendre"])
        self.assertEqual(P.lire_json(self.d / "resume.json")["empreinte"], S.empreinte(F.transcript_essai(), F.notes_essai()))

    def test_une_landing_sans_texte_n_est_pas_une_landing(self):
        (self.d / "landing").mkdir()
        P.ecrire_json(self.d / "landing" / "landing.json", {"pages": [{"h": 900}], "textes": []})
        S.generer_resume("essai", appel=self.appel)
        self.assertIs(self.appels[0][2], S.SCHEMA_RESUME)


class TestSchemaResume(unittest.TestCase):
    def test_schema_resume_forme(self):
        sch = S.SCHEMA_RESUME
        champs = ["titre_court", "faits", "analyse", "tags", "secteurs", "structure", "formules",
                  "pourquoi_ca_marche", "a_imiter_quand", "a_reprendre", "a_eviter", "decisions"]
        self.assertEqual(list(sch["properties"]), champs)
        self.assertEqual(sch["required"], champs)
        faits = sch["properties"]["faits"]
        cles = ["marque", "offre", "prix", "garantie", "duree_offre", "appel_action"]
        self.assertEqual(list(faits["properties"]), cles)
        self.assertEqual(faits["required"], cles)
        for fait in faits["properties"].values():
            self.assertEqual(fait["required"], ["valeur", "t"])
        analyse = sch["properties"]["analyse"]
        self.assertEqual(analyse["required"], ["thematique", "secteur", "mecanisme", "angle", "cible"])
        self.assertEqual(sch["properties"]["formules"]["items"]["required"], ["t", "original", "traduction", "pourquoi"])
        self.assertEqual(sch["properties"]["structure"]["items"]["required"], ["debut", "fin", "etape", "resume"])

    def test_resume_essai_respecte_le_schema(self):
        """La fixture a la forme exacte que le modèle doit rendre : mêmes clés, à chaque niveau."""
        def cles(schema, valeur, chemin="résumé"):
            if schema.get("type") == "object":
                self.assertEqual(set(valeur), set(schema["properties"]), chemin)
                for k, sous in schema["properties"].items():
                    cles(sous, valeur[k], f"{chemin}.{k}")
            elif schema.get("type") == "array":
                for i, v in enumerate(valeur):
                    cles(schema["items"], v, f"{chemin}[{i}]")
        cles(S.SCHEMA_RESUME, F.resume_essai())


if __name__ == "__main__":
    unittest.main()
