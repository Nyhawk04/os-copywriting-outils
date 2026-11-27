"""Tests de enregistrements.py : le stockage des prises vidéo envoyées par morceaux par le navigateur.

Rien ne touche au vrai data/ : `P.DATA` est un dossier jetable. Les MP4 d'essai sont de vrais MP4 fragmentés
(le format que produit MediaRecorder dans Chrome), fabriqués par ffmpeg, puis coupés en trois morceaux d'octets.
"""
import functools
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import enregistrements as EN
import pipeline as P

IDENT = "essai"


def donnees_temporaires(test):
    """Un P.DATA jetable avec l'analyse « essai » (un dossier vide : seules les prises y vivent)."""
    tmp = tempfile.TemporaryDirectory()
    test.addCleanup(tmp.cleanup)
    patch = mock.patch.object(P, "DATA", Path(tmp.name))
    patch.start()
    test.addCleanup(patch.stop)
    d = P.dossier(IDENT)
    d.mkdir()
    return d


@functools.lru_cache(maxsize=None)
def fmp4_essai(secondes=2):
    """Un MP4 fragmenté (image + son) comme celui de Chrome : ftyp et moov vides d'abord, des fragments ensuite."""
    with tempfile.TemporaryDirectory() as tmp:
        sortie = Path(tmp) / "essai.mp4"
        P.executer(["ffmpeg", "-nostdin", "-loglevel", "error", "-y",
                    "-f", "lavfi", "-i", f"testsrc=size=320x240:rate=30:duration={secondes}",
                    "-f", "lavfi", "-i", f"sine=frequency=440:duration={secondes}",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                    "-movflags", "frag_keyframe+empty_moov+default_base_moof", "-f", "mp4", str(sortie)], 60)
        return sortie.read_bytes()


def en_trois(octets):
    """Trois morceaux d'octets, coupés n'importe où (comme le fait le réseau, pas comme le fait le MP4)."""
    t = len(octets) // 3
    return [octets[:t], octets[t:2 * t], octets[2 * t:]]


def pistes_de(chemin):
    """Les types de flux (video, audio) qu'ffprobe voit dans le fichier."""
    r = P.executer(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type", "-of", "csv=p=0",
                    str(chemin)], 30)
    return sorted(r.stdout.split())


def reculer_vu(ident, n, secondes):
    """Fait vieillir le dernier signe de vie d'une prise, en réécrivant videos.json."""
    chemin = P.dossier(ident) / "videos.json"
    donnees = P.lire_json(chemin)
    for v in donnees["videos"]:
        if v["n"] == n:
            v["vu"] = time.time() - secondes
    P.ecrire_json(chemin, donnees)


def prise_finie(ident=IDENT, mode="onglet", pistes=None, etat="a_decider"):
    """Une prise complète : créée, 3 morceaux reçus sur chaque piste, terminée. Rend son entrée."""
    pistes = pistes or list(EN.PISTES[mode][:1])
    v = EN.creer(ident, mode, pistes)
    for piste in pistes:
        for i, m in enumerate(en_trois(fmp4_essai())):
            EN.ajouter_morceau(ident, v["n"], piste, i, m)
    return EN.finir(ident, v["n"], etat)


