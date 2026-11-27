"""Tests des routes vidéo d'app.py : les prises envoyées par morceaux, la bibliothèque, les fichiers servis.

Un vrai serveur local (port libre choisi par le système, jamais 8777) sur un P.DATA jetable : rien ne touche au
vrai data/. Les morceaux sont de vrais MP4 fragmentés (`fmp4_essai`), et l'appel au Finder est simulé.
"""
import io
import json
import socket
import subprocess
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from unittest import mock

import app
import enregistrements as EN
import pipeline as P
from tests import fixtures as F
from tests.test_enregistrements import en_trois, fmp4_essai, prise_finie, reculer_vu
from tests.test_swipe import IDENT, donnees_temporaires

ARRETE = ("Cet enregistrement s'est arrêté (l'app a été coupée trop longtemps) : "
          "ce qui a été reçu est gardé dans Mes vidéos.")
INTROUVABLE = "Cette vidéo n'existe plus : recharge la liste."
RANGEMENT = "Le rangement tourne déjà : attends qu'il finisse."
OCCUPE = "Un enregistrement tourne déjà sur cette analyse. Si tu viens de recharger la page, attends une minute."
ILLISIBLE = ("La liste de tes vidéos est illisible. Tes vidéos sont toujours sur ce Mac : "
             "ne supprime rien et demande à Claude de la réparer.")


