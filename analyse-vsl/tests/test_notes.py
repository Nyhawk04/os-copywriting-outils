"""Tests des notes : le lecteur unique, la copie de secours, le numéro de version (`rev`) et les routes.

Rien ne touche au vrai data/ : `P.DATA` est un dossier jetable (analyse « essai »), le serveur est local sur un port
choisi par le système, jamais 8777.
"""
import json
import os
import threading
import unittest
from unittest import mock

import app
import pipeline as P
from tests import fixtures as F
from tests.test_app_enregistrements import ServeurEssai
from tests.test_swipe import IDENT, donnees_temporaires


def ecrire_brut(chemin, texte):
    chemin.write_text(texte, encoding="utf-8")


def notes_avec(texte):
    return {"version": 1, "commentaires": [{"id": "c1", "t": 5, "texte": texte}], "surlignages": [], "objets": []}


class TestLireNotes(unittest.TestCase):
    def setUp(self):
        self.d = donnees_temporaires(self)
        self.chemin = self.d / "notes.json"

    def cotes(self, motif):
        return sorted(p.name for p in self.d.glob(motif))

    def test_un_fichier_sain_est_rendu_tel_quel_avec_rev_zero_quand_il_n_en_a_pas(self):
        notes = P.lire_notes(IDENT)
        self.assertEqual(notes["commentaires"], F.notes_essai()["commentaires"])
        self.assertEqual(notes["rev"], 0)
        self.assertEqual(self.cotes("notes.json.*"), [])

    def test_un_fichier_absent_donne_des_notes_vides_independantes(self):
        self.chemin.unlink()
        a, b = P.lire_notes(IDENT), P.lire_notes(IDENT)
        self.assertEqual((a["commentaires"], a["surlignages"], a["objets"], a["rev"]), ([], [], [], 0))
        a["commentaires"].append("x")   # une lecture ne partage rien avec la suivante
        self.assertEqual(b["commentaires"], [])
        self.assertEqual(P.lire_notes(IDENT)["commentaires"], [])
        self.assertEqual(self.cotes("notes.json.*"), [])

    def test_un_json_illisible_est_mis_de_cote_et_la_copie_de_secours_est_rendue(self):
        P.ecrire_json(self.d / "notes.json.bak", notes_avec("la copie"))
        ecrire_brut(self.chemin, '{"commentaires": [{"id": "c1"')   # coupé net
        notes = P.lire_notes(IDENT)
        self.assertEqual(notes["commentaires"][0]["texte"], "la copie")
        (corrompu,) = self.cotes("notes.json.corrompu-*")
        self.assertEqual((self.d / corrompu).read_text(encoding="utf-8"), '{"commentaires": [{"id": "c1"')
        # notes.json existe de nouveau et se relit tel quel : la lecture suivante ne met plus rien de côté
        self.assertEqual(P.lire_notes(IDENT)["commentaires"][0]["texte"], "la copie")
        self.assertEqual(len(self.cotes("notes.json.corrompu-*")), 1)
        self.assertEqual(json.loads((self.d / "notes.json.bak").read_text(encoding="utf-8"))["commentaires"][0]["texte"],
                         "la copie")   # la copie de secours reste en place

    def test_sans_copie_valide_les_notes_sont_vides_et_le_fichier_abime_est_garde(self):
        ecrire_brut(self.d / "notes.json.bak", "pas du json non plus")
        ecrire_brut(self.chemin, "\x00\x00\x00")
        notes = P.lire_notes(IDENT)
        self.assertEqual((notes["commentaires"], notes["surlignages"], notes["objets"]), ([], [], []))
        (corrompu,) = self.cotes("notes.json.corrompu-*")
        self.assertEqual((self.d / corrompu).read_bytes(), b"\x00\x00\x00")
        self.assertEqual(self.cotes("notes.json.corrompu-*"), [corrompu])

    def test_une_liste_absente_vaut_une_liste_vide_et_le_fichier_n_est_pas_abime(self):
        # « clés absentes = valeurs par défaut » : un notes.json sans l'une des trois listes est lu, jamais mis de côté
        for absente in P.LISTES_NOTES:
            with self.subTest(absente):
                for p in self.d.glob("notes.json.*"):
                    p.unlink()
                brut = {"version": 1, "commentaires": [{"id": "c1", "t": 5, "texte": "gardé"}],
                        "surlignages": [{"cellule": "p1:o"}], "objets": [{"ancre": "p2"}]}
                del brut[absente]
                ecrire_brut(self.chemin, json.dumps(brut))
                avant = self.chemin.read_bytes()
                notes = P.lire_notes(IDENT)
                self.assertEqual(notes[absente], [])
                for autre in set(P.LISTES_NOTES) - {absente}:
                    self.assertEqual(notes[autre], brut[autre])   # les listes présentes sont rendues telles quelles
                self.assertEqual(notes["rev"], 0)
                self.assertEqual(self.cotes("notes.json.*"), [])  # ni .corrompu, ni .recupere
                self.assertFalse(P.notes_recuperees(IDENT))
                self.assertEqual(self.chemin.read_bytes(), avant)   # la lecture ne touche pas au fichier

    def test_un_objet_sans_aucune_liste_est_lu_comme_des_notes_vides(self):
        for texte in ('{}', '{"version": 1, "rev": 3}'):
            with self.subTest(texte):
                for p in self.d.glob("notes.json.*"):
                    p.unlink()
                ecrire_brut(self.chemin, texte)
                notes = P.lire_notes(IDENT)
                self.assertEqual((notes["commentaires"], notes["surlignages"], notes["objets"]), ([], [], []))
                self.assertEqual(notes["rev"], json.loads(texte).get("rev", 0))
                self.assertEqual(self.cotes("notes.json.*"), [])

    def test_une_forme_inattendue_est_abimee_aussi(self):
        # abîmé : pas du JSON, pas un objet, ou l'une des trois clés présente sans être une liste
        for texte in ('[]', '"texte"', '42', 'null',
                      '{"commentaires": [], "surlignages": [], "objets": "non"}',
                      '{"commentaires": {}, "surlignages": [], "objets": []}',
                      '{"commentaires": [], "surlignages": null}'):
            with self.subTest(texte):
                for p in self.d.glob("notes.json.*"):
                    p.unlink()
                ecrire_brut(self.chemin, texte)
                notes = P.lire_notes(IDENT)
                self.assertEqual((notes["commentaires"], notes["surlignages"], notes["objets"]), ([], [], []))
                self.assertEqual(len(self.cotes("notes.json.corrompu-*")), 1)

    def test_une_copie_de_secours_abimee_n_est_pas_rendue(self):
        P.ecrire_json(self.d / "notes.json.bak", {"commentaires": [{"id": "c9", "t": 1, "texte": "x"}],
                                                  "surlignages": "non", "objets": []})   # une clé présente, pas une liste
        ecrire_brut(self.chemin, "{")
        self.assertEqual(P.lire_notes(IDENT)["commentaires"], [])

    def test_une_copie_de_secours_sans_une_liste_est_rendue(self):
        P.ecrire_json(self.d / "notes.json.bak", {"commentaires": [{"id": "c9", "t": 1, "texte": "la copie"}]})
        ecrire_brut(self.chemin, "{")
        notes = P.lire_notes(IDENT)
        self.assertEqual(notes["commentaires"][0]["texte"], "la copie")
        self.assertEqual((notes["surlignages"], notes["objets"]), ([], []))

    def test_deux_fichiers_abimes_de_suite_ne_s_ecrasent_pas(self):
        for contenu in ("{un", "{deux"):
            ecrire_brut(self.chemin, contenu)
            with mock.patch.object(P.time, "strftime", return_value="20261125-120000"):
                P.lire_notes(IDENT)
        contenus = sorted((self.d / n).read_text(encoding="utf-8") for n in self.cotes("notes.json.corrompu-*"))
        self.assertEqual(contenus, ["{deux", "{un"])

    def test_la_reprise_est_signalee_une_seule_fois(self):
        P.ecrire_json(self.d / "notes.json.bak", notes_avec("la copie"))
        self.assertFalse(P.notes_recuperees(IDENT))
        ecrire_brut(self.chemin, "{")
        P.lire_notes(IDENT)            # par exemple la bibliothèque, avant que la page de l'analyse s'ouvre
        P.lire_notes(IDENT)
        self.assertTrue(P.notes_recuperees(IDENT))
        self.assertFalse(P.notes_recuperees(IDENT))

    def test_un_fichier_sain_ne_signale_rien(self):
        P.lire_notes(IDENT)
        self.assertFalse(P.notes_recuperees(IDENT))