class TestCreer(unittest.TestCase):
    def setUp(self):
        self.d = donnees_temporaires(self)

    def test_creer_donne_un_numero_et_un_titre_par_defaut(self):
        v = EN.creer(IDENT, "onglet", ["ecran", "camera"])
        self.assertEqual(v["n"], 1)
        self.assertEqual(v["etat"], "enregistrement")
        self.assertTrue(v["titre"].startswith("Vidéo du "))
        self.assertIs(v["dans_swipe"], True)
        self.assertEqual(v["principale"], "ecran")
        self.assertEqual(v["pistes"], {"ecran": {"morceaux": 0, "octets": 0}, "camera": {"morceaux": 0, "octets": 0}})
        self.assertEqual(v["erreur"], "")
        self.assertEqual(v["duree"], 0)
        EN.finir(IDENT, 1)
        self.assertEqual(EN.creer(IDENT, "onglet", ["ecran"])["n"], 2)

    def test_un_numero_supprime_n_est_jamais_redonne(self):
        """Le numéro est dans l'URL des fichiers (/media/<id>/videos/<n>/...) : deux contenus ne la partagent jamais."""
        EN.creer(IDENT, "onglet", ["ecran"])
        EN.finir(IDENT, 1)
        EN.creer(IDENT, "onglet", ["ecran"])
        EN.finir(IDENT, 2)
        EN.supprimer(IDENT, 2)
        self.assertEqual(EN.creer(IDENT, "onglet", ["ecran"])["n"], 3)

    def test_supprimer_la_seule_prise_ne_remet_pas_le_compteur_a_un(self):
        EN.creer(IDENT, "onglet", ["ecran"])
        EN.supprimer(IDENT, 1)
        self.assertEqual(EN.creer(IDENT, "onglet", ["ecran"])["n"], 2)

    def test_le_compteur_suivant_est_dans_videos_json_et_survit_aux_ecritures(self):
        EN.creer(IDENT, "onglet", ["ecran"])
        self.assertEqual(P.lire_json(self.d / "videos.json")["suivant"], 2)
        EN.ajouter_morceau(IDENT, 1, "ecran", 0, b"x")
        EN.vivant(IDENT, 1)
        EN.modifier(IDENT, 1, titre="Un titre")
        EN.finir(IDENT, 1)
        EN.lister(IDENT)
        donnees = P.lire_json(self.d / "videos.json")
        self.assertEqual((donnees["version"], donnees["suivant"]), (1, 2))
        EN.supprimer(IDENT, 1)
        donnees = P.lire_json(self.d / "videos.json")
        self.assertEqual((donnees["videos"], donnees["suivant"]), ([], 2))

    def test_un_ancien_videos_json_sans_suivant_part_du_plus_grand_numero(self):
        EN.creer(IDENT, "onglet", ["ecran"])
        EN.finir(IDENT, 1)
        donnees = P.lire_json(self.d / "videos.json")
        del donnees["suivant"]
        donnees["videos"][0]["n"] = 4
        P.ecrire_json(self.d / "videos.json", donnees)
        self.assertEqual(EN.creer(IDENT, "onglet", ["ecran"])["n"], 5)

    def test_le_titre_par_defaut_porte_la_date_et_l_heure(self):
        v = EN.creer(IDENT, "camera", ["camera-seule"])
        self.assertRegex(v["titre"], r"^Vidéo du \d\d/\d\d à \d\d:\d\d$")
        self.assertEqual(v["principale"], "camera-seule")

    def test_la_liste_est_ecrite_dans_videos_json(self):
        EN.creer(IDENT, "onglet", ["ecran"])
        donnees = json.loads((self.d / "videos.json").read_text(encoding="utf-8"))
        self.assertEqual(donnees["version"], 1)
        self.assertEqual([v["n"] for v in donnees["videos"]], [1])
        self.assertAlmostEqual(donnees["videos"][0]["vu"], time.time(), delta=5)

    def test_un_seul_enregistrement_frais_par_analyse(self):
        EN.creer(IDENT, "onglet", ["ecran"])
        with self.assertRaises(EN.Occupe) as e:
            EN.creer(IDENT, "ecran", ["ecran"])
        self.assertEqual(str(e.exception), "Un enregistrement tourne déjà sur cette analyse. "
                                           "Si tu viens de recharger la page, attends une minute.")
        self.assertIsInstance(e.exception, RuntimeError)

    def test_une_autre_analyse_n_est_pas_bloquee(self):
        P.dossier("autre").mkdir()
        EN.creer(IDENT, "onglet", ["ecran"])
        self.assertEqual(EN.creer("autre", "onglet", ["ecran"])["n"], 1)

    def test_mode_ou_pistes_invalides(self):
        with self.assertRaises(ValueError):
            EN.creer(IDENT, "x", ["ecran"])
        with self.assertRaises(ValueError):
            EN.creer(IDENT, "onglet", ["camera"])      # la piste principale (ecran) manque
        with self.assertRaises(ValueError):
            EN.creer(IDENT, "camera", ["ecran"])       # en mode caméra, la seule piste est camera-seule
        with self.assertRaises(ValueError):
            EN.creer(IDENT, "onglet", [])
        with self.assertRaises(ValueError):
            EN.creer(IDENT, "onglet", ["ecran", "ecran"])
        with self.assertRaises(ValueError):
            EN.creer(IDENT, "onglet", ["ecran", "../x"])
        self.assertEqual(EN.lister(IDENT), [])         # aucune prise à moitié créée

    def test_une_analyse_inconnue_est_refusee(self):
        with self.assertRaises(FileNotFoundError):
            EN.creer("n-existe-pas", "onglet", ["ecran"])
        self.assertFalse(P.dossier("n-existe-pas").exists())