class ServeurEssai(unittest.TestCase):
    """Un serveur local sur un P.DATA jetable (analyse « essai »), et de quoi l'appeler."""

    def setUp(self):
        self.d = donnees_temporaires(self)
        patch = mock.patch.object(app.Gestionnaire, "log_message", lambda *a, **k: None)
        patch.start()
        self.addCleanup(patch.stop)
        self.serveur = ThreadingHTTPServer(("127.0.0.1", 0), app.Gestionnaire)
        self.serveur.daemon_threads = True
        self.fil = threading.Thread(target=self.serveur.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        self.fil.start()
        self.addCleanup(self.arreter)
        self.port = self.serveur.server_address[1]
        self.ouvreur = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def arreter(self):
        self.serveur.shutdown()
        self.serveur.server_close()
        self.fil.join(5)

    def requete(self, methode, chemin, donnees=None, entetes=None):
        """(code, octets, entêtes de la réponse)."""
        requete = urllib.request.Request(f"http://127.0.0.1:{self.port}{chemin}", data=donnees, method=methode,
                                         headers=entetes or {})
        try:
            with self.ouvreur.open(requete, timeout=10) as r:
                return r.status, r.read(), r.headers
        except urllib.error.HTTPError as e:
            with e:
                return e.code, e.read(), e.headers

    def appeler(self, methode, chemin, corps=None):
        """(code, JSON de la réponse). `corps` est envoyé en JSON."""
        donnees = None if corps is None else json.dumps(corps).encode("utf-8")
        code, octets, _ = self.requete(methode, chemin, donnees, {"Content-Type": "application/json"})
        return code, json.loads(octets)

    def morceau(self, n, piste, i, octets):
        code, reponse, _ = self.requete("PUT", f"/api/analyses/{IDENT}/videos/{n}/{piste}?i={i}", octets,
                                        {"Content-Type": "application/octet-stream"})
        return code, json.loads(reponse)

    def creer(self, mode="onglet", pistes=("ecran",)):
        code, reponse = self.appeler("POST", f"/api/analyses/{IDENT}/videos", {"mode": mode, "pistes": list(pistes)})
        self.assertEqual(code, 201, reponse)
        return reponse["video"]

    def envoyer_tout(self, n=1, piste="ecran"):
        for i, m in enumerate(en_trois(fmp4_essai())):
            self.assertEqual(self.morceau(n, piste, i, m), (200, {"suivant": i + 1}))

    def videos(self):
        return self.appeler("GET", f"/api/analyses/{IDENT}/videos")[1]["videos"]


class TestListeEtCreation(ServeurEssai):
    def test_liste_vide_puis_une_prise(self):
        self.assertEqual(self.appeler("GET", f"/api/analyses/{IDENT}/videos"), (200, {"videos": []}))
        v = self.creer("onglet", ["ecran", "camera"])
        self.assertEqual((v["n"], v["etat"], v["principale"]), (1, "enregistrement", "ecran"))
        self.assertEqual(set(v["pistes"]), {"ecran", "camera"})
        liste = self.videos()
        self.assertEqual([x["n"] for x in liste], [1])
        self.assertEqual(liste[0]["taille"], 0)   # `lister` ajoute la taille des MP4

    def test_liste_d_une_analyse_inconnue_404(self):
        code, corps = self.appeler("GET", "/api/analyses/n-existe-pas/videos")
        self.assertEqual((code, corps), (404, {"erreur": "analyse introuvable"}))

    def test_creer_sur_une_analyse_inconnue_404(self):
        code, corps = self.appeler("POST", "/api/analyses/n-existe-pas/videos", {"mode": "camera", "pistes": ["camera-seule"]})
        self.assertEqual((code, corps), (404, {"erreur": "Cette analyse n'existe plus."}))

    def test_mode_ou_pistes_invalides_400(self):
        chemin = f"/api/analyses/{IDENT}/videos"
        invalides = [
            {"mode": "tele", "pistes": ["ecran"]},
            {"mode": "onglet", "pistes": ["camera"]},            # la piste principale manque
            {"mode": "camera", "pistes": ["ecran"]},
            {"mode": "onglet", "pistes": ["ecran", "ecran"]},
            {"mode": "onglet", "pistes": ["ecran", "../meta"]},
            {"mode": "onglet", "pistes": "ecran"},               # pas une liste
            {"mode": "onglet", "pistes": None},
            {"mode": "onglet"},
            {"pistes": ["ecran"]},
            {"mode": ["onglet"], "pistes": ["ecran"]},
            {},
        ]
        for corps in invalides:
            code, reponse = self.appeler("POST", chemin, corps)
            self.assertEqual(code, 400, corps)
            self.assertTrue(reponse["erreur"], corps)
        code, reponse = self.appeler("POST", chemin, {"mode": "tele", "pistes": ["ecran"]})
        self.assertEqual(reponse["erreur"], "Mode d'enregistrement inconnu : choisis l'onglet, l'écran entier ou la caméra.")
        code, reponse = self.appeler("POST", chemin, {"mode": "onglet", "pistes": ["camera"]})
        self.assertEqual(reponse["erreur"], "Pistes invalides pour le mode « onglet » : il faut au moins « ecran ».")
        self.assertEqual(self.videos(), [])   # rien n'a été créé

    def test_corps_qui_n_est_pas_un_objet_json_400(self):
        chemin = f"/api/analyses/{IDENT}/videos"
        for brut in (b"[1, 2]", b"pas du json", b"\xff\xfe"):
            code, corps, _ = self.requete("POST", chemin, brut)
            self.assertEqual((code, json.loads(corps)), (400, {"erreur": "Demande mal formée."}), brut)
        self.assertEqual(self.videos(), [])

    def test_deux_prises_meme_analyse_409(self):
        self.creer()
        code, corps = self.appeler("POST", f"/api/analyses/{IDENT}/videos", {"mode": "onglet", "pistes": ["ecran"]})
        self.assertEqual((code, corps), (409, {"erreur": OCCUPE}))
        self.assertEqual([x["n"] for x in self.videos()], [1])   # la 2e n'a rien créé

    def test_une_nouvelle_prise_est_permise_apres_la_fin_de_la_premiere(self):
        self.creer()
        self.assertEqual(self.appeler("POST", f"/api/analyses/{IDENT}/videos/1/finir")[0], 200)
        self.assertEqual(self.creer()["n"], 2)

    def test_une_route_inconnue_404(self):
        base = f"/api/analyses/{IDENT}/videos"
        self.creer()
        for methode, chemin in (("PUT", base), ("DELETE", base), ("GET", base + "/1"), ("POST", base + "/1"),
                                ("POST", base + "/1/inconnue"), ("GET", base + "/1/vivant"),
                                ("PUT", base + "/abc"), ("POST", base + "/abc/finir")):
            self.assertEqual(self.appeler(methode, chemin)[0], 404, (methode, chemin))


class TestMorceaux(ServeurEssai):
    def test_morceaux_recus_dans_l_ordre(self):
        self.creer()
        self.envoyer_tout()
        part = EN.dossier_video(IDENT, 1) / "ecran.part"
        self.assertEqual(part.read_bytes(), fmp4_essai())   # écrits à la suite, octet pour octet
        self.assertEqual(self.videos()[0]["pistes"]["ecran"]["morceaux"], 3)

    def test_deux_pistes_ont_chacune_leur_compte(self):
        self.creer("onglet", ["ecran", "camera"])
        self.envoyer_tout(piste="ecran")
        self.assertEqual(self.morceau(1, "camera", 0, b"abc"), (200, {"suivant": 1}))
        pistes = self.videos()[0]["pistes"]
        self.assertEqual((pistes["ecran"]["morceaux"], pistes["camera"]["morceaux"]), (3, 1))

    def test_un_morceau_renvoye_est_ignore_et_dit_ou_en_est_le_serveur(self):
        self.creer()
        self.envoyer_tout()
        self.assertEqual(self.morceau(1, "ecran", 0, b"x"), (200, {"suivant": 3}))
        self.assertEqual((EN.dossier_video(IDENT, 1) / "ecran.part").read_bytes(), fmp4_essai())

    def test_morceau_hors_d_ordre_409(self):
        self.creer()
        self.assertEqual(self.morceau(1, "ecran", 2, b"abc"), (409, {"erreur": "Morceau hors d'ordre."}))
        self.assertEqual(self.videos()[0]["pistes"]["ecran"]["morceaux"], 0)

    def test_morceau_apres_la_fin_409(self):
        self.creer()
        self.envoyer_tout()
        self.assertEqual(self.appeler("POST", f"/api/analyses/{IDENT}/videos/1/finir")[0], 200)
        self.assertEqual(self.morceau(1, "ecran", 3, b"abc"), (409, {"erreur": ARRETE}))

    def test_morceau_d_une_prise_perimee_409(self):
        """Le Mac a dormi : la prise a été terminée à la lecture de la liste, le navigateur doit s'arrêter."""
        self.creer()
        self.envoyer_tout()
        reculer_vu(IDENT, 1, 120)
        self.assertEqual(self.videos()[0]["etat"], "interrompue")
        self.assertEqual(self.morceau(1, "ecran", 3, b"abc"), (409, {"erreur": ARRETE}))

    def test_piste_inconnue_ou_chemin_piege_404(self):
        self.creer()   # mode onglet, piste ecran seule
        meta = (self.d / "meta.json").read_bytes()
        # Le serveur refuse le nom avant d'appeler le module : le chemin n'est jamais construit avec lui.
        with mock.patch.object(EN, "ajouter_morceau") as ajout:
            for piste in ("..%2Fmeta.json", "autre", "..", "ecran.part", "meta.json", "ecran.mp4"):
                code, corps = self.morceau(1, piste, 0, b"abc")
                self.assertEqual((code, corps), (404, {"erreur": "Piste inconnue pour cet enregistrement."}), piste)
        ajout.assert_not_called()
        self.assertEqual((self.d / "meta.json").read_bytes(), meta)
        self.assertEqual(sorted(p.name for p in EN.dossier_video(IDENT, 1).iterdir()), [])   # aucun fichier créé
        self.assertEqual(self.videos()[0]["pistes"], {"ecran": {"morceaux": 0, "octets": 0}})

    def test_piste_connue_mais_absente_de_la_prise_404(self):
        self.creer("onglet", ["ecran"])   # sans caméra
        for piste in ("camera", "camera-seule"):
            self.assertEqual(self.morceau(1, piste, 0, b"abc"),
                             (404, {"erreur": "Piste inconnue pour cet enregistrement."}), piste)
        self.assertEqual(self.videos()[0]["pistes"], {"ecran": {"morceaux": 0, "octets": 0}})

    def test_numero_de_prise_invalide_ou_inconnu_404(self):
        self.creer()
        for n in ("abc", "1x", "-1", "1.5", "%C2%B2", "%D9%A1", "9" * 40):   # ² et ١ sont des « chiffres » pour str.isdigit
            self.assertEqual(self.morceau(n, "ecran", 0, b"abc")[0], 404, n)
        self.assertEqual(self.morceau(99, "ecran", 0, b"abc"), (404, {"erreur": INTROUVABLE}))

    def test_numero_de_morceau_absent_ou_invalide_400(self):
        self.creer()
        for requete in ("", "?i=", "?i=abc", "?i=-1", "?i=1.5", "?autre=0", "?i=" + "9" * 40):
            code, corps, _ = self.requete("PUT", f"/api/analyses/{IDENT}/videos/1/ecran{requete}", b"abc")
            self.assertEqual((code, json.loads(corps)), (400, {"erreur": "Numéro de morceau invalide."}), requete)
        self.assertEqual(self.videos()[0]["pistes"]["ecran"]["morceaux"], 0)

    def test_morceau_d_une_analyse_inconnue_404(self):
        code, corps, _ = self.requete("PUT", "/api/analyses/n-existe-pas/videos/1/ecran?i=0", b"abc")
        self.assertEqual(code, 404)

    def test_morceau_trop_lourd_413(self):
        self.creer()
        with mock.patch.object(EN, "MORCEAU_MAX", 10):
            self.assertEqual(self.morceau(1, "ecran", 0, b"x" * 11), (413, {"erreur": "Morceau trop lourd."}))
            self.assertEqual(self.morceau(1, "ecran", 0, b"x" * 10), (200, {"suivant": 1}))   # la limite est permise
        self.assertEqual((EN.dossier_video(IDENT, 1) / "ecran.part").read_bytes(), b"x" * 10)

    def test_morceau_coupe_en_route_400_et_rien_n_est_compte(self):
        """Le navigateur annonce 100 octets et la connexion tombe après 10 : le morceau n'est pas gardé."""
        self.creer()
        with socket.create_connection(("127.0.0.1", self.port), timeout=10) as s:
            s.sendall(f"PUT /api/analyses/{IDENT}/videos/1/ecran?i=0 HTTP/1.1\r\nHost: 127.0.0.1:{self.port}\r\n"
                      "Content-Length: 100\r\n\r\n".encode() + b"x" * 10)
            s.shutdown(socket.SHUT_WR)
            reponse = b""
            while bloc := s.recv(4096):
                reponse += bloc
        self.assertIn(b" 400 ", reponse.split(b"\r\n")[0])
        self.assertIn("Morceau incomplet : renvoie-le.".encode(), reponse)
        self.assertEqual(self.videos()[0]["pistes"]["ecran"], {"morceaux": 0, "octets": 0})
        # le renvoi du même morceau, entier, est accepté
        self.assertEqual(self.morceau(1, "ecran", 0, b"x" * 100), (200, {"suivant": 1}))

    def test_morceau_sans_taille_annoncee_411(self):
        """Un corps sans Content-Length (envoi par blocs) serait lu comme un morceau vide : il est refusé."""
        self.creer()
        with socket.create_connection(("127.0.0.1", self.port), timeout=10) as s:
            s.sendall(f"PUT /api/analyses/{IDENT}/videos/1/ecran?i=0 HTTP/1.1\r\nHost: 127.0.0.1:{self.port}\r\n"
                      "Transfer-Encoding: chunked\r\n\r\n3\r\nabc\r\n0\r\n\r\n".encode())
            s.shutdown(socket.SHUT_WR)
            reponse = b""
            while bloc := s.recv(4096):
                reponse += bloc
        self.assertIn(b" 411 ", reponse.split(b"\r\n")[0])
        self.assertEqual(self.videos()[0]["pistes"]["ecran"], {"morceaux": 0, "octets": 0})   # aucun morceau vide compté

    def test_disque_plein_donne_un_message_qui_dit_quoi_faire(self):
        self.creer()
        with mock.patch.object(EN, "ajouter_morceau", side_effect=OSError(28, "No space left on device")), \
                mock.patch("sys.stderr", new_callable=io.StringIO):
            code, corps = self.morceau(1, "ecran", 0, b"abc")
        self.assertEqual((code, corps), (500, {"erreur": "Le disque est peut-être plein : libère de la place, puis réessaie."}))

    def test_un_fichier_introuvable_cote_systeme_n_est_pas_une_prise_introuvable(self):
        """Seul le FileNotFoundError du module (sans code d'erreur) dit « cette vidéo n'existe plus » ; celui du
        système (un fichier qui disparaît en route) donne le message du disque, sans montrer de chemin."""
        self.creer()
        erreur = FileNotFoundError(2, "No such file or directory", "/Users/marie/secret/ecran.part")
        with mock.patch.object(EN, "ajouter_morceau", side_effect=erreur), \
                mock.patch("sys.stderr", new_callable=io.StringIO) as journal:
            code, corps = self.morceau(1, "ecran", 0, b"abc")
        self.assertEqual((code, corps), (500, {"erreur": "Le disque est peut-être plein : libère de la place, puis réessaie."}))
        self.assertIn("/Users/marie/secret/ecran.part", journal.getvalue())   # le détail reste dans le terminal


class TestPeremptionEtDeuxiemePrise(ServeurEssai):
    def test_une_prise_perimee_ne_ressuscite_pas_quand_une_deuxieme_a_demarre(self):
        """Le Mac a dormi : A est périmée, Marie en lance une B (201), puis l'onglet de A se réveille et renvoie
        un morceau. A est arrêtée (409, le navigateur s'arrête), il n'y a jamais deux prises en cours."""
        self.creer()
        self.envoyer_tout()
        reculer_vu(IDENT, 1, EN.PERIME + 1)
        self.assertEqual(self.creer()["n"], 2)
        self.assertEqual(self.morceau(1, "ecran", 3, b"tardif"), (409, {"erreur": ARRETE}))
        self.assertEqual(self.appeler("POST", f"/api/analyses/{IDENT}/videos/1/vivant"), (409, {"erreur": ARRETE}))
        self.assertEqual([(v["n"], v["etat"]) for v in self.videos()], [(1, "interrompue"), (2, "enregistrement")])
        self.assertTrue((EN.dossier_video(IDENT, 1) / "ecran.mp4").is_file())   # le début de A est gardé et lisible
        self.assertEqual((EN.dossier_video(IDENT, 1) / "ecran.mp4").read_bytes()[4:8], b"ftyp")
        code, corps = self.appeler("POST", f"/api/analyses/{IDENT}/videos", {"mode": "onglet", "pistes": ["ecran"]})
        self.assertEqual((code, corps), (409, {"erreur": OCCUPE}))

    def test_une_prise_perimee_seule_reprend_vie(self):
        self.creer()
        self.envoyer_tout()
        reculer_vu(IDENT, 1, EN.PERIME + 1)
        self.assertEqual(self.morceau(1, "ecran", 3, b"tardif"), (200, {"suivant": 4}))   # personne d'autre n'a démarré
        self.assertEqual(self.videos()[0]["etat"], "enregistrement")


class TestRefusAvecUnVraiMorceau(ServeurEssai):
    """Un morceau pèse environ 1 Mo. Un refus qui part sans lire le corps ferait réinitialiser la connexion : le
    navigateur verrait une coupure réseau au lieu du code, et renverrait le même morceau en boucle. Le corps est
    donc toujours lu avant la réponse, quel que soit le refus."""

    UN_MO = b"x" * 1_000_000

    def verifier(self, chemin, code, message):
        for _ in range(3):   # la coupure dépend d'une course entre l'envoi et la fermeture : plusieurs essais
            recu, octets, _ = self.requete("PUT", f"/api/analyses/{IDENT}/videos{chemin}", self.UN_MO)
            self.assertEqual((recu, json.loads(octets)), (code, {"erreur": message}), chemin)

    def test_refus_de_prise_inconnue_ou_arretee(self):
        self.creer()
        self.verifier("/99/ecran?i=0", 404, INTROUVABLE)
        self.verifier("/1/ecran?i=2", 409, "Morceau hors d'ordre.")
        self.appeler("POST", f"/api/analyses/{IDENT}/videos/1/finir")
        self.verifier("/1/ecran?i=0", 409, ARRETE)

    def test_refus_de_piste_inconnue(self):
        self.creer()
        for piste in ("autre", "..%2Fmeta.json", "ecran.part"):
            self.verifier(f"/1/{piste}?i=0", 404, "Piste inconnue pour cet enregistrement.")
        self.verifier("/1/camera?i=0", 404, "Piste inconnue pour cet enregistrement.")   # connue, absente de la prise

    def test_refus_de_numero_de_morceau_invalide(self):
        self.creer()
        for requete in ("", "?i=abc", "?i=-1", "?i=" + "9" * 40):
            self.verifier(f"/1/ecran{requete}", 400, "Numéro de morceau invalide.")
        self.assertEqual(self.videos()[0]["pistes"]["ecran"], {"morceaux": 0, "octets": 0})

    def test_refus_de_route_inconnue(self):
        self.creer()
        for chemin in ("/abc/ecran?i=0", "/1/ecran/en-trop?i=0", "/1x?i=0", ""):
            self.verifier(chemin, 404, "action inconnue")

    def test_un_morceau_trop_lourd_est_refuse_et_la_connexion_se_ferme(self):
        self.creer()
        with mock.patch.object(EN, "MORCEAU_MAX", 10):
            code, octets, entetes = self.requete("PUT", f"/api/analyses/{IDENT}/videos/1/ecran?i=0", b"x" * 11)
        self.assertEqual((code, json.loads(octets)), (413, {"erreur": "Morceau trop lourd."}))
        self.assertEqual(entetes["Connection"], "close")
        self.assertEqual(self.videos()[0]["pistes"]["ecran"], {"morceaux": 0, "octets": 0})


class TestVivantEtFin(ServeurEssai):
    def test_vivant_repousse_la_peremption(self):
        self.creer()
        reculer_vu(IDENT, 1, 50)
        self.assertEqual(self.appeler("POST", f"/api/analyses/{IDENT}/videos/1/vivant"), (200, {"ok": True}))
        self.assertLess(time.time() - P.lire_json(self.d / "videos.json")["videos"][0]["vu"], 5)   # `vu` est reparti à zéro
        self.assertEqual(self.videos()[0]["etat"], "enregistrement")   # 50 s + le signe de vie : toujours en cours

    def test_vivant_d_une_prise_arretee_409(self):
        self.creer()
        reculer_vu(IDENT, 1, 120)
        self.videos()   # termine la prise périmée
        self.assertEqual(self.appeler("POST", f"/api/analyses/{IDENT}/videos/1/vivant"), (409, {"erreur": ARRETE}))

    def test_vivant_d_une_prise_inconnue_404(self):
        self.assertEqual(self.appeler("POST", f"/api/analyses/{IDENT}/videos/9/vivant"), (404, {"erreur": INTROUVABLE}))

    def test_finir_rend_la_prise_a_decider_avec_ses_fichiers(self):
        self.creer()
        self.envoyer_tout()
        code, corps = self.appeler("POST", f"/api/analyses/{IDENT}/videos/1/finir")
        self.assertEqual(code, 200)
        v = corps["video"]
        self.assertEqual((v["n"], v["etat"], v["erreur"]), (1, "a_decider", ""))
        self.assertGreater(v["duree"], 1)
        dossier = EN.dossier_video(IDENT, 1)
        self.assertTrue((dossier / "ecran.mp4").is_file())
        self.assertTrue((dossier / "vignette.jpg").is_file())
        self.assertFalse((dossier / "ecran.part").exists())
        self.assertEqual(self.appeler("POST", f"/api/analyses/{IDENT}/videos/1/finir")[1]["video"]["etat"], "a_decider")

    def test_finir_une_prise_sans_image_la_rend_interrompue(self):
        self.creer()
        code, corps = self.appeler("POST", f"/api/analyses/{IDENT}/videos/1/finir")
        self.assertEqual(code, 200)
        self.assertEqual((corps["video"]["etat"], corps["video"]["erreur"]), ("interrompue", EN.AUCUNE_IMAGE))

    def test_finir_une_prise_inconnue_404(self):
        self.assertEqual(self.appeler("POST", f"/api/analyses/{IDENT}/videos/9/finir"), (404, {"erreur": INTROUVABLE}))


class TestCorpsInattendu(ServeurEssai):
    """Un appel qui n'attend pas de corps en reçoit parfois un (le front passe ses options à fetch) : il est lu et
    jeté, sinon la connexion se ferme avec des octets non lus et le navigateur peut perdre la réponse."""

    def test_un_gros_corps_sur_une_route_sans_corps_ne_coupe_pas_la_reponse(self):
        self.creer()
        corps = b"x" * 3_000_000
        for _ in range(3):
            code, octets, _ = self.requete("POST", f"/api/analyses/{IDENT}/videos/1/vivant", corps)
            self.assertEqual((code, json.loads(octets)), (200, {"ok": True}))
        code, octets, _ = self.requete("DELETE", f"/api/analyses/{IDENT}/videos/9", corps)
        self.assertEqual((code, json.loads(octets)), (404, {"erreur": INTROUVABLE}))
        with mock.patch.object(app.subprocess, "run"):
            code, octets, _ = self.requete("POST", f"/api/analyses/{IDENT}/videos/1/dossier", corps)
        self.assertEqual((code, json.loads(octets)), (200, {"ok": True}))
        code, octets, _ = self.requete("POST", f"/api/analyses/{IDENT}/videos/1/finir", corps)
        self.assertEqual(code, 200)


class TestModifier(ServeurEssai):
    def chemin(self, n=1):
        return f"/api/analyses/{IDENT}/videos/{n}"

    def test_titre_et_case_dans_le_swipe(self):
        prise_finie()
        code, corps = self.appeler("PUT", self.chemin(), {"titre": "  Ma prise  ", "dans_swipe": False})
        self.assertEqual(code, 200)
        self.assertEqual((corps["video"]["titre"], corps["video"]["dans_swipe"], corps["video"]["etat"]),
                         ("Ma prise", False, "a_decider"))
        self.assertEqual(self.videos()[0]["titre"], "Ma prise")   # enregistré, pas seulement répondu
        code, corps = self.appeler("PUT", self.chemin(), {"titre": "   "})
        self.assertEqual(corps["video"]["titre"], "Ma prise")     # un titre vide garde l'ancien
        for rien in ({}, {"titre": None, "dans_swipe": None, "garder": None}):    # rien demandé, rien changé
            code, corps = self.appeler("PUT", self.chemin(), rien)
            self.assertEqual((code, corps["video"]["titre"], corps["video"]["dans_swipe"], corps["video"]["etat"]),
                             (200, "Ma prise", False, "a_decider"))

    def test_garder_une_prise_finie(self):
        prise_finie()
        code, corps = self.appeler("PUT", self.chemin(), {"garder": True})
        self.assertEqual((code, corps["video"]["etat"]), (200, "gardee"))
        self.assertEqual([v["etat"] for v in self.videos()], ["gardee"])

    def test_garder_une_prise_en_cours_400(self):
        self.creer()
        code, corps = self.appeler("PUT", self.chemin(), {"garder": True})
        self.assertEqual((code, corps), (400, {"erreur": "Cet enregistrement est en cours : arrête-le avant de le garder."}))
        self.assertEqual(self.videos()[0]["etat"], "enregistrement")

    def test_garder_une_prise_irreparable_400(self):
        self.creer()
        self.appeler("POST", f"/api/analyses/{IDENT}/videos/1/finir")   # aucune image : interrompue, avec une erreur
        code, corps = self.appeler("PUT", self.chemin(), {"garder": True, "titre": "Ne passe pas"})
        self.assertEqual((code, corps), (400, {"erreur": EN.AUCUNE_IMAGE}))
        self.assertNotEqual(self.videos()[0]["titre"], "Ne passe pas")   # refus entier, rien n'est écrit

    def test_corps_aux_types_faux_400(self):
        prise_finie()
        for corps in ({"titre": 5}, {"titre": ["x"]}, {"dans_swipe": "non"}, {"dans_swipe": 0}, {"garder": 1},
                      {"garder": "oui"}):
            code, reponse = self.appeler("PUT", self.chemin(), corps)
            self.assertEqual((code, reponse), (400, {"erreur": "Demande mal formée."}), corps)
        code, corps, _ = self.requete("PUT", self.chemin(), b"[1]")
        self.assertEqual(code, 400)
        self.assertEqual(self.videos()[0]["etat"], "a_decider")

    def test_prise_inconnue_404(self):
        self.assertEqual(self.appeler("PUT", self.chemin(9), {"titre": "x"}), (404, {"erreur": INTROUVABLE}))


class TestSupprimer(ServeurEssai):
    def test_supprimer_efface_la_prise_et_son_dossier(self):
        prise_finie()
        dossier = EN.dossier_video(IDENT, 1)
        self.assertTrue(dossier.is_dir())
        code, corps = self.appeler("DELETE", f"/api/analyses/{IDENT}/videos/1")
        self.assertEqual((code, corps["ok"]), (200, True))
        self.assertFalse(dossier.exists())
        self.assertEqual(self.videos(), [])
        self.assertEqual(self.creer()["n"], 2)   # le numéro n'est pas redonné

    def test_supprimer_refuse_pendant_un_rangement(self):
        prise_finie()
        with mock.patch.object(app.swipe, "rangement_en_cours", return_value=True) as en_cours:
            code, corps = self.appeler("DELETE", f"/api/analyses/{IDENT}/videos/1")
        self.assertEqual((code, corps), (409, {"erreur": RANGEMENT}))
        en_cours.assert_called_with(IDENT)
        self.assertTrue((EN.dossier_video(IDENT, 1) / "ecran.mp4").is_file())   # rien n'est effacé
        self.assertEqual(len(self.videos()), 1)

    def test_supprimer_une_prise_inconnue_404(self):
        self.assertEqual(self.appeler("DELETE", f"/api/analyses/{IDENT}/videos/9"), (404, {"erreur": INTROUVABLE}))


class TestDossier(ServeurEssai):
    def test_dossier_ouvre_le_finder(self):
        prise_finie()
        with mock.patch.object(app.subprocess, "run") as run:
            code, corps = self.appeler("POST", f"/api/analyses/{IDENT}/videos/1/dossier")
        self.assertEqual((code, corps), (200, {"ok": True}))
        run.assert_called_once()
        self.assertEqual(run.call_args.args[0], ["/usr/bin/open", str(EN.dossier_video(IDENT, 1))])
        self.assertEqual(run.call_args.kwargs["timeout"], 10)

    def test_dossier_d_une_prise_inconnue_404_et_rien_ne_s_ouvre(self):
        with mock.patch.object(app.subprocess, "run") as run:
            code, corps = self.appeler("POST", f"/api/analyses/{IDENT}/videos/9/dossier")
        self.assertEqual((code, corps), (404, {"erreur": INTROUVABLE}))
        run.assert_not_called()

    def test_open_qui_echoue_donne_un_message_avec_le_chemin(self):
        prise_finie()
        for erreur in (subprocess.CalledProcessError(1, "open"), subprocess.TimeoutExpired("open", 10), OSError("x")):
            with mock.patch.object(app.subprocess, "run", side_effect=erreur):
                code, corps = self.appeler("POST", f"/api/analyses/{IDENT}/videos/1/dossier")
            self.assertEqual(code, 500, erreur)
            self.assertIn("Ouvre-le à la main", corps["erreur"])
            self.assertIn(str(EN.dossier_video(IDENT, 1)), corps["erreur"])


class TestMedia(ServeurEssai):
    def test_les_fichiers_d_une_prise_sont_servis_avec_la_lecture_par_plages(self):
        prise_finie(pistes=["ecran", "camera"])
        dossier = EN.dossier_video(IDENT, 1)
        types = {"ecran.mp4": "video/mp4", "camera.mp4": "video/mp4", "vignette.jpg": "image/jpeg"}
        for nom, type_ in types.items():
            code, octets, entetes = self.requete("GET", f"/media/{IDENT}/videos/1/{nom}")
            self.assertEqual(code, 200, nom)
            self.assertEqual(octets, (dossier / nom).read_bytes(), nom)
            self.assertEqual(entetes["Content-Type"], type_)
            self.assertEqual(entetes["Accept-Ranges"], "bytes")
        code, octets, entetes = self.requete("GET", f"/media/{IDENT}/videos/1/ecran.mp4", None, {"Range": "bytes=0-9"})
        taille = (dossier / "ecran.mp4").stat().st_size
        self.assertEqual((code, octets, entetes["Content-Range"]),
                         (206, (dossier / "ecran.mp4").read_bytes()[:10], f"bytes 0-9/{taille}"))

    def test_camera_seule_est_servie(self):
        prise_finie(mode="camera")
        code, octets, _ = self.requete("GET", f"/media/{IDENT}/videos/1/camera-seule.mp4")
        self.assertEqual((code, octets), (200, (EN.dossier_video(IDENT, 1) / "camera-seule.mp4").read_bytes()))

    def test_autres_fichiers_chemins_pieges_et_numeros_invalides_404(self):
        prise_finie()
        for chemin in ("1/meta.json", "1/ecran.part", "1/autre.mp4", "1/..%2Fmeta.json", "1/%2E%2E/meta.json",
                       "1/../../meta.json", "abc/ecran.mp4", "-1/ecran.mp4", "01x/ecran.mp4", "1", "1/ecran.mp4/x",
                       "%C2%B2/ecran.mp4", "%D9%A1/ecran.mp4", "9" * 40 + "/ecran.mp4",
                       "9/ecran.mp4", "1/camera.mp4", "1/camera-seule.mp4"):
            code, octets, _ = self.requete("GET", f"/media/{IDENT}/videos/{chemin}")
            self.assertEqual(code, 404, chemin)
        self.assertEqual(self.requete("GET", f"/media/{IDENT}/videos/1/ecran.mp4")[0], 200)

    def test_media_d_une_analyse_inconnue_404(self):
        self.assertEqual(self.requete("GET", "/media/n-existe-pas/videos/1/ecran.mp4")[0], 404)


class TestDisque(ServeurEssai):
    def test_disque_libre(self):
        code, corps = self.appeler("GET", "/api/disque")
        self.assertEqual(code, 200)
        self.assertIsInstance(corps["libre"], int)
        self.assertGreater(corps["libre"], 0)
        with mock.patch.object(EN, "espace_libre", return_value=123):
            self.assertEqual(self.appeler("GET", "/api/disque"), (200, {"libre": 123}))


class TestAnalyses(ServeurEssai):
    def meta_de(self, ident=IDENT):
        liste = self.appeler("GET", "/api/analyses")[1]
        return next(m for m in liste if m["id"] == ident)

    def test_liste_des_analyses_porte_le_resume_des_videos(self):
        self.assertEqual(self.meta_de()["videos"], {"nombre": 0, "duree": 0})
        v = prise_finie()
        self.assertEqual(self.meta_de()["videos"], {"nombre": 1, "duree": v["duree"]})
        self.assertGreater(v["duree"], 1)
        self.assertNotIn("videos", P.lire_json(self.d / "meta.json"))   # le résumé est calculé, jamais écrit dans meta.json
        EN.creer(IDENT, "onglet", ["ecran"])
        self.assertEqual(self.meta_de()["videos"]["nombre"], 1)         # la prise en cours ne compte pas

    def test_la_liste_termine_les_prises_perimees_avant_de_les_compter(self):
        """`lister` avant `resume` : une prise dont l'app s'est arrêtée est lisible et comptée dès la liste."""
        EN.creer(IDENT, "onglet", ["ecran"])
        for i, m in enumerate(en_trois(fmp4_essai())):
            EN.ajouter_morceau(IDENT, 1, "ecran", i, m)
        reculer_vu(IDENT, 1, 120)
        resume = self.meta_de()["videos"]
        self.assertEqual(resume["nombre"], 1)
        self.assertGreater(resume["duree"], 1)
        self.assertEqual(P.lire_json(self.d / "videos.json")["videos"][0]["etat"], "interrompue")

    def test_supprimer_l_analyse_refuse_pendant_un_enregistrement(self):
        self.creer()
        code, corps = self.appeler("DELETE", f"/api/analyses/{IDENT}")
        self.assertEqual((code, corps), (409, {"erreur": "Un enregistrement tourne sur cette analyse : arrête-le d'abord."}))
        self.assertTrue((self.d / "meta.json").is_file())
        self.assertTrue(EN.dossier_video(IDENT, 1).is_dir())   # rien n'est effacé

    def test_supprimer_l_analyse_passe_une_fois_l_enregistrement_fini_et_emporte_les_videos(self):
        self.creer()
        self.assertEqual(self.appeler("POST", f"/api/analyses/{IDENT}/videos/1/finir")[0], 200)
        code, corps = self.appeler("DELETE", f"/api/analyses/{IDENT}")
        self.assertEqual((code, corps["ok"]), (200, True))
        self.assertFalse(self.d.exists())

    def test_supprimer_l_analyse_passe_apres_la_peremption(self):
        """Une prise sans signe de vie depuis plus de PERIME secondes n'empêche plus de supprimer l'analyse."""
        self.creer()
        reculer_vu(IDENT, 1, 120)
        self.assertEqual(self.appeler("DELETE", f"/api/analyses/{IDENT}")[0], 200)


class TestListeIllisible(ServeurEssai):
    """Un videos.json présent mais cassé : la bibliothèque s'affiche quand même, les routes de l'analyse disent ce qui
    ne va pas (409 : le navigateur s'arrête et montre le message, il ne réessaie pas) et rien n'est écrasé."""

    CASSE = b'{"version": 1, "videos": [{"n": 1, "etat": "a_dec'

    def setUp(self):
        super().setUp()
        self.liste = self.d / "videos.json"
        self.liste.write_bytes(self.CASSE)

    def test_la_bibliotheque_s_affiche_et_compte_zero_video_pour_l_analyse_abimee(self):
        autre = P.dossier("autre")
        autre.mkdir()
        P.ecrire_json(autre / "meta.json", {**F.meta_essai(), "id": "autre", "cree": "2026-11-18T09:00:00"})
        v = prise_finie("autre")
        code, liste = self.appeler("GET", "/api/analyses")
        self.assertEqual(code, 200)
        par_id = {m["id"]: m for m in liste}
        self.assertEqual(set(par_id), {IDENT, "autre"})                             # les deux sont listées
        self.assertEqual(par_id[IDENT]["videos"], {"nombre": 0, "duree": 0})
        self.assertEqual(par_id["autre"]["videos"], {"nombre": 1, "duree": v["duree"]})   # l'autre n'est pas touchée
        self.assertEqual(self.liste.read_bytes(), self.CASSE)                       # rien n'est écrasé

    def test_les_routes_de_l_analyse_disent_que_la_liste_est_illisible(self):
        base = f"/api/analyses/{IDENT}/videos"
        appels = {
            "lire": ("GET", base, None),
            "creer": ("POST", base, {"mode": "onglet", "pistes": ["ecran"]}),
            "vivant": ("POST", f"{base}/1/vivant", None),
            "finir": ("POST", f"{base}/1/finir", None),
            "modifier": ("PUT", f"{base}/1", {"titre": "x"}),
            "supprimer": ("DELETE", f"{base}/1", None),
        }
        for nom, (methode, chemin, corps) in appels.items():
            with self.subTest(route=nom):
                self.assertEqual(self.appeler(methode, chemin, corps), (409, {"erreur": ILLISIBLE}))
        code, reponse, _ = self.requete("PUT", f"{base}/1/ecran?i=0", b"abc")
        self.assertEqual((code, json.loads(reponse)), (409, {"erreur": ILLISIBLE}))
        self.assertEqual(self.liste.read_bytes(), self.CASSE)
        self.assertFalse((self.d / "videos").exists())

    def test_supprimer_l_analyse_est_refuse_sans_rien_effacer(self):
        code, corps = self.appeler("DELETE", f"/api/analyses/{IDENT}")
        self.assertEqual((code, corps), (409, {"erreur": ILLISIBLE}))
        self.assertTrue((self.d / "meta.json").is_file())
        self.assertEqual(self.liste.read_bytes(), self.CASSE)

    def test_le_fichier_repare_redonne_les_prises(self):
        self.liste.unlink()
        v = prise_finie()
        bon = self.liste.read_bytes()
        self.liste.write_bytes(self.CASSE)
        self.assertEqual(self.appeler("GET", f"/api/analyses/{IDENT}/videos")[0], 409)
        self.liste.write_bytes(bon)
        code, corps = self.appeler("GET", f"/api/analyses/{IDENT}/videos")
        self.assertEqual((code, [x["n"] for x in corps["videos"]]), (200, [v["n"]]))


if __name__ == "__main__":
    unittest.main()
