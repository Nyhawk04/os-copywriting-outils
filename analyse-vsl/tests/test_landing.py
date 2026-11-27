"""Tests de landing.py et de ses routes. Chrome et node ne sont jamais lancés (`_photographier` est remplacé) ; l'essai
dans un vrai navigateur est tests/essai_landing.mjs."""
import json
import os
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

import app
import landing as LA
import pipeline as P

URL = "https://exemple.com/"


def photo(url, dossier):
    dossier.mkdir(parents=True)
    (dossier / "1.jpg").write_bytes(b"\xff\xd8image")
    (dossier / "landing.json").write_text(json.dumps({"url": url, "largeur": 1280, "tronquee": False, "pages": [{"h": 900}], "textes": []}))


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p = mock.patch.object(P, "DATA", Path(tmp.name))
        p.start()
        self.addCleanup(p.stop)
        self.d = Path(tmp.name) / "essai"
        self.d.mkdir()
        P.ecrire_json(self.d / "meta.json", {"id": "essai", "url": URL, "etape": "pret", "cree": "2026-11-25T10:00:00"})

    def etat(self):
        for _ in range(200):
            e = P.lire_json(self.d / "meta.json").get("landing") or {}
            if e.get("etape") != "capture" and not LA.en_cours("essai"):
                return e
            time.sleep(0.01)
        self.fail("la capture ne finit pas")


class TestLien(unittest.TestCase):
    def test_une_page_de_vente_oui_une_plateforme_ou_un_fichier_non(self):
        for url in (URL, "https://www.vturb.com/x", "https://netflix.com/a", "https://max.com/"):
            self.assertTrue(LA.est_une_page(url), url)
        for url in ("https://x.com/a/status/1", "https://www.youtube.com/watch?v=1", "https://youtu.be/1", "https://player.vimeo.com/video/1", "https://a.fr/v.mp4"):
            self.assertFalse(LA.est_une_page(url), url)


class TestCapture(Base):
    def test_capture_reussie(self):
        with mock.patch.object(LA, "_photographier", photo):
            LA.lancer("essai", URL)
            self.assertEqual(self.etat(), {"etape": "pret", "detail": "", "url": URL, "pages": 1, "tronquee": False})
        self.assertEqual(LA.lire("essai")["url"], URL)
        self.assertFalse((self.d / "landing.tmp").exists())

    def test_echec_garde_la_landing_d_avant(self):
        with mock.patch.object(LA, "_photographier", photo):
            LA.lancer("essai", URL)
            self.etat()
        with mock.patch.object(LA, "_photographier", side_effect=RuntimeError("le site bloque")):
            LA.lancer("essai", URL)
            e = self.etat()
        self.assertEqual((e["etape"], e["detail"]), ("erreur", "le site bloque"))
        self.assertTrue((self.d / "landing" / "1.jpg").exists())

    def test_refus_quand_la_landing_est_annotee(self):
        for notes in ({"surlignages": [{"cellule": "lt3:o"}], "objets": []}, {"surlignages": [], "objets": [{"ancre": "lp1"}]},
                      {"surlignages": [], "objets": [{"ancre": "lt8"}]}):
            P.ecrire_json(self.d / "notes.json", notes)
            with self.assertRaises(LA.Refus):
                LA.lancer("essai", URL)

    def test_les_notes_du_transcript_n_empechent_rien(self):
        P.ecrire_json(self.d / "notes.json", {"surlignages": [{"cellule": "p1:o"}], "objets": [{"ancre": "p2"}]})
        self.assertFalse(LA.annotee("essai"))

    def test_annotee_pendant_la_capture(self):
        def photo_et_note(url, dossier):
            photo(url, dossier)
            P.ecrire_json(self.d / "notes.json", {"surlignages": [{"cellule": "lt1:o"}], "objets": []})
        with mock.patch.object(LA, "_photographier", photo_et_note):
            LA.lancer("essai", URL)
            self.assertEqual(self.etat()["etape"], "erreur")

    def test_analyse_supprimee_pendant_la_capture(self):
        with mock.patch.object(LA, "_photographier", side_effect=lambda u, d: (self.d / "meta.json").unlink()):
            LA.lancer("essai", URL)
            for _ in range(200):
                if not LA.en_cours("essai"):
                    break
                time.sleep(0.01)
        time.sleep(0.05)
        self.assertFalse((self.d / "meta.json").exists())

    def test_automatique_seulement_pour_une_page_jamais_capturee(self):
        with mock.patch.object(LA, "lancer") as lancer:
            LA.lancer_auto("essai", "https://youtu.be/1")
            lancer.assert_not_called()
            LA.lancer_auto("essai", URL)
            lancer.assert_called_once_with("essai", URL)
            photo(URL, self.d / "landing")
            LA.lancer_auto("essai", URL)
            lancer.assert_called_once()

    def test_capture_coupee_par_un_redemarrage(self):
        P.maj_meta("essai", landing={"etape": "capture", "url": URL})
        app.reprendre_interrompues()
        self.assertEqual(P.lire_json(self.d / "meta.json")["landing"]["etape"], "erreur")