class TestMorceaux(unittest.TestCase):
    def setUp(self):
        self.d = donnees_temporaires(self)
        self.v = EN.creer(IDENT, "onglet", ["ecran", "camera"])
        self.m = en_trois(fmp4_essai())

    def part(self, piste="ecran"):
        return EN.dossier_video(IDENT, self.v["n"]) / f"{piste}.part"

    def test_morceau_renvoye_n_est_pas_ecrit_deux_fois(self):
        self.assertEqual(EN.ajouter_morceau(IDENT, 1, "ecran", 0, self.m[0]), 1)
        self.assertEqual(EN.ajouter_morceau(IDENT, 1, "ecran", 1, self.m[1]), 2)
        self.assertEqual(EN.ajouter_morceau(IDENT, 1, "ecran", 1, self.m[1]), 2)   # renvoyé : ignoré
        self.assertEqual(self.part().read_bytes(), self.m[0] + self.m[1])
        piste = EN.lister(IDENT)[0]["pistes"]["ecran"]
        self.assertEqual(piste, {"morceaux": 2, "octets": len(self.m[0]) + len(self.m[1])})

    def test_morceau_en_avance_refuse(self):
        with self.assertRaises(EN.Desordre):
            EN.ajouter_morceau(IDENT, 1, "ecran", 2, self.m[2])
        self.assertFalse(self.part().exists())
        self.assertIsInstance(EN.Desordre("x"), RuntimeError)

    def test_chaque_piste_a_son_propre_compte(self):
        EN.ajouter_morceau(IDENT, 1, "ecran", 0, self.m[0])
        EN.ajouter_morceau(IDENT, 1, "ecran", 1, self.m[1])
        self.assertEqual(EN.ajouter_morceau(IDENT, 1, "camera", 0, self.m[0]), 1)
        self.assertEqual(self.part("camera").read_bytes(), self.m[0])

    def test_morceau_ecrit_mais_non_compte_n_est_pas_double(self):
        """Le serveur a planté entre l'écriture du morceau et celle de videos.json : le renvoi ne fait pas de doublon."""
        EN.ajouter_morceau(IDENT, 1, "ecran", 0, self.m[0])
        with open(self.part(), "ab") as f:
            f.write(self.m[1])                          # écrit, mais videos.json ne le sait pas
        self.assertEqual(EN.ajouter_morceau(IDENT, 1, "ecran", 1, self.m[1]), 2)
        self.assertEqual(self.part().read_bytes(), self.m[0] + self.m[1])

    def test_fichier_plus_court_que_le_compte_est_refuse(self):
        EN.ajouter_morceau(IDENT, 1, "ecran", 0, self.m[0])
        self.part().write_bytes(b"")
        with self.assertRaises(EN.Desordre):
            EN.ajouter_morceau(IDENT, 1, "ecran", 1, self.m[1])

    def test_morceau_apres_arret_refuse(self):
        EN.ajouter_morceau(IDENT, 1, "ecran", 0, self.m[0])
        EN.finir(IDENT, 1)
        with self.assertRaises(EN.Arrete):
            EN.ajouter_morceau(IDENT, 1, "ecran", 1, self.m[1])
        self.assertIsInstance(EN.Arrete("x"), RuntimeError)

    def test_morceau_trop_gros_ou_piste_inconnue(self):
        with mock.patch.object(EN, "MORCEAU_MAX", 10):
            with self.assertRaises(ValueError):
                EN.ajouter_morceau(IDENT, 1, "ecran", 0, b"x" * 11)
        with self.assertRaises(ValueError):
            EN.ajouter_morceau(IDENT, 1, "camera-seule", 0, self.m[0])
        with self.assertRaises(ValueError):
            EN.ajouter_morceau(IDENT, 1, "ecran", -1, self.m[0])
        self.assertFalse(self.part().exists())

    def test_prise_inconnue(self):
        with self.assertRaises(FileNotFoundError):
            EN.ajouter_morceau(IDENT, 99, "ecran", 0, self.m[0])
        with self.assertRaises(FileNotFoundError):
            EN.vivant(IDENT, 99)
        with self.assertRaises(FileNotFoundError):
            EN.finir(IDENT, 99)

    def test_un_morceau_est_un_signe_de_vie(self):
        reculer_vu(IDENT, 1, EN.PERIME + 1)
        EN.ajouter_morceau(IDENT, 1, "ecran", 0, self.m[0])
        self.assertEqual(EN.lister(IDENT)[0]["etat"], "enregistrement")


