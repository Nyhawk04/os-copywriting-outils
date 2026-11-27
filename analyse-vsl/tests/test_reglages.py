"""Tests de reglages.py et de la fenêtre Réglages (routes) : ton prénom et le dossier de ton OS Copywriting."""
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

import app
import pipeline as P
import reglages as R
import swipe as S
from tests import fixtures as F


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        for cible, nom, valeur in ((R, "FICHIER", self.tmp / "reglages.json"), (P, "DATA", self.tmp / "data")):
            p = mock.patch.object(cible, nom, valeur)
            p.start()
            self.addCleanup(p.stop)

    def faire_os(self):
        """Un dossier qui ressemble à un OS Copywriting : il a son dossier `swipe`."""
        os_copywriting = self.tmp / "OS-Copywriting"
        (os_copywriting / "swipe").mkdir(parents=True)
        return os_copywriting


class TestFichier(Base):
    def test_sans_fichier_rien_n_est_branche(self):
        self.assertEqual((R.dossier_os(), R.titre_remarques()), (None, "Mes remarques"))
        self.assertIsNone(S.destination())

    def test_fichier_abime_leve_et_enregistrer_repare(self):
        R.FICHIER.write_text("{pas du json")
        with self.assertRaises(RuntimeError):
            R.lire()
        R.ecrire(prenom="Léa")
        self.assertEqual(R.lire()["prenom"], "Léa")

    def test_ecrire_garde_le_reste(self):
        R.ecrire(prenom="Léa")
        R.ecrire(os="/x")
        self.assertEqual((R.lire()["prenom"], R.lire()["os"]), ("Léa", "/x"))

    def test_un_champ_inconnu_n_est_jamais_ecrit(self):
        R.ecrire(prenom="Léa", cle_secrete="x")
        self.assertNotIn("cle_secrete", R.FICHIER.read_text())

    def test_un_chemin_relatif_part_du_dossier_des_reglages(self):
        R.ecrire(os="OS")
        self.assertEqual(R.dossier_os(), self.tmp / "OS")

    def test_titre_des_remarques(self):
        for prenom, attendu in (("Léa", "Remarques de Léa"), ("Alice", "Remarques d'Alice"), ("Élodie", "Remarques d'Élodie")):
            R.ecrire(prenom=prenom)
            self.assertEqual(R.titre_remarques(), attendu)

    def test_consigne_du_resume(self):
        import swipe_resume
        self.assertNotIn("{", swipe_resume.systeme_resume())
        self.assertIn("le copywriter a surlignés", swipe_resume.systeme_resume())
        R.ecrire(prenom="Léa")
        # le prénom n'est plus donné au modèle (ni dans la consigne, ni dans l'entrée) : sans lui, il n'a pas de nom
        # à mettre devant une opinion qui n'est pas celle de l'utilisateur
        self.assertNotIn("Léa", swipe_resume.systeme_resume())
        self.assertNotIn("Léa", swipe_resume.systeme_resume(True))
        self.assertNotIn("{", swipe_resume.systeme_resume(True))


class TestRoutes(Base):
    def setUp(self):
        super().setUp()
        s = ThreadingHTTPServer(("127.0.0.1", 0), app.Gestionnaire)
        s.daemon_threads = True
        threading.Thread(target=s.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
        self.addCleanup(s.server_close)
        self.addCleanup(s.shutdown)
        self.port = s.server_address[1]
        p = mock.patch.object(app.Gestionnaire, "log_message", lambda *a: None)
        p.start()
        self.addCleanup(p.stop)

    def appeler(self, chemin, methode="GET", corps=None, entetes=None):
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{chemin}", method=methode, headers=entetes or {},
                                     data=None if corps is None else json.dumps(corps).encode())
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            with e:
                return e.code, json.loads(e.read())

    def enregistrer(self, **champs):
        return self.appeler("/api/reglages", "POST", champs)

    def test_prenom_et_dossier_os(self):
        os_copywriting = self.faire_os()
        self.assertEqual(self.enregistrer(prenom=" Léa ", os=str(os_copywriting))[0], 200)
        self.assertEqual(self.appeler("/api/reglages")[1], {"prenom": "Léa", "os": str(os_copywriting), "erreur": ""})

    def test_un_dossier_qui_n_est_pas_un_os_ne_change_rien(self):
        self.enregistrer(prenom="Léa")
        for dossier in (str(self.tmp), "relatif/OS", "/nulle/part"):
            code, r = self.enregistrer(prenom="Autre", os=dossier)
            self.assertEqual(code, 400)
            self.assertIn("OS Copywriting", r["erreur"])
        self.assertEqual(R.lire()["prenom"], "Léa")

    def test_vider_le_champ_debranche_l_os(self):
        self.enregistrer(prenom="Léa", os=str(self.faire_os()))
        self.assertEqual(self.enregistrer(prenom="Léa", os="")[0], 200)
        self.assertIsNone(R.dossier_os())

    def test_les_reglages_ne_parlent_que_du_prenom_et_de_l_os(self):
        self.assertEqual(set(self.appeler("/api/reglages")[1]), {"prenom", "os", "erreur"})

    def test_prenom_dangereux(self):
        for prenom in ("a" * 41, "a\nb", "{lui}"):
            self.assertEqual(self.enregistrer(prenom=prenom)[0], 400)

    def test_ranger_sans_dossier_os(self):
        d = P.DATA / "essai"
        d.mkdir(parents=True)
        P.ecrire_json(d / "meta.json", F.meta_essai())
        code, r = self.appeler("/api/analyses/essai/ranger", "POST", {})
        self.assertEqual((code, r["erreur"]), (409, S.RIEN_A_FAIRE))

    def test_une_autre_page_web_ne_pilote_pas_l_app(self):
        for entetes in ({"Origin": "https://mechant.com"}, {"Origin": "null"}, {"Host": f"mechant.com:{self.port}"},
                        {"Host": "127.0.0.1:1"}, {"Origin": f"http://127.0.0.1:{self.port + 1}"}):
            for methode, chemin in (("GET", "/api/analyses"), ("POST", "/api/reglages"), ("PUT", "/api/analyses/x/notes"),
                                    ("DELETE", "/api/analyses/x")):
                corps = None if methode == "GET" else {}
                self.assertEqual(self.appeler(chemin, methode, corps, entetes)[0], 403, (entetes, methode))
        self.assertEqual(self.appeler("/api/reglages", entetes={"Origin": f"http://127.0.0.1:{self.port}"})[0], 200)
        self.assertEqual(self.appeler("/api/reglages", entetes={"Host": f"localhost:{self.port}"})[0], 200)


if __name__ == "__main__":
    unittest.main()
