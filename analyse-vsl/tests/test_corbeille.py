"""Tests de la corbeille : supprimer une analyse ou une prise la déplace dans `data/.corbeille/`, où elle reste sept
jours et d'où on la remet. Aussi : « ça tourne encore » refuse la suppression, et deux « Analyser » dans la même
seconde ne se marchent pas dessus.

Rien ne touche au vrai data/ : `P.DATA` est un dossier jetable ; le serveur est local sur un port choisi par le système.
"""
import json
import os
import re
import sys
import time
import unittest
from unittest import mock

import app
import enregistrements as EN
import pipeline as P
from tests import fixtures as F
from tests.test_app_enregistrements import ServeurEssai
from tests.test_enregistrements import prise_finie
from tests.test_swipe import IDENT, donnees_temporaires

NOM_ANALYSE = re.compile(r"^essai-\d{8}-\d{6}$")
NOM_PRISE = re.compile(r"^prise-essai-1-\d{8}-\d{6}$")


def il_y_a(jours):
    """L'horodatage d'une corbeille d'il y a `jours` jours, au format des noms."""
    return time.strftime("%Y%m%d-%H%M%S", time.localtime(time.time() - jours * 86400))


def corbeille():
    return P.DATA / ".corbeille"


def contenu():
    return sorted(p.name for p in corbeille().iterdir()) if corbeille().exists() else []


class TestSupprimerAnalyse(unittest.TestCase):
    def setUp(self):
        self.d = donnees_temporaires(self)

    def test_supprimer_deplace_le_dossier_dans_la_corbeille_avec_la_date(self):
        nom = P.supprimer(IDENT)
        self.assertRegex(nom, NOM_ANALYSE)
        self.assertFalse(self.d.exists())
        self.assertEqual(contenu(), [nom])
        self.assertTrue((corbeille() / nom / "meta.json").is_file())
        self.assertEqual(P.lire_json(corbeille() / nom / "transcript.json"), F.transcript_essai())

    def test_deplacer_n_est_pas_copier(self):
        """Une vidéo de 3 Go ne se recopie pas : le fichier garde son numéro d'inode, il a seulement changé de dossier."""
        avant = os.stat(self.d / "video.mp4").st_ino
        nom = P.supprimer(IDENT)
        self.assertEqual(os.stat(corbeille() / nom / "video.mp4").st_ino, avant)
        with mock.patch.object(P.shutil, "copytree", side_effect=AssertionError("copie")), \
                mock.patch.object(P.shutil, "copy2", side_effect=AssertionError("copie")):
            self.d.mkdir()
            P.ecrire_json(self.d / "meta.json", F.meta_essai())
            P.supprimer(IDENT)

    def test_une_analyse_qui_n_existe_pas_ne_fait_rien(self):
        self.assertIsNone(P.supprimer("inconnue"))
        self.assertEqual(contenu(), [])

    def test_la_corbeille_n_est_jamais_une_analyse(self):
        P.supprimer(IDENT)
        self.assertEqual(app.liste_analyses(), [])
        self.assertTrue(corbeille().is_dir())

    def test_deux_suppressions_dans_la_meme_seconde_ont_deux_noms(self):
        with mock.patch.object(P.time, "time", return_value=1_800_000_000.0):
            premiere = P.supprimer(IDENT)
            self.d.mkdir()
            P.ecrire_json(self.d / "meta.json", F.meta_essai())
            seconde = P.supprimer(IDENT)
        self.assertNotEqual(premiere, seconde)
        self.assertEqual(len(contenu()), 2)

    def test_la_suppression_est_refusee_pour_un_autre_dossier_que_data(self):
        self.assertIsNone(P.supprimer("../essai"))
        self.assertTrue(self.d.exists())