class TestFinir(unittest.TestCase):
    def setUp(self):
        self.d = donnees_temporaires(self)

    def test_finir_donne_un_mp4_lisible(self):
        v = prise_finie()
        dossier = EN.dossier_video(IDENT, 1)
        self.assertEqual(v["etat"], "a_decider")
        self.assertEqual(v["erreur"], "")
        self.assertTrue((dossier / "ecran.mp4").is_file())
        self.assertFalse((dossier / "ecran.part").exists())
        self.assertLess(abs(v["duree"] - 2), 0.3)
        self.assertGreater(EN.lister(IDENT)[0]["taille"], 0)
        self.assertTrue((dossier / "vignette.jpg").is_file())
        self.assertEqual(pistes_de(dossier / "ecran.mp4"), ["audio", "video"])

    def test_la_prise_terminee_est_ecrite_dans_videos_json(self):
        prise_finie()
        stocke = P.lire_json(self.d / "videos.json")["videos"][0]
        self.assertEqual(stocke["etat"], "a_decider")
        self.assertLess(abs(stocke["duree"] - 2), 0.3)

    def test_deux_pistes_donnent_deux_mp4(self):
        prise_finie(mode="onglet", pistes=["ecran", "camera"])
        dossier = EN.dossier_video(IDENT, 1)
        for nom in ("ecran", "camera"):
            self.assertEqual(pistes_de(dossier / f"{nom}.mp4"), ["audio", "video"])
            self.assertFalse((dossier / f"{nom}.part").exists())
        taille = EN.lister(IDENT)[0]["taille"]
        self.assertEqual(taille, sum((dossier / f"{nom}.mp4").stat().st_size for nom in ("ecran", "camera")))

    def test_la_commande_et_le_delai_de_la_remise_en_forme(self):
        v = EN.creer(IDENT, "onglet", ["ecran"])
        for i, m in enumerate(en_trois(fmp4_essai())):
            EN.ajouter_morceau(IDENT, 1, "ecran", i, m)
        dossier = EN.dossier_video(IDENT, 1)
        with mock.patch.object(P, "executer", wraps=P.executer) as executer:
            EN.finir(IDENT, 1)
        premiere = executer.call_args_list[0]
        self.assertEqual(premiere.args[0], ["ffmpeg", "-nostdin", "-loglevel", "error", "-y",
                                            "-i", str(dossier / "ecran.part"), "-c", "copy",
                                            "-movflags", "+faststart", str(dossier / "ecran.mp4")])
        self.assertEqual(premiere.args[1], 120)        # 3 morceaux : le plancher de 120 s s'applique

    def test_le_delai_suit_la_duree_estimee(self):
        EN.creer(IDENT, "onglet", ["ecran"])
        for i, m in enumerate(en_trois(fmp4_essai())):
            EN.ajouter_morceau(IDENT, 1, "ecran", i, m)
        donnees = P.lire_json(self.d / "videos.json")
        donnees["videos"][0]["pistes"]["ecran"]["morceaux"] = 600      # une prise d'environ 10 minutes
        P.ecrire_json(self.d / "videos.json", donnees)
        with mock.patch.object(P, "executer", wraps=P.executer) as executer:
            EN.finir(IDENT, 1)
        self.assertEqual(executer.call_args_list[0].args[1], 1200)     # 2 x 600 s

    def test_la_vignette_est_une_image_a_une_seconde(self):
        EN.creer(IDENT, "onglet", ["ecran"])
        for i, m in enumerate(en_trois(fmp4_essai())):
            EN.ajouter_morceau(IDENT, 1, "ecran", i, m)
        dossier = EN.dossier_video(IDENT, 1)
        with mock.patch.object(P, "executer", wraps=P.executer) as executer:
            EN.finir(IDENT, 1)
        commande = executer.call_args_list[-1].args[0]
        self.assertEqual(commande[:5], ["ffmpeg", "-nostdin", "-loglevel", "error", "-y"])
        self.assertIn("scale=320:-2", commande)
        self.assertAlmostEqual(float(commande[commande.index("-ss") + 1]), 1, delta=0.1)   # min(1, durée / 2)
        self.assertEqual(commande[-1], str(dossier / "vignette.jpg"))
        self.assertEqual(pistes_de(dossier / "vignette.jpg"), ["video"])

    def test_finir_sans_morceau_ne_lance_pas_ffmpeg(self):
        EN.creer(IDENT, "onglet", ["ecran", "camera"])
        with mock.patch.object(P, "executer", side_effect=AssertionError("pas de ffmpeg")) as executer:
            v = EN.finir(IDENT, 1)
        executer.assert_not_called()
        self.assertEqual(v["etat"], "interrompue")
        self.assertEqual(v["erreur"], "Aucune image reçue : supprime-la.")
        self.assertEqual(EN.lister(IDENT)[0]["etat"], "interrompue")

    def test_une_remise_en_forme_ratee_garde_le_part(self):
        EN.creer(IDENT, "onglet", ["ecran"])
        EN.ajouter_morceau(IDENT, 1, "ecran", 0, b"ceci n'est pas une video")
        v = EN.finir(IDENT, 1)
        dossier = EN.dossier_video(IDENT, 1)
        self.assertEqual(v["etat"], "interrompue")
        self.assertEqual(v["erreur"], "La vidéo n'a pas pu être réparée : ne la supprime pas, le fichier brut est dans "
                                      "le dossier (bouton « Ouvrir le dossier »).")
        self.assertTrue((dossier / "ecran.part").is_file())
        self.assertFalse((dossier / "ecran.mp4").exists())

    def test_une_piste_secondaire_ratee_ne_condamne_pas_la_prise(self):
        """Seule la piste principale est fatale. La caméra à part (40 octets, comme un en-tête sans image) ne se répare
        pas : son .part reste dans le dossier, elle sort de la liste des pistes, et l'écran reste lisible et gardable."""
        EN.creer(IDENT, "onglet", ["ecran", "camera"])
        for i, m in enumerate(en_trois(fmp4_essai())):
            EN.ajouter_morceau(IDENT, 1, "ecran", i, m)
        EN.ajouter_morceau(IDENT, 1, "camera", 0, b"\x00" * 40)
        v = EN.finir(IDENT, 1)
        dossier = EN.dossier_video(IDENT, 1)
        self.assertEqual((v["etat"], v["erreur"]), ("a_decider", ""))
        self.assertGreater(v["duree"], 1)
        self.assertEqual(list(v["pistes"]), ["ecran"])                       # la caméra n'est plus une piste de la prise
        self.assertEqual(pistes_de(dossier / "ecran.mp4"), ["audio", "video"])   # ecran.mp4 est lisible par ffprobe
        self.assertEqual((dossier / "camera.part").read_bytes(), b"\x00" * 40)   # le brut reste pour qui voudra le regarder
        self.assertFalse((dossier / "camera.mp4").exists())
        self.assertTrue((dossier / "vignette.jpg").is_file())
        listee = EN.lister(IDENT)[0]
        self.assertEqual((listee["etat"], list(listee["pistes"])), ("a_decider", ["ecran"]))
        self.assertEqual(listee["taille"], (dossier / "ecran.mp4").stat().st_size)
        self.assertEqual(EN.modifier(IDENT, 1, garder=True)["etat"], "gardee")      # « Garder » n'est pas refusé
        self.assertEqual([g["n"] for g in EN.gardees(IDENT)], [1])

    def test_une_piste_secondaire_qui_leve_une_erreur_de_systeme_ne_condamne_pas_la_prise(self):
        EN.creer(IDENT, "onglet", ["ecran", "camera"])
        for i, m in enumerate(en_trois(fmp4_essai())):
            EN.ajouter_morceau(IDENT, 1, "ecran", i, m)
        EN.ajouter_morceau(IDENT, 1, "camera", 0, b"abc")
        vraie = EN._remettre_en_forme

        def remettre(dossier, piste, morceaux):
            if piste == "camera":
                raise OSError("disque plein")
            return vraie(dossier, piste, morceaux)
        with mock.patch.object(EN, "_remettre_en_forme", remettre):
            v = EN.finir(IDENT, 1)
        self.assertEqual((v["etat"], list(v["pistes"])), ("a_decider", ["ecran"]))
        self.assertTrue((EN.dossier_video(IDENT, 1) / "camera.part").is_file())

    def test_une_principale_ratee_garde_la_camera_brute_aussi(self):
        """Quand la principale rate, rien n'est fait de la caméra : les deux .part restent dans le dossier."""
        EN.creer(IDENT, "onglet", ["ecran", "camera"])
        EN.ajouter_morceau(IDENT, 1, "ecran", 0, b"ceci n'est pas une video")
        for i, m in enumerate(en_trois(fmp4_essai())):
            EN.ajouter_morceau(IDENT, 1, "camera", i, m)
        v = EN.finir(IDENT, 1)
        dossier = EN.dossier_video(IDENT, 1)
        self.assertEqual(v["etat"], "interrompue")
        self.assertTrue((dossier / "ecran.part").is_file())
        self.assertTrue((dossier / "camera.part").is_file())

    def test_finir_deux_fois_ne_refait_rien(self):
        prise_finie()
        with mock.patch.object(P, "executer", side_effect=AssertionError("pas de ffmpeg")):
            v = EN.finir(IDENT, 1, "interrompue")
        self.assertEqual(v["etat"], "a_decider")

    def test_etat_demande_a_finir(self):
        v = prise_finie(etat="interrompue")
        self.assertEqual(v["etat"], "interrompue")
        self.assertEqual(v["erreur"], "")
        EN.creer(IDENT, "onglet", ["ecran"])
        with self.assertRaises(ValueError):
            EN.finir(IDENT, 2, "gardee")        # finir ne pose que « à décider » ou « interrompue »