class TestEcrireNotes(unittest.TestCase):
    def setUp(self):
        self.d = donnees_temporaires(self)
        self.chemin = self.d / "notes.json"

    def lues(self):
        return json.loads(self.chemin.read_text(encoding="utf-8"))

    def test_chaque_enregistrement_ajoute_un_a_rev(self):
        a = P.ecrire_notes(IDENT, notes_avec("un"))
        b = P.ecrire_notes(IDENT, notes_avec("deux"))
        self.assertEqual((a["rev"], b["rev"]), (1, 2))   # le fichier d'essai n'avait pas de rev : il valait 0
        self.assertEqual(self.lues()["rev"], 2)
        self.assertEqual(self.lues()["commentaires"][0]["texte"], "deux")
        self.assertEqual(self.lues()["version"], 1)
        self.assertRegex(self.lues()["enregistre"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d$")

    def test_la_version_precedente_valide_part_en_copie_de_secours(self):
        P.ecrire_notes(IDENT, notes_avec("un"))
        P.ecrire_notes(IDENT, notes_avec("deux"))
        bak = json.loads((self.d / "notes.json.bak").read_text(encoding="utf-8"))
        self.assertEqual(bak["commentaires"][0]["texte"], "un")
        self.assertEqual(bak["rev"], 1)

    def test_la_premiere_ecriture_sans_fichier_n_a_pas_de_copie(self):
        self.chemin.unlink()
        P.ecrire_notes(IDENT, notes_avec("un"))
        self.assertFalse((self.d / "notes.json.bak").exists())

    def test_rev_attendu_different_leve_un_conflit_et_n_ecrit_rien(self):
        P.ecrire_notes(IDENT, notes_avec("un"))                  # rev 1
        avant = self.chemin.read_bytes()
        voisins = sorted(p.name for p in self.d.glob("notes.json*"))
        with self.assertRaises(P.ConflitNotes) as c:
            P.ecrire_notes(IDENT, notes_avec("deux"), rev=0)
        self.assertEqual(c.exception.notes["rev"], 1)
        self.assertEqual(c.exception.notes["commentaires"][0]["texte"], "un")
        self.assertEqual(self.chemin.read_bytes(), avant)
        self.assertEqual(sorted(p.name for p in self.d.glob("notes.json*")), voisins)   # ni .tmp, ni copie de secours de plus
        self.assertEqual(json.loads((self.d / "notes.json.bak").read_text(encoding="utf-8")).get("rev", 0), 0)   # la copie est restée celle d'avant le rev 1

    def test_rev_attendu_egal_ou_absent_ecrit(self):
        self.assertEqual(P.ecrire_notes(IDENT, notes_avec("un"), rev=0)["rev"], 1)
        self.assertEqual(P.ecrire_notes(IDENT, notes_avec("deux"), rev=1)["rev"], 2)
        self.assertEqual(P.ecrire_notes(IDENT, notes_avec("trois"), rev=None)["rev"], 3)

    def test_un_fichier_abime_n_est_jamais_ecrase_sans_etre_mis_de_cote(self):
        ecrire_brut(self.chemin, "{coupé")
        P.ecrire_notes(IDENT, notes_avec("neuf"))
        (corrompu,) = [p for p in self.d.glob("notes.json.corrompu-*")]
        self.assertEqual(corrompu.read_text(encoding="utf-8"), "{coupé")
        self.assertEqual(self.lues()["commentaires"][0]["texte"], "neuf")

    def test_ecrire_sur_un_fichier_sans_une_liste_ne_le_met_pas_de_cote(self):
        ecrire_brut(self.chemin, json.dumps({"commentaires": [{"id": "c1", "t": 5, "texte": "avant"}], "surlignages": []}))
        avant = self.chemin.read_bytes()
        ecrit = P.ecrire_notes(IDENT, notes_avec("apres"), rev=0)
        self.assertEqual(ecrit["rev"], 1)
        self.assertEqual(list(self.d.glob("notes.json.corrompu-*")), [])
        self.assertEqual((self.d / "notes.json.bak").read_bytes(), avant)   # l'ancien fichier part en copie de secours
        self.assertEqual(self.lues()["objets"], [])

    def test_le_contenu_est_synchronise_sur_le_disque_avant_le_remplacement(self):
        ordre = []
        vrai_fsync, vrai_replace = os.fsync, os.replace
        with mock.patch.object(P.os, "fsync", side_effect=lambda fd: (ordre.append("fsync"), vrai_fsync(fd))[1]), \
                mock.patch.object(P.os, "replace", side_effect=lambda a, b: (ordre.append(f"replace {os.path.basename(b)}"),
                                                                              vrai_replace(a, b))[1]):
            P.ecrire_notes(IDENT, notes_avec("un"))
        self.assertEqual(ordre[ordre.index("replace notes.json") - 1], "fsync")   # juste avant le remplacement
        self.assertFalse((self.d / "notes.json.tmp").exists())

    def test_un_echec_en_cours_d_ecriture_laisse_l_ancien_fichier_intact(self):
        P.ecrire_notes(IDENT, notes_avec("un"))
        avant = self.chemin.read_bytes()
        with mock.patch.object(P.os, "fsync", side_effect=OSError("disque plein")):
            with self.assertRaises(OSError):
                P.ecrire_notes(IDENT, notes_avec("deux"))
        self.assertEqual(self.chemin.read_bytes(), avant)

    def test_une_cle_inconnue_du_client_est_gardee_et_recupere_n_est_jamais_ecrit(self):
        P.ecrire_notes(IDENT, {**notes_avec("un"), "reglage": 3, "recupere": True})
        self.assertEqual(self.lues()["reglage"], 3)
        self.assertNotIn("recupere", self.lues())


class TestRoutesNotes(ServeurEssai):
    def notes(self):
        return self.appeler("GET", f"/api/analyses/{IDENT}/notes")

    def envoyer(self, corps):
        return self.appeler("PUT", f"/api/analyses/{IDENT}/notes", corps)

    def test_get_rend_les_notes_avec_leur_rev_et_sans_recupere(self):
        code, corps = self.notes()
        self.assertEqual(code, 200)
        self.assertEqual(corps["rev"], 0)
        self.assertNotIn("recupere", corps)
        self.assertEqual(corps["commentaires"], F.notes_essai()["commentaires"])

    def test_get_lit_un_fichier_sans_une_liste_sans_le_dire_abime(self):
        ecrire_brut(P.dossier(IDENT) / "notes.json", json.dumps({"commentaires": [{"id": "c1", "t": 5, "texte": "la"}],
                                                                  "surlignages": []}))
        code, corps = self.notes()
        self.assertEqual(code, 200)
        self.assertNotIn("recupere", corps)
        self.assertEqual((corps["commentaires"][0]["texte"], corps["surlignages"], corps["objets"]), ("la", [], []))
        self.assertEqual(list(P.dossier(IDENT).glob("notes.json.*")), [])

    def test_put_sans_rev_est_accepte_comme_avant(self):
        code, corps = self.envoyer(notes_avec("ancienne page"))
        self.assertEqual((code, corps["ok"], corps["rev"]), (200, True, 1))
        self.assertRegex(corps["enregistre"], r"^\d{4}-")
        self.assertEqual(self.notes()[1]["commentaires"][0]["texte"], "ancienne page")

    def test_put_avec_le_rev_lu_est_accepte_et_rend_le_suivant(self):
        rev = self.notes()[1]["rev"]
        code, corps = self.envoyer({**notes_avec("un"), "rev": rev})
        self.assertEqual((code, corps["rev"]), (200, rev + 1))
        code, corps = self.envoyer({**notes_avec("deux"), "rev": rev + 1})
        self.assertEqual((code, corps["rev"]), (200, rev + 2))

    def test_put_avec_un_rev_perime_rend_409_et_n_ecrit_rien(self):
        self.envoyer(notes_avec("onglet B"))                      # rev 1, écrit par « l'autre onglet »
        avant = (P.dossier(IDENT) / "notes.json").read_bytes()
        code, corps = self.envoyer({**notes_avec("onglet A"), "rev": 0})
        self.assertEqual(code, 409)
        self.assertEqual(corps["rev"], 1)
        self.assertEqual(corps["notes"]["commentaires"][0]["texte"], "onglet B")
        self.assertTrue(corps["erreur"])
        self.assertEqual((P.dossier(IDENT) / "notes.json").read_bytes(), avant)

    def test_le_409_dit_aussi_quand_les_notes_viennent_d_etre_reprises(self):
        P.ecrire_json(P.dossier(IDENT) / "notes.json.bak", {**notes_avec("la copie"), "rev": 4})
        ecrire_brut(P.dossier(IDENT) / "notes.json", "{")
        code, corps = self.envoyer({**notes_avec("ma page"), "rev": 9})
        self.assertEqual((code, corps["rev"], corps["recupere"]), (409, 4, True))
        self.assertEqual(corps["notes"]["commentaires"][0]["texte"], "la copie")

    def test_un_rev_qui_n_est_pas_un_entier_est_refuse(self):
        for rev in ("1", 1.5, True, [], {}):
            with self.subTest(rev=rev):
                self.assertEqual(self.envoyer({**notes_avec("x"), "rev": rev})[0], 400)
        self.assertEqual(self.notes()[1]["rev"], 0)

    def test_des_notes_mal_formees_sont_refusees(self):
        for corps in ({"commentaires": []}, {"commentaires": [], "surlignages": [], "objets": 3}, [], "x", None):
            with self.subTest(corps=corps):
                self.assertEqual(self.envoyer(corps)[0], 400)
        self.assertEqual(self.notes()[1]["rev"], 0)

    def test_un_fichier_abime_est_repris_et_signale_une_fois(self):
        self.envoyer(notes_avec("v1"))
        self.envoyer(notes_avec("v2"))                            # la copie de secours porte « v1 »
        ecrire_brut(P.dossier(IDENT) / "notes.json", '{"commentaires": [')
        code, corps = self.notes()
        self.assertEqual(code, 200)
        self.assertTrue(corps["recupere"])
        self.assertEqual(corps["commentaires"][0]["texte"], "v1")
        code, corps = self.notes()
        self.assertNotIn("recupere", corps)
        self.assertEqual(corps["commentaires"][0]["texte"], "v1")
        self.assertEqual(len(list(P.dossier(IDENT).glob("notes.json.corrompu-*"))), 1)

    def test_la_bibliotheque_ne_tombe_pas_sur_un_fichier_abime_et_ne_vole_pas_le_signal(self):
        self.envoyer(notes_avec("v1"))
        self.envoyer(notes_avec("v2"))
        ecrire_brut(P.dossier(IDENT) / "notes.json", "{")
        code, liste = self.appeler("GET", "/api/analyses")
        self.assertEqual(code, 200)
        self.assertEqual(liste[0]["compteurs"]["commentaires"], 1)   # lu dans la copie de secours
        self.assertTrue(self.notes()[1]["recupere"])                 # la page de l'analyse l'apprend quand même

    def test_deux_enregistrements_au_meme_rev_en_meme_temps_un_seul_passe(self):
        rev = self.notes()[1]["rev"]
        resultats = []
        depart = threading.Barrier(8)

        def un_onglet(i):
            depart.wait()
            resultats.append(self.envoyer({**notes_avec(f"onglet {i}"), "rev": rev})[0])

        fils = [threading.Thread(target=un_onglet, args=(i,)) for i in range(8)]
        for f in fils:
            f.start()
        for f in fils:
            f.join(10)
        self.assertEqual(sorted(resultats), [200] + [409] * 7)
        self.assertEqual(self.notes()[1]["rev"], rev + 1)


class TestTousLesLecteursPassentParLireNotes(unittest.TestCase):
    """Un lecteur qui lirait notes.json lui-même ignorerait la copie de secours : on le cherche dans le code."""

    def test_aucun_module_ne_lit_notes_json_en_direct(self):
        import re
        from pathlib import Path
        ici = Path(__file__).resolve().parent.parent
        for source in sorted(ici.glob("*.py")):
            if source.name == "pipeline.py":
                continue
            for i, ligne in enumerate(source.read_text(encoding="utf-8").splitlines(), 1):
                if re.search(r"lire_json\([^)]*notes\.json|open\([^)]*notes\.json|NOTES_VIDES", ligne):
                    self.fail(f"{source.name}:{i} lit notes.json sans passer par lire_notes : {ligne.strip()}")


if __name__ == "__main__":
    unittest.main()