class TestRestaurer(unittest.TestCase):
    def setUp(self):
        self.d = donnees_temporaires(self)

    def test_restaurer_remet_l_analyse_telle_quelle(self):
        nom = P.supprimer(IDENT)
        P.restaurer_analyse(nom)
        self.assertEqual(P.lire_json(self.d / "meta.json"), F.meta_essai())
        self.assertEqual((self.d / "video.mp4").read_bytes(), b"fausse video")
        self.assertEqual(contenu(), [])
        self.assertEqual([m["id"] for m in app.liste_analyses()], [IDENT])

    def test_restaurer_refuse_si_une_analyse_de_ce_nom_existe(self):
        nom = P.supprimer(IDENT)
        self.d.mkdir()
        P.ecrire_json(self.d / "meta.json", {"id": IDENT, "etape": "pret", "titre": "la nouvelle"})
        with self.assertRaises(P.CorbeilleRefus) as e:
            P.restaurer_analyse(nom)
        self.assertEqual(e.exception.code, 409)
        self.assertEqual(P.lire_json(self.d / "meta.json")["titre"], "la nouvelle")
        self.assertEqual(contenu(), [nom])

    def test_restaurer_un_nom_inconnu_est_un_404(self):
        with self.assertRaises(P.CorbeilleRefus) as e:
            P.restaurer_analyse("essai-20261101-120000")
        self.assertEqual(e.exception.code, 404)

    def test_des_noms_qui_sortent_de_la_corbeille_sont_refuses_et_rien_ne_bouge(self):
        P.supprimer(IDENT)
        (P.DATA / "intact").mkdir()
        (P.DATA / "intact" / "x.txt").write_text("à moi", encoding="utf-8")
        mauvais = ["../intact", "..", ".", "", "/etc", "intact/../..", "essai-20261125-120000/../../intact",
                   "essai-20261125-120000/", "essai-2026112-120000", "essai-20261125-12000a", "essai\n-20261125-120000",
                   ".corbeille", "prise-", "-20261125-120000", "a b-20261125-120000", "é-20261125-120000",
                   "x" * 200 + "-20261125-120000", None, 3, ["essai-20261125-120000"]]
        for nom in mauvais:
            with self.subTest(nom=nom):
                with self.assertRaises(P.CorbeilleRefus) as e:
                    P.restaurer_analyse(nom)
                self.assertEqual(e.exception.code, 400)
        self.assertEqual((P.DATA / "intact" / "x.txt").read_text(encoding="utf-8"), "à moi")
        self.assertEqual(len(contenu()), 1)

    def test_un_lien_symbolique_dans_la_corbeille_n_est_pas_suivi(self):
        corbeille().mkdir()
        (P.DATA / "cible").mkdir()
        (P.DATA / "cible" / "meta.json").write_text("{}", encoding="utf-8")
        os.symlink(P.DATA / "cible", corbeille() / "essai-20261101-120000")
        with self.assertRaises(P.CorbeilleRefus):
            P.restaurer_analyse("essai-20261101-120000")
        self.assertTrue((P.DATA / "cible" / "meta.json").exists())