class TestPeremption(unittest.TestCase):
    def setUp(self):
        self.d = donnees_temporaires(self)
        self.m = en_trois(fmp4_essai())

    def test_prise_perimee_devient_interrompue_et_lisible(self):
        EN.creer(IDENT, "onglet", ["ecran"])
        EN.ajouter_morceau(IDENT, 1, "ecran", 0, self.m[0])
        EN.ajouter_morceau(IDENT, 1, "ecran", 1, self.m[1])
        reculer_vu(IDENT, 1, EN.PERIME + 1)
        self.assertFalse(EN.enregistrement_en_cours(IDENT))
        prises = EN.lister(IDENT)
        self.assertEqual(prises[0]["etat"], "interrompue")
        self.assertEqual(prises[0]["erreur"], "")
        mp4 = EN.dossier_video(IDENT, 1) / "ecran.mp4"
        self.assertEqual(pistes_de(mp4), ["audio", "video"])
        self.assertGreater(prises[0]["duree"], 0)
        self.assertGreater(prises[0]["taille"], 0)
        self.assertFalse(EN.enregistrement_en_cours(IDENT))
        self.assertEqual(EN.creer(IDENT, "onglet", ["ecran"])["n"], 2)

    def test_une_prise_perimee_ne_bloque_pas_la_suivante(self):
        EN.creer(IDENT, "onglet", ["ecran"])
        reculer_vu(IDENT, 1, EN.PERIME + 1)
        self.assertEqual(EN.creer(IDENT, "onglet", ["ecran"])["n"], 2)

    def test_creer_termine_la_prise_perimee_et_son_morceau_tardif_est_refuse(self):
        """A périmée, B créée : A est terminée sous le même verrou que la création de B. Son navigateur, qui se
        réveille, reçoit `Arrete` au lieu de ressusciter A : jamais deux prises « en cours » sur une analyse."""
        EN.creer(IDENT, "onglet", ["ecran"])
        EN.ajouter_morceau(IDENT, 1, "ecran", 0, self.m[0])
        EN.ajouter_morceau(IDENT, 1, "ecran", 1, self.m[1])
        reculer_vu(IDENT, 1, EN.PERIME + 1)
        self.assertEqual(EN.creer(IDENT, "onglet", ["ecran"])["n"], 2)
        with self.assertRaises(EN.Arrete):
            EN.ajouter_morceau(IDENT, 1, "ecran", 2, self.m[2])
        with self.assertRaises(EN.Arrete):
            EN.vivant(IDENT, 1)
        etats = {v["n"]: v["etat"] for v in P.lire_json(self.d / "videos.json")["videos"]}
        self.assertEqual(etats, {1: "interrompue", 2: "enregistrement"})
        self.assertEqual(pistes_de(EN.dossier_video(IDENT, 1) / "ecran.mp4"), ["audio", "video"])   # A reste lisible
        self.assertFalse((EN.dossier_video(IDENT, 1) / "ecran.part").exists())
        with self.assertRaises(EN.Occupe):                  # et B tient la place
            EN.creer(IDENT, "onglet", ["ecran"])

    def test_creer_termine_la_prise_perimee_meme_quand_il_refuse_la_creation(self):
        """Un videos.json qui porte une prise périmée ET une fraîche (état laissé par l'ancien comportement) :
        la création est refusée (la fraîche tient la place), et la périmée est tout de même terminée."""
        EN.creer(IDENT, "onglet", ["ecran"])
        EN.finir(IDENT, 1)
        EN.creer(IDENT, "onglet", ["ecran"])
        donnees = P.lire_json(self.d / "videos.json")
        donnees["videos"][0].update(etat="enregistrement", vu=time.time() - EN.PERIME - 1)
        P.ecrire_json(self.d / "videos.json", donnees)
        with self.assertRaises(EN.Occupe):
            EN.creer(IDENT, "onglet", ["ecran"])
        etats = {v["n"]: v["etat"] for v in P.lire_json(self.d / "videos.json")["videos"]}
        self.assertEqual(etats, {1: "interrompue", 2: "enregistrement"})

    def test_une_prise_perimee_seule_reprend_vie_au_prochain_morceau(self):
        """Le Mac a dormi, personne d'autre n'a rien lancé : le navigateur qui se réveille continue sa prise."""
        EN.creer(IDENT, "onglet", ["ecran"])
        EN.ajouter_morceau(IDENT, 1, "ecran", 0, self.m[0])
        reculer_vu(IDENT, 1, EN.PERIME + 1)
        self.assertEqual(EN.ajouter_morceau(IDENT, 1, "ecran", 1, self.m[1]), 2)
        self.assertTrue(EN.enregistrement_en_cours(IDENT))

    def test_une_prise_fraiche_n_est_pas_touchee(self):
        EN.creer(IDENT, "onglet", ["ecran"])
        reculer_vu(IDENT, 1, EN.PERIME - 10)
        self.assertEqual(EN.lister(IDENT)[0]["etat"], "enregistrement")
        self.assertTrue(EN.enregistrement_en_cours(IDENT))

    def test_prise_perimee_sans_morceau(self):
        EN.creer(IDENT, "onglet", ["ecran"])
        reculer_vu(IDENT, 1, EN.PERIME + 1)
        prise = EN.lister(IDENT)[0]
        self.assertEqual(prise["etat"], "interrompue")
        self.assertEqual(prise["erreur"], "Aucune image reçue : supprime-la.")

    def test_vivant_repousse_la_peremption(self):
        EN.creer(IDENT, "onglet", ["ecran"])
        EN.ajouter_morceau(IDENT, 1, "ecran", 0, self.m[0])
        reculer_vu(IDENT, 1, EN.PERIME + 1)
        EN.vivant(IDENT, 1)
        self.assertEqual(EN.lister(IDENT)[0]["etat"], "enregistrement")
        self.assertTrue(EN.enregistrement_en_cours(IDENT))

    def test_vivant_sur_une_prise_arretee_previent_le_navigateur(self):
        EN.creer(IDENT, "onglet", ["ecran"])
        reculer_vu(IDENT, 1, EN.PERIME + 1)
        EN.lister(IDENT)                                # la prise devient interrompue
        with self.assertRaises(EN.Arrete):
            EN.vivant(IDENT, 1)


