"""Tests de la recherche d'une vidéo VTurb dans une page de vente (aucun appel réseau : `lecteurs.lire` est remplacé)."""
import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import lecteurs as L
import pipeline as P

PAGE = "https://exemple.com/"
LECTEUR = "https://scripts.converteai.net/5673d9de-107c/players/6a7ddc7d/v4/player.js"
FLUX = "https://cdn.converteai.net/5673d9de-107c/6a7dd978/main.m3u8"
AFFICHE = "https://cdn.converteai.net/5673d9de-107c/6a7dd978/poster.jpg"
HTML = f'<title>The Incubator &amp; co</title><script>s.src="{LECTEUR}"</script>'
JS = f'c="{FLUX}";video:{{poster:"{AFFICHE}",width:3840,drm:!1}}'


def faux(pages):
    return lambda url, referer=None: pages[url].encode()


class TestTrouver(unittest.TestCase):
    def test_rend_le_flux_le_titre_et_l_affiche(self):
        with mock.patch("lecteurs.lire", faux({PAGE: HTML, LECTEUR: JS})):
            self.assertEqual(L.trouver(PAGE), {"flux": FLUX, "titre": "The Incubator & co", "affiche": AFFICHE})

    def test_adresse_echappee_ou_sans_protocole(self):
        for html in (HTML.replace("/", "\\/").replace("<\\/", "</"), HTML.replace("https://scripts", "//scripts")):
            with mock.patch("lecteurs.lire", faux({PAGE: html, LECTEUR: JS})):
                self.assertEqual(L.trouver(PAGE)["flux"], FLUX)

    def test_page_sans_vturb(self):
        with mock.patch("lecteurs.lire", faux({PAGE: "<title>Rien</title>"})):
            self.assertIsNone(L.trouver(PAGE))

    def test_lecteur_sans_flux(self):
        with mock.patch("lecteurs.lire", faux({PAGE: HTML, LECTEUR: "var a=1"})):
            self.assertIsNone(L.trouver(PAGE))

    def test_video_protegee_se_dit_et_ne_se_telecharge_pas(self):
        with mock.patch("lecteurs.lire", faux({PAGE: HTML, LECTEUR: JS.replace("drm:!1", "drm:!0")})):
            with self.assertRaisesRegex(RuntimeError, "protégée"):
                L.trouver(PAGE)

    def test_page_injoignable(self):
        with mock.patch("lecteurs.lire", side_effect=OSError("403")):
            self.assertIsNone(L.trouver(PAGE))


class FauxProc:
    def __init__(self, sortie, code):
        self.stdout, self.code = io.StringIO(sortie), code

    def wait(self):
        return self.code


class TestTelecharger(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = Path(tmp.name) / "x"
        self.d.mkdir()
        self.commandes = []
        for cible, valeur in (("pipeline.DATA", Path(tmp.name)), ("pipeline.subprocess.Popen", self.popen)):
            p = mock.patch(cible, valeur)
            p.start()
            self.addCleanup(p.stop)
        self.refus = "ERROR: Unsupported URL: https://exemple.com/\n"

    def popen(self, commande, **_):
        self.commandes.append(commande)
        if commande[-1] == PAGE:
            return FauxProc(self.refus, 1)
        (self.d / "video.mp4").write_bytes(b"v")
        return FauxProc("PROGRES 100.0%\n", 0)

    def test_page_vturb_telechargee_par_son_flux(self):
        trouve = {"flux": FLUX, "titre": "The Incubator", "affiche": AFFICHE}
        with mock.patch("lecteurs.trouver", return_value=trouve), mock.patch("lecteurs.lire", return_value=b"\xff\xd8jpg"):
            video, info = P.telecharger("x", PAGE)
        self.assertEqual(video, self.d / "video.mp4")
        self.assertEqual(info["title"], "The Incubator")
        commande = self.commandes[-1]
        self.assertEqual(commande[-1], FLUX)
        self.assertEqual(commande[commande.index("--referer") + 1], PAGE)
        self.assertEqual((self.d / "vignette.jpg").read_bytes(), b"\xff\xd8jpg")

    def test_affiche_injoignable_ne_bloque_pas(self):
        trouve = {"flux": FLUX, "titre": "T", "affiche": AFFICHE}
        with mock.patch("lecteurs.trouver", return_value=trouve), mock.patch("lecteurs.lire", side_effect=OSError):
            P.telecharger("x", PAGE)
        self.assertFalse((self.d / "vignette.jpg").exists())

    def test_lecteur_inconnu_message_clair(self):
        with mock.patch("lecteurs.trouver", return_value=None):
            with self.assertRaisesRegex(RuntimeError, "aucun lecteur vidéo connu"):
                P.telecharger("x", PAGE)
        self.assertEqual(len(self.commandes), 1)

    def test_autre_erreur_de_yt_dlp_traduite_ou_gardee_telle_quelle(self):
        for refus, attendu in (("ERROR: HTTP Error 404\n", "introuvable"), ("ERROR: quelque chose d'imprévu\n", "imprévu")):
            self.refus = refus
            with self.subTest(refus), mock.patch("lecteurs.trouver") as trouver, contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaisesRegex(RuntimeError, attendu):
                    P.telecharger("x", PAGE)
            trouver.assert_not_called()


if __name__ == "__main__":
    unittest.main()