class TestListerEtVider(unittest.TestCase):
    def setUp(self):
        self.d = donnees_temporaires(self)

    def test_lister_dit_le_nombre_la_taille_et_chaque_element(self):
        self.assertEqual(P.lister_corbeille(), {"elements": [], "nombre": 0, "taille": 0})
        nom = P.supprimer(IDENT)
        liste = P.lister_corbeille()
        self.assertEqual((liste["nombre"], len(liste["elements"])), (1, 1))
        e = liste["elements"][0]
        self.assertEqual((e["nom"], e["type"], e["titre"]), (nom, "analyse", F.meta_essai()["titre"]))
        taille = sum(p.stat().st_size for p in (corbeille() / nom).rglob("*") if p.is_file())
        self.assertEqual((e["taille"], liste["taille"]), (taille, taille))
        self.assertGreater(taille, 0)
        self.assertRegex(e["supprime_le"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d$")

    def test_lister_ignore_ce_qui_n_est_pas_un_nom_de_la_corbeille(self):
        corbeille().mkdir()
        (corbeille() / "LISEZ-MOI").write_text("x", encoding="utf-8")
        (corbeille() / "essai").mkdir()
        self.assertEqual(P.lister_corbeille()["nombre"], 0)

    def test_vider_efface_les_elements_de_la_corbeille_et_rien_d_autre(self):
        P.supprimer(IDENT)
        (corbeille() / "LISEZ-MOI").write_text("x", encoding="utf-8")
        (corbeille() / "autre").mkdir()
        self.assertEqual(P.vider_corbeille(), 1)
        self.assertEqual(contenu(), ["LISEZ-MOI", "autre"])

    def test_vider_une_corbeille_qui_n_existe_pas(self):
        self.assertEqual(P.vider_corbeille(), 0)


class TestPurge(unittest.TestCase):
    def setUp(self):
        self.d = donnees_temporaires(self)
        corbeille().mkdir()

    def faire(self, nom, jours=None):
        (corbeille() / nom).mkdir()
        (corbeille() / nom / "meta.json").write_text("{}", encoding="utf-8")

    def test_ce_qui_a_plus_de_sept_jours_part_le_reste_reste(self):
        for nom in (f"vieille-{il_y_a(8)}", f"recente-{il_y_a(6)}", f"prise-vieille-1-{il_y_a(30)}"):
            self.faire(nom)
        purges = P.purger_corbeille()
        self.assertEqual(sorted(purges), sorted([f"vieille-{il_y_a(8)}", f"prise-vieille-1-{il_y_a(30)}"]))
        self.assertEqual(contenu(), [f"recente-{il_y_a(6)}"])

    def test_l_age_se_lit_dans_le_nom_pas_dans_la_date_du_dossier(self):
        nom = f"vieille-{il_y_a(9)}"
        self.faire(nom)                                       # le dossier vient d'être touché : sa date est celle d'aujourd'hui
        self.assertEqual(P.purger_corbeille(), [nom])

    def test_ce_qui_n_a_pas_un_nom_de_corbeille_n_est_jamais_efface(self):
        self.faire("mes-notes")
        (corbeille() / "vieux-fichier.txt").write_text("x", encoding="utf-8")
        self.assertEqual(P.purger_corbeille(), [])
        self.assertEqual(contenu(), ["mes-notes", "vieux-fichier.txt"])

    def test_un_element_qui_ne_part_pas_n_arrete_pas_la_purge(self):
        premier, second = f"a-{il_y_a(9)}", f"b-{il_y_a(9)}"
        self.faire(premier)
        self.faire(second)
        vrai = P.shutil.rmtree

        def rmtree(chemin, *args, **kwargs):
            if chemin.name == premier:
                raise PermissionError("Operation not permitted")
            return vrai(chemin, *args, **kwargs)

        with mock.patch.object(P.shutil, "rmtree", rmtree), mock.patch.object(sys, "stderr"):
            purges = P.purger_corbeille()
        self.assertEqual(purges, [second])
        self.assertEqual(contenu(), [premier])

    def test_le_demarrage_de_l_app_purge_la_corbeille(self):
        self.faire(f"vieille-{il_y_a(8)}")

        class FauxServeur:
            daemon_threads = False

            def __init__(self, *a, **k):
                pass

            def serve_forever(self):
                raise KeyboardInterrupt

        with mock.patch.object(app, "ThreadingHTTPServer", FauxServeur), mock.patch.object(sys, "argv", ["app.py"]), \
                mock.patch.object(app, "reprendre_interrompues"), mock.patch("builtins.print"):
            app.main()
        self.assertEqual(contenu(), [])


class TestPrises(unittest.TestCase):
    def setUp(self):
        self.d = donnees_temporaires(self)

    def test_supprimer_une_prise_la_deplace_avec_son_entree(self):
        v = prise_finie()
        avant = os.stat(EN.dossier_video(IDENT, v["n"]) / "ecran.mp4").st_ino
        EN.supprimer(IDENT, v["n"])
        (nom,) = contenu()
        self.assertRegex(nom, NOM_PRISE)
        self.assertFalse(EN.dossier_video(IDENT, 1).exists())
        self.assertEqual(EN.lister(IDENT), [])
        self.assertEqual(os.stat(corbeille() / nom / "ecran.mp4").st_ino, avant)   # déplacée, pas copiée
        entree = json.loads((corbeille() / nom / "entree.json").read_text(encoding="utf-8"))
        self.assertEqual((entree["n"], entree["etat"]), (1, "a_decider"))

    def test_restaurer_remet_le_dossier_et_l_entree(self):
        v = prise_finie()
        EN.modifier(IDENT, v["n"], titre="Ma prise", dans_swipe=False, garder=True)
        v = [x for x in EN.lister(IDENT)][0]
        EN.supprimer(IDENT, 1)
        (nom,) = contenu()
        EN.restaurer(nom)
        (retour,) = EN.lister(IDENT)
        self.assertEqual({k: retour[k] for k in ("n", "titre", "etat", "dans_swipe", "duree", "principale")},
                         {k: v[k] for k in ("n", "titre", "etat", "dans_swipe", "duree", "principale")})
        self.assertTrue((EN.dossier_video(IDENT, 1) / "ecran.mp4").is_file())
        self.assertFalse((EN.dossier_video(IDENT, 1) / "entree.json").exists())   # un fichier de la corbeille, pas de la prise
        self.assertEqual(contenu(), [])

    def test_restaurer_garde_la_liste_dans_l_ordre_et_le_compteur_ne_redescend_pas(self):
        prise_finie()
        prise_finie()
        EN.supprimer(IDENT, 1)
        (nom,) = contenu()
        EN.restaurer(nom)
        self.assertEqual([v["n"] for v in EN.lister(IDENT)], [1, 2])
        self.assertEqual(EN.creer(IDENT, "onglet", ["ecran"])["n"], 3)

    def test_restaurer_refuse_quand_l_analyse_n_existe_plus(self):
        prise_finie()
        EN.supprimer(IDENT, 1)
        (nom,) = contenu()
        P.supprimer(IDENT)
        with self.assertRaises(P.CorbeilleRefus) as e:
            EN.restaurer(nom)
        self.assertEqual(e.exception.code, 409)
        self.assertEqual(sorted(p.name for p in corbeille().iterdir() if p.name.startswith("prise-")), [nom])

    def test_restaurer_refuse_quand_ce_numero_est_deja_dans_la_liste(self):
        prise_finie()
        EN.supprimer(IDENT, 1)
        (nom,) = contenu()
        liste = P.lire_json(self.d / "videos.json")
        liste["videos"].append({"n": 1, "etat": "gardee", "titre": "autre", "duree": 1, "erreur": "", "principale": "ecran",
                                "pistes": {}, "dans_swipe": True, "vu": 0, "cree": "", "mode": "onglet"})
        P.ecrire_json(self.d / "videos.json", liste)
        with self.assertRaises(P.CorbeilleRefus) as e:
            EN.restaurer(nom)
        self.assertEqual(e.exception.code, 409)
        self.assertTrue((corbeille() / nom / "ecran.mp4").is_file())

    def test_restaurer_une_prise_dont_la_fiche_manque_est_refuse_sans_rien_deplacer(self):
        prise_finie()
        EN.supprimer(IDENT, 1)
        (nom,) = contenu()
        (corbeille() / nom / "entree.json").unlink()
        with self.assertRaises(P.CorbeilleRefus) as e:
            EN.restaurer(nom)
        self.assertEqual(e.exception.code, 409)
        self.assertTrue((corbeille() / nom / "ecran.mp4").is_file())
        self.assertFalse(EN.dossier_video(IDENT, 1).exists())

    def test_une_prise_sans_aucun_fichier_n_a_rien_a_garder_elle_est_effacee(self):
        v = EN.creer(IDENT, "onglet", ["ecran"])     # annulée avant le premier morceau
        EN.finir(IDENT, v["n"])
        EN.supprimer(IDENT, v["n"])
        self.assertEqual(contenu(), [])
        self.assertFalse(EN.dossier_video(IDENT, v["n"]).exists())
        self.assertEqual(EN.lister(IDENT), [])

    def test_un_nom_de_prise_inconnu_ou_mal_forme_est_refuse(self):
        for nom, code in (("prise-essai-1-20261101-120000", 404), ("prise-essai-x-20261101-120000", 400),
                          ("prise-../essai-1-20261101-120000", 400), ("prise-essai-1", 400)):
            with self.subTest(nom=nom):
                with self.assertRaises(P.CorbeilleRefus) as e:
                    EN.restaurer(nom)
                self.assertEqual(e.exception.code, code)


class TestRoutes(ServeurEssai):
    def corbeille(self):
        return self.appeler("GET", "/api/corbeille")

    def test_supprimer_une_analyse_rend_son_nom_de_corbeille_et_la_retire_de_la_liste(self):
        code, corps = self.appeler("DELETE", f"/api/analyses/{IDENT}")
        self.assertEqual((code, corps["ok"]), (200, True))
        self.assertRegex(corps["corbeille"], NOM_ANALYSE)
        self.assertEqual(self.appeler("GET", "/api/analyses"), (200, []))
        code, liste = self.corbeille()
        self.assertEqual((code, liste["nombre"], liste["elements"][0]["nom"]), (200, 1, corps["corbeille"]))
        self.assertGreater(liste["taille"], 0)

    def test_restaurer_par_la_route(self):
        nom = self.appeler("DELETE", f"/api/analyses/{IDENT}")[1]["corbeille"]
        code, corps = self.appeler("POST", "/api/corbeille/restaurer", {"nom": nom})
        self.assertEqual((code, corps), (200, {"ok": True}))
        self.assertEqual([m["id"] for m in self.appeler("GET", "/api/analyses")[1]], [IDENT])
        self.assertEqual(self.corbeille()[1]["nombre"], 0)

    def test_restaurer_refuse_les_demandes_mal_formees_et_les_noms_dangereux(self):
        nom = self.appeler("DELETE", f"/api/analyses/{IDENT}")[1]["corbeille"]
        for corps in ({}, {"nom": 3}, {"nom": None}, {"nom": ["x"]}, {"nom": ""}, {"nom": "../essai"}, {"nom": ".."},
                      {"nom": f"{nom}/../.."}, {"nom": "/etc/passwd"}):
            with self.subTest(corps=corps):
                self.assertEqual(self.appeler("POST", "/api/corbeille/restaurer", corps)[0], 400)
        self.assertEqual(self.corbeille()[1]["nombre"], 1)
        code, _ = self.appeler("POST", "/api/corbeille/restaurer", {"nom": "essai-20261101-120000"})
        self.assertEqual(code, 404)

    def test_restaurer_une_analyse_deja_recreee_est_un_409(self):
        nom = self.appeler("DELETE", f"/api/analyses/{IDENT}")[1]["corbeille"]
        P.dossier(IDENT).mkdir()
        P.ecrire_json(P.dossier(IDENT) / "meta.json", {"id": IDENT, "etape": "pret"})
        code, corps = self.appeler("POST", "/api/corbeille/restaurer", {"nom": nom})
        self.assertEqual(code, 409)
        self.assertTrue(corps["erreur"])

    def test_vider_par_la_route(self):
        self.appeler("DELETE", f"/api/analyses/{IDENT}")
        code, corps = self.appeler("POST", "/api/corbeille/vider", {})
        self.assertEqual((code, corps), (200, {"ok": True, "supprimes": 1}))
        self.assertEqual(self.corbeille()[1], {"elements": [], "nombre": 0, "taille": 0})

    def test_la_corbeille_ne_repond_qu_aux_pages_de_l_app(self):
        for methode, chemin in (("GET", "/api/corbeille"), ("POST", "/api/corbeille/vider"),
                                ("POST", "/api/corbeille/restaurer")):
            code, _, _ = self.requete(methode, chemin, b"{}" if methode == "POST" else None,
                                      {"Origin": "http://autre-site.example", "Content-Type": "application/json"})
            self.assertEqual(code, 403, (methode, chemin))

    def test_une_route_inconnue_de_la_corbeille_est_un_404(self):
        self.assertEqual(self.appeler("POST", "/api/corbeille/autre", {})[0], 404)
        self.assertEqual(self.appeler("GET", "/api/corbeille/essai")[0], 404)

    def test_supprimer_une_prise_par_la_route_la_met_dans_la_corbeille_et_la_restaure(self):
        prise_finie()
        code, corps = self.appeler("DELETE", f"/api/analyses/{IDENT}/videos/1")
        self.assertEqual((code, corps["ok"]), (200, True))
        self.assertRegex(corps["corbeille"], NOM_PRISE)
        self.assertEqual(self.videos(), [])
        self.assertEqual(self.corbeille()[1]["elements"][0]["type"], "prise")
        self.assertEqual(self.appeler("POST", "/api/corbeille/restaurer", {"nom": corps["corbeille"]}), (200, {"ok": True}))
        self.assertEqual([v["n"] for v in self.videos()], [1])
        self.assertEqual(self.requete("GET", f"/media/{IDENT}/videos/1/ecran.mp4")[0], 200)

    def test_supprimer_une_prise_vide_ne_rend_pas_de_nom_de_corbeille(self):
        v = self.creer()
        self.appeler("POST", f"/api/analyses/{IDENT}/videos/{v['n']}/finir")
        code, corps = self.appeler("DELETE", f"/api/analyses/{IDENT}/videos/{v['n']}")
        self.assertEqual((code, corps), (200, {"ok": True, "corbeille": None}))
        self.assertEqual(self.corbeille()[1]["nombre"], 0)


class TestSuppressionPendantUneAnalyse(ServeurEssai):
    MESSAGE = "L'analyse tourne encore : attends qu'elle finisse."

    def test_aucune_etape_en_cours_ne_se_supprime(self):
        for etape in sorted(app.EN_COURS):
            with self.subTest(etape=etape):
                P.maj_meta(IDENT, etape=etape)
                code, corps = self.appeler("DELETE", f"/api/analyses/{IDENT}")
                self.assertEqual((code, corps), (409, {"erreur": self.MESSAGE}))
                self.assertTrue((P.dossier(IDENT) / "meta.json").is_file())
                self.assertEqual(contenu(), [])

    def test_prete_ou_en_erreur_elle_se_supprime(self):
        P.maj_meta(IDENT, etape="erreur")
        self.assertEqual(self.appeler("DELETE", f"/api/analyses/{IDENT}")[0], 200)
        self.assertEqual(len(contenu()), 1)

    def test_les_quatre_etapes_sont_celles_de_la_progression(self):
        self.assertEqual(app.EN_COURS, {"attente", "telechargement", "transcription", "traduction"})


class TestDeuxAnalyserDansLaMemeSeconde(ServeurEssai):
    def test_deux_liens_identiques_n_ont_pas_le_meme_identifiant(self):
        lien = "https://www.youtube.com/watch?v=abcdefghijk"
        vrai = time.strftime

        def minute_figee(format_, *args):   # l'identifiant d'une analyse = l'heure à la seconde : on la fige
            return "2026-11-25-224311" if format_ == "%Y-%m-%d-%H%M%S" else vrai(format_, *args)

        with mock.patch.object(P.time, "strftime", side_effect=minute_figee), mock.patch.object(app, "lancer_analyse") as lancer:
            a = self.appeler("POST", "/api/analyses", {"url": lien})
            b = self.appeler("POST", "/api/analyses", {"url": lien})
        self.assertEqual((a[0], b[0]), (201, 201))
        self.assertNotEqual(a[1]["id"], b[1]["id"])
        for reponse in (a, b):
            self.assertTrue((P.dossier(reponse[1]["id"]) / "meta.json").is_file())
        self.assertEqual(lancer.call_count, 2)
        self.assertEqual({c.args[0] for c in lancer.call_args_list}, {a[1]["id"], b[1]["id"]})

    def test_reserver_un_identifiant_prend_le_dossier_sans_marcher_sur_un_autre(self):
        with mock.patch.object(P.time, "strftime", return_value="2026-11-25-224311"):
            premier = P.reserver_identifiant("https://x.com/a/status/1234567890")
            P.ecrire_json(P.dossier(premier) / "meta.json", {"id": premier, "titre": "la première"})
            second = P.reserver_identifiant("https://x.com/a/status/1234567890")
        self.assertNotEqual(premier, second)
        self.assertEqual(P.lire_json(P.dossier(premier) / "meta.json")["titre"], "la première")
        self.assertTrue(P.dossier(second).is_dir())
        self.assertRegex(second, r"^[A-Za-z0-9_-]{1,120}$")


if __name__ == "__main__":
    unittest.main()