class TestModifier(unittest.TestCase):
    def setUp(self):
        self.d = donnees_temporaires(self)

    def test_modifier(self):
        prise_finie()
        self.assertEqual(EN.modifier(IDENT, 1, titre="  Mon titre  ")["titre"], "Mon titre")
        self.assertEqual(EN.modifier(IDENT, 1, titre="")["titre"], "Mon titre")
        self.assertEqual(EN.modifier(IDENT, 1, titre="   ")["titre"], "Mon titre")
        self.assertEqual(EN.modifier(IDENT, 1, titre="x" * 200)["titre"], "x" * EN.TITRE_MAX)
        self.assertIs(EN.modifier(IDENT, 1, dans_swipe=False)["dans_swipe"], False)
        self.assertEqual(EN.modifier(IDENT, 1, titre=None)["titre"], "x" * EN.TITRE_MAX)   # None : on ne touche à rien
        self.assertEqual(EN.lister(IDENT)[0]["etat"], "a_decider")
        v = EN.modifier(IDENT, 1, garder=True)
        self.assertEqual(v["etat"], "gardee")
        self.assertIs(v["dans_swipe"], False)           # garder ne remet pas la case à vrai
        self.assertEqual(P.lire_json(self.d / "videos.json")["videos"][0]["etat"], "gardee")

    def test_garder_une_prise_interrompue(self):
        prise_finie(etat="interrompue")
        self.assertEqual(EN.modifier(IDENT, 1, garder=True)["etat"], "gardee")

    def test_garder_une_prise_en_cours_est_refuse(self):
        EN.creer(IDENT, "onglet", ["ecran"])
        with self.assertRaises(ValueError):
            EN.modifier(IDENT, 1, garder=True)
        self.assertEqual(EN.lister(IDENT)[0]["etat"], "enregistrement")

    def test_garder_une_prise_irreparable_est_refuse(self):
        """Une prise sans vidéo lisible ne devient jamais « Gardée » : le swipe irait chercher un fichier absent."""
        EN.creer(IDENT, "onglet", ["ecran"])
        EN.finir(IDENT, 1)                              # aucune image : interrompue, avec son message
        with self.assertRaises(ValueError) as e:
            EN.modifier(IDENT, 1, garder=True)
        self.assertIn("supprime-la", str(e.exception))
        self.assertEqual(EN.lister(IDENT)[0]["etat"], "interrompue")

    def test_modifier_une_prise_inconnue(self):
        with self.assertRaises(FileNotFoundError):
            EN.modifier(IDENT, 7, titre="x")