class TestNodeChoisi(unittest.TestCase):
    """_photographier lance le node que lancer.sh désigne (ANALYSE_VSL_NODE), à défaut celui du PATH : un vieux node de nvm
    devant dans le PATH du Terminal ne sait pas capturer (pas de WebSocket global avant node 22)."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.racine = Path(tmp.name).resolve()
        self.trace = self.racine / "trace.txt"
        self.du_path = self.faux_node(self.racine / "bin" / "node", "du-path")
        self.choisi = self.faux_node(self.racine / "choisi" / "node", "choisi")

    def faux_node(self, chemin, nom):
        chemin.parent.mkdir(parents=True, exist_ok=True)
        chemin.write_text(f'#!/bin/bash\necho {nom} >> "{self.trace}"\nexit 0\n', encoding="utf-8")
        chemin.chmod(0o755)
        return chemin

    def photographier(self, **env):
        base = {"PATH": f"{self.racine / 'bin'}:/usr/bin:/bin"}
        with mock.patch.dict(os.environ, {**base, **env}, clear=False):
            if "ANALYSE_VSL_NODE" not in env:
                os.environ.pop("ANALYSE_VSL_NODE", None)
            LA._photographier(URL, self.racine / "sortie")
        return self.trace.read_text(encoding="utf-8").split() if self.trace.exists() else []

    def test_le_node_donne_par_lancer_sh_passe_avant_celui_du_path(self):
        self.assertEqual(self.photographier(ANALYSE_VSL_NODE=str(self.choisi)), ["choisi"])

    def test_sans_la_variable_c_est_node_du_path_comme_avant(self):
        self.assertEqual(self.photographier(), ["du-path"])

    def test_une_variable_vide_ou_sur_un_fichier_absent_retombe_sur_le_path(self):
        for valeur in ("", str(self.racine / "absent" / "node"), str(self.racine / "choisi")):    # le dernier : un dossier
            with self.subTest(valeur=valeur):
                self.trace.unlink(missing_ok=True)
                self.assertEqual(self.photographier(ANALYSE_VSL_NODE=valeur), ["du-path"])

    def test_un_fichier_non_executable_retombe_sur_le_path(self):
        self.choisi.chmod(0o644)
        self.assertEqual(self.photographier(ANALYSE_VSL_NODE=str(self.choisi)), ["du-path"])

    def test_le_programme_choisi_recoit_le_script_l_adresse_et_le_dossier(self):
        self.choisi.write_text(f'#!/bin/bash\necho "$@" > "{self.trace}"\n', encoding="utf-8")
        self.photographier(ANALYSE_VSL_NODE=str(self.choisi))
        mots = self.trace.read_text(encoding="utf-8").split()
        self.assertEqual([Path(mots[0]).name, mots[1], mots[2]], ["capturer_landing.mjs", URL, str(self.racine / "sortie")])


class TestRoutes(Base):
    def setUp(self):
        super().setUp()
        s = ThreadingHTTPServer(("127.0.0.1", 0), app.Gestionnaire)
        s.daemon_threads = True
        threading.Thread(target=s.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
        self.addCleanup(s.server_close)
        self.addCleanup(s.shutdown)
        self.base = f"http://127.0.0.1:{s.server_address[1]}"

    def appeler(self, chemin, methode="GET", corps=None):
        req = urllib.request.Request(self.base + chemin, method=methode, data=None if corps is None else json.dumps(corps).encode())
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def test_capture_puis_lecture(self):
        with mock.patch.object(LA, "_photographier", photo):
            self.assertEqual(self.appeler("/api/analyses/essai/landing", "POST", {})[0], 200)
            self.etat()
        self.assertEqual(json.loads(self.appeler("/api/analyses/essai")[1])["landing"]["url"], URL)
        self.assertEqual(self.appeler("/media/essai/landing/1.jpg"), (200, b"\xff\xd8image"))
        self.assertEqual(self.appeler("/media/essai/landing/2.jpg")[0], 404)
        self.assertEqual(self.appeler("/media/essai/landing/..%2Fmeta.json")[0], 404)

    def test_un_autre_lien_que_celui_de_la_video(self):
        with mock.patch.object(LA, "_photographier", photo):
            self.appeler("/api/analyses/essai/landing", "POST", {"url": "https://autre.com/offre"})
            self.assertEqual(self.etat()["url"], "https://autre.com/offre")

    def test_lien_mal_forme(self):
        self.assertEqual(self.appeler("/api/analyses/essai/landing", "POST", {"url": "--version"})[0], 409)

    def test_pdf_sans_landing(self):
        self.assertEqual(self.appeler("/api/analyses/essai/landing.pdf")[0], 404)

    def test_pas_de_suppression_pendant_la_capture(self):
        with mock.patch.object(LA, "en_cours", return_value=True):
            self.assertEqual(self.appeler("/api/analyses/essai", "DELETE")[0], 409)
        self.assertTrue(self.d.exists())


if __name__ == "__main__":
    unittest.main()