class TestSupprimerEtLire(unittest.TestCase):
    def setUp(self):
        self.d = donnees_temporaires(self)

    def test_supprimer_retire_dossier_et_entree(self):
        prise_finie()
        self.assertTrue(EN.dossier_video(IDENT, 1).is_dir())
        EN.supprimer(IDENT, 1)
        self.assertFalse(EN.dossier_video(IDENT, 1).exists())
        self.assertEqual(EN.lister(IDENT), [])
        self.assertEqual(P.lire_json(self.d / "videos.json")["videos"], [])
        with self.assertRaises(FileNotFoundError):
            EN.supprimer(IDENT, 1)

    def test_supprimer_ne_touche_pas_aux_autres_prises(self):
        prise_finie()
        prise_finie()
        EN.supprimer(IDENT, 1)
        self.assertEqual([v["n"] for v in EN.lister(IDENT)], [2])
        self.assertTrue((EN.dossier_video(IDENT, 2) / "ecran.mp4").is_file())

    def test_gardees_donne_le_fichier_principal(self):
        prise_finie(mode="onglet", pistes=["ecran", "camera"])
        prise_finie(mode="camera", pistes=["camera-seule"])
        self.assertEqual(EN.gardees(IDENT), [])         # des prises « à décider » : rien n'est gardé
        EN.modifier(IDENT, 1, titre="Ma vue d'écran", garder=True)
        EN.modifier(IDENT, 2, dans_swipe=False, garder=True)
        g = EN.gardees(IDENT)
        self.assertEqual([x["n"] for x in g], [1, 2])
        self.assertEqual(set(g[0]), {"n", "titre", "duree", "dans_swipe", "chemin", "transcription"})
        self.assertIsNone(g[0]["transcription"])        # jamais transcrite : le rangement n'en dit rien
        self.assertEqual(g[0]["titre"], "Ma vue d'écran")
        self.assertIs(g[0]["dans_swipe"], True)
        self.assertIsInstance(g[0]["chemin"], Path)
        self.assertEqual(g[0]["chemin"].name, "ecran.mp4")
        self.assertTrue(g[0]["chemin"].is_file())
        self.assertLess(abs(g[0]["duree"] - 2), 0.3)
        self.assertEqual(g[1]["chemin"].name, "camera-seule.mp4")
        self.assertIs(g[1]["dans_swipe"], False)

    def test_gardees_ignore_ce_qui_n_est_pas_garde(self):
        prise_finie()
        prise_finie(etat="interrompue")
        EN.creer(IDENT, "onglet", ["ecran"])
        self.assertEqual(EN.gardees(IDENT), [])

    def test_resume_compte_les_prises_finies(self):
        self.assertEqual(EN.resume(IDENT), {"nombre": 0, "duree": 0})
        prise_finie()
        prise_finie()
        EN.modifier(IDENT, 1, garder=True)
        r = EN.resume(IDENT)
        self.assertEqual(r["nombre"], 2)
        self.assertLess(abs(r["duree"] - 4), 0.6)
        EN.creer(IDENT, "onglet", ["ecran"])            # une prise en cours ne compte pas
        self.assertEqual(EN.resume(IDENT)["nombre"], 2)

    def test_resume_compte_aussi_les_prises_interrompues(self):
        prise_finie(etat="interrompue")
        self.assertEqual(EN.resume(IDENT)["nombre"], 1)

    def test_une_analyse_sans_prise(self):
        self.assertEqual(EN.lister(IDENT), [])
        self.assertEqual(EN.gardees(IDENT), [])
        self.assertFalse(EN.enregistrement_en_cours(IDENT))
        self.assertFalse((self.d / "videos.json").exists())     # lire ne crée rien

    def test_dossier_video(self):
        self.assertEqual(EN.dossier_video(IDENT, 3), self.d / "videos" / "3")

    def test_espace_libre_rend_des_octets(self):
        libre = EN.espace_libre()
        self.assertIsInstance(libre, int)
        self.assertGreater(libre, 0)


ILLISIBLE = ("La liste de tes vidéos est illisible. Tes vidéos sont toujours sur ce Mac : "
             "ne supprime rien et demande à Claude de la réparer.")


class TestListeIllisible(unittest.TestCase):
    """Un videos.json absent est une liste vide. Un videos.json présent mais cassé ou de forme inattendue n'est JAMAIS
    lu comme une liste vide : le `creer` suivant l'écraserait, et les prises disparaîtraient de « Mes vidéos » et de
    la fiche sans un mot. Chaque lecture lève une erreur en français, et rien n'est écrit."""

    CASSES = {
        "un JSON coupé": b'{"version": 1, "videos": [{"n": 1, "etat": "a_dec',
        "du texte": b"ceci n'est pas du json",
        "un fichier vide": b"",
        "des octets qui ne sont pas de l'UTF-8": b"\xff\xfe\x00",
        "une liste au lieu d'un objet": b"[]",
        "null": b"null",
        "un objet sans la clé videos": b'{"version": 1}',
        "videos qui n'est pas une liste": b'{"version": 1, "videos": {"n": 1}}',
        "une prise qui n'est pas un objet": b'{"version": 1, "videos": [3]}',
        "une prise sans numéro": b'{"version": 1, "videos": [{"etat": "a_decider"}]}',
        "un numéro de prise qui n'est pas un entier": b'{"version": 1, "videos": [{"n": "1", "etat": "gardee"}]}',
        "un compteur suivant qui n'est pas un entier": b'{"version": 1, "videos": [], "suivant": "deux"}',
    }

    def setUp(self):
        self.d = donnees_temporaires(self)
        self.liste = self.d / "videos.json"

    def casser(self, brut):
        self.liste.write_bytes(brut)

    def test_un_fichier_absent_est_une_liste_vide(self):
        self.assertFalse(self.liste.exists())
        self.assertEqual(EN.lister(IDENT), [])
        self.assertEqual(EN.gardees(IDENT), [])
        self.assertEqual(EN.resume(IDENT), {"nombre": 0, "duree": 0})
        self.assertFalse(EN.enregistrement_en_cours(IDENT))
        self.assertEqual(EN.creer(IDENT, "onglet", ["ecran"])["n"], 1)      # et la première prise s'ouvre

    def test_un_fichier_vide_de_prises_est_une_liste_vide(self):
        """Une liste écrite par l'app, sans prise : valide. Seule la forme inattendue est refusée."""
        self.casser(b'{"version": 1, "videos": [], "suivant": 4}')
        self.assertEqual(EN.lister(IDENT), [])
        self.assertEqual(EN.creer(IDENT, "onglet", ["ecran"])["n"], 4)

    def test_chaque_lecture_leve_une_erreur_en_francais(self):
        lectures = {
            "lister": lambda: EN.lister(IDENT), "gardees": lambda: EN.gardees(IDENT),
            "resume": lambda: EN.resume(IDENT), "enregistrement_en_cours": lambda: EN.enregistrement_en_cours(IDENT),
        }
        for quoi, brut in self.CASSES.items():
            self.casser(brut)
            for nom, lire in lectures.items():
                with self.subTest(fichier=quoi, lecture=nom):
                    with self.assertRaises(EN.ListeIllisible) as e:
                        lire()
                    self.assertEqual(str(e.exception), ILLISIBLE)
                    self.assertIsInstance(e.exception, RuntimeError)

    def test_le_message_dit_quoi_faire_sans_chemin_technique(self):
        self.casser(b"pas du json")
        with self.assertRaises(EN.ListeIllisible) as e:
            EN.lister(IDENT)
        message = str(e.exception)
        for technique in ("videos.json", str(P.DATA), "/", "Traceback", "Expecting", "JSON", "line 1"):
            self.assertNotIn(technique, message)
        self.assertIn("ne supprime rien", message)
        self.assertNotIn("—", message)

    def test_creer_n_ecrase_jamais_un_fichier_illisible(self):
        for quoi, brut in self.CASSES.items():
            self.casser(brut)
            with self.subTest(fichier=quoi):
                with self.assertRaises(EN.ListeIllisible):
                    EN.creer(IDENT, "onglet", ["ecran"])
                self.assertEqual(self.liste.read_bytes(), brut)          # octet pour octet, comme avant
                self.assertFalse((self.d / "videos").exists())            # pas même un dossier de prise
                self.assertEqual([p.name for p in self.d.iterdir()], ["videos.json"])   # ni .tmp ni autre reste

    def test_aucune_ecriture_ne_passe_sur_un_fichier_illisible(self):
        brut = b'{"version": 1, "videos": [{"n": 1, "etat": "a_dec'
        self.casser(brut)
        ecritures = {
            "ajouter_morceau": lambda: EN.ajouter_morceau(IDENT, 1, "ecran", 0, b"abc"),
            "vivant": lambda: EN.vivant(IDENT, 1),
            "finir": lambda: EN.finir(IDENT, 1),
            "modifier": lambda: EN.modifier(IDENT, 1, titre="x"),
            "supprimer": lambda: EN.supprimer(IDENT, 1),
        }
        for nom, ecrire in ecritures.items():
            with self.subTest(ecriture=nom):
                with self.assertRaises(EN.ListeIllisible):
                    ecrire()
                self.assertEqual(self.liste.read_bytes(), brut)
                self.assertEqual([p.name for p in self.d.iterdir()], ["videos.json"])

    def test_les_prises_reviennent_quand_le_fichier_est_repare(self):
        """Rien n'a été perdu : le fichier réparé redonne les prises, et elles étaient bien sur le disque."""
        v = prise_finie()
        bon = self.liste.read_bytes()
        self.casser(b"{")
        with self.assertRaises(EN.ListeIllisible):
            EN.creer(IDENT, "onglet", ["ecran"])
        self.liste.write_bytes(bon)
        self.assertEqual([x["n"] for x in EN.lister(IDENT)], [v["n"]])
        self.assertTrue((EN.dossier_video(IDENT, v["n"]) / "ecran.mp4").is_file())


if __name__ == "__main__":
    unittest.main()
