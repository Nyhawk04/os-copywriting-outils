"""La version de l'app qui tourne : l'empreinte du code, `/api/version` (ce que lisent lancer.sh et la page) et le fichier
`data/serveur.pid`. Un vrai serveur local sur un port libre (jamais 8777) et un P.DATA jetable.
"""
import contextlib
import errno
import io
import os
import signal
import socket
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import app
import enregistrements as EN
import landing as LA
import pipeline as P
import swipe
from tests.test_app_enregistrements import ServeurEssai
from tests.test_enregistrements import reculer_vu
from tests.test_swipe import IDENT


class TestEmpreinte(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.d = Path(self.tmp.name)
        (self.d / "app.py").write_text("print('a')\n", encoding="utf-8")
        (self.d / "pipeline.py").write_text("x = 1\n", encoding="utf-8")

    def test_la_meme_empreinte_pour_le_meme_code(self):
        self.assertEqual(app.empreinte_code(self.d), app.empreinte_code(self.d))
        self.assertRegex(app.empreinte_code(self.d), r"^[0-9a-f]{64}$")

    def test_un_octet_change_l_empreinte(self):
        avant = app.empreinte_code(self.d)
        (self.d / "pipeline.py").write_text("x = 2\n", encoding="utf-8")
        self.assertNotEqual(app.empreinte_code(self.d), avant)

    def test_un_fichier_ajoute_ou_renomme_change_l_empreinte(self):
        avant = app.empreinte_code(self.d)
        (self.d / "neuf.py").write_text("", encoding="utf-8")
        ajoute = app.empreinte_code(self.d)
        self.assertNotEqual(ajoute, avant)
        (self.d / "neuf.py").rename(self.d / "autre.py")
        self.assertNotEqual(app.empreinte_code(self.d), ajoute)

    def test_seuls_les_py_du_dossier_comptent(self):
        avant = app.empreinte_code(self.d)
        (self.d / "static").mkdir()
        (self.d / "static" / "x.py").write_text("y", encoding="utf-8")   # un sous-dossier
        (self.d / "notes.md").write_text("z", encoding="utf-8")
        (self.d / "__pycache__").mkdir()
        (self.d / "__pycache__" / "a.cpython-314.pyc").write_bytes(b"\0")
        self.assertEqual(app.empreinte_code(self.d), avant)

    def test_par_defaut_c_est_le_dossier_de_l_app(self):
        self.assertEqual(app.empreinte_code(), app.empreinte_code(P.ICI))
        self.assertEqual(app.DEMARREE, app.empreinte_code())   # rien n'a bougé depuis l'import


class TestApiVersion(ServeurEssai):
    def version(self):
        code, corps = self.appeler("GET", "/api/version")
        self.assertEqual(code, 200)
        return corps

    def test_les_quatre_champs_au_repos(self):
        v = self.version()
        self.assertEqual(set(v), {"app", "demarree", "disque", "occupe"})
        self.assertEqual(v["app"], "analyse-vsl")
        self.assertEqual(v["demarree"], app.DEMARREE)
        self.assertEqual(v["disque"], app.empreinte_code())
        self.assertEqual(v["occupe"], [])

    def test_disque_est_relu_a_chaque_appel_et_demarree_reste(self):
        with mock.patch.object(app, "empreinte_code", return_value="b" * 64):
            v = self.version()
        self.assertEqual(v["disque"], "b" * 64)
        self.assertEqual(v["demarree"], app.DEMARREE)
        self.assertNotEqual(v["disque"], v["demarree"])
        self.assertEqual(self.version()["disque"], app.DEMARREE)   # le code est redevenu le même

    def test_une_page_etrangere_ne_la_lit_pas(self):
        code, _, _ = self.requete("GET", "/api/version", None, {"Origin": "http://exemple.fr"})
        self.assertEqual(code, 403)

    def test_analyse_en_cours(self):
        for etape in ("attente", "telechargement", "transcription", "traduction"):
            P.maj_meta(IDENT, etape=etape)
            self.assertEqual(self.version()["occupe"], ["analyse"], etape)
        for etape in ("pret", "erreur"):
            P.maj_meta(IDENT, etape=etape)
            self.assertEqual(self.version()["occupe"], [], etape)

    def test_rangement_en_cours(self):
        with mock.patch.object(swipe, "_EN_COURS", {IDENT}):
            self.assertEqual(self.version()["occupe"], ["rangement"])

    def test_capture_en_cours(self):
        with mock.patch.object(LA, "_EN_COURS", {IDENT}):
            self.assertEqual(self.version()["occupe"], ["capture"])

    def test_enregistrement_en_cours(self):
        self.creer()
        self.assertEqual(self.version()["occupe"], ["enregistrement"])

    def test_une_prise_sans_signe_de_vie_depuis_une_minute_n_occupe_plus(self):
        video = self.creer()
        reculer_vu(IDENT, video["n"], EN.PERIME + 5)
        self.assertEqual(self.version()["occupe"], [])

    def test_plusieurs_choses_a_la_fois_dans_un_ordre_stable(self):
        self.creer()
        P.maj_meta(IDENT, etape="traduction")
        with mock.patch.object(LA, "_EN_COURS", {IDENT}), mock.patch.object(swipe, "_EN_COURS", {IDENT}):
            self.assertEqual(self.version()["occupe"], ["analyse", "rangement", "capture", "enregistrement"])

    def test_une_liste_de_videos_illisible_ne_fait_pas_tomber_la_route(self):
        (P.dossier(IDENT) / "videos.json").write_text("{pas du json", encoding="utf-8")
        self.assertEqual(self.version()["occupe"], [])

    def test_la_corbeille_et_les_dossiers_sans_meta_ne_comptent_pas(self):
        (P.DATA / ".corbeille" / "vieux-20261101-120000").mkdir(parents=True)
        P.ecrire_json(P.DATA / ".corbeille" / "vieux-20261101-120000" / "meta.json",
                      {"id": "vieux", "etape": "transcription"})
        (P.DATA / "sans-meta").mkdir()
        self.assertEqual(self.version()["occupe"], [])

    def test_un_verrou_des_videos_tenu_longtemps_ne_bloque_pas_la_route(self):
        """Quand une prise s'arrête, `finir` tient le verrou des vidéos pendant toute la remise en forme (ffmpeg : des
        minutes). La route ne doit pas attendre derrière lui : lancer.sh croirait que rien ne répond et lancerait un second
        serveur. Elle répond vite, et dit « enregistrement » : jamais « rien ne tourne »."""
        debut = time.monotonic()
        with EN.VERROU:    # tenu par le test, comme `finir` le tiendrait
            code, corps = self.appeler("GET", "/api/version")
        self.assertLess(time.monotonic() - debut, 1.9)
        self.assertEqual(code, 200)
        self.assertEqual((corps["app"], corps["occupe"]), ("analyse-vsl", ["enregistrement"]))

    def test_verrou_tenu_le_reste_est_dit_quand_meme(self):
        P.maj_meta(IDENT, etape="traduction")
        with mock.patch.object(swipe, "_EN_COURS", {IDENT}), EN.VERROU:
            self.assertEqual(self.version()["occupe"], ["analyse", "rangement", "enregistrement"])

    def test_verrou_tenu_puis_libere_la_route_redit_la_verite(self):
        with EN.VERROU:
            self.assertEqual(self.version()["occupe"], ["enregistrement"])
        self.assertEqual(self.version()["occupe"], [])


class TestPid(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patch = mock.patch.object(P, "DATA", Path(self.tmp.name))
        patch.start()
        self.addCleanup(patch.stop)
        self.fichier = Path(self.tmp.name) / "serveur.pid"

    def test_ecrit_son_propre_pid(self):
        app.ecrire_pid()
        self.assertEqual(self.fichier.read_text(encoding="utf-8").strip(), str(os.getpid()))

    def test_le_retire_quand_il_porte_son_pid(self):
        app.ecrire_pid()
        app.retirer_pid()
        self.assertFalse(self.fichier.exists())

    def test_ne_retire_pas_le_pid_d_un_autre_serveur(self):
        self.fichier.write_text("424242\n", encoding="utf-8")   # un serveur plus récent a pris la place
        app.retirer_pid()
        self.assertEqual(self.fichier.read_text(encoding="utf-8").strip(), "424242")

    def test_rien_a_retirer_ne_plante_pas(self):
        app.retirer_pid()
        self.assertFalse(self.fichier.exists())

    def lancer_main_sans_serveur(self):
        """main() jusqu'à l'arrêt : un faux serveur qui rend la main tout de suite, comme après un Ctrl+C. Rend la liste des
        fois où il a servi."""
        servi = []

        class FauxServeur:
            daemon_threads = False

            def __init__(self, *a, **k):
                pass

            def serve_forever(self):
                servi.append(True)
                raise KeyboardInterrupt

        with mock.patch.object(app, "ThreadingHTTPServer", FauxServeur), mock.patch.object(sys, "argv", ["app.py"]), \
                mock.patch.object(app, "reprendre_interrompues"), mock.patch("builtins.print"):
            app.main()
        return servi

    def test_main_retire_son_pid_en_s_arretant(self):
        self.lancer_main_sans_serveur()
        self.assertFalse(self.fichier.exists())

    def test_un_disque_plein_n_empeche_pas_d_ecrire_le_reste_et_le_dit_au_journal(self):
        """serveur.pid est facultatif (lancer.sh retombe sur le pid qui écoute sur le port) : ne pas pouvoir l'écrire ne doit
        ni faire échouer ecrire_pid, ni empêcher le serveur de servir."""
        plein = OSError(errno.ENOSPC, "No space left on device")
        journal = io.StringIO()
        with mock.patch.object(Path, "write_text", side_effect=plein), contextlib.redirect_stderr(journal):
            app.ecrire_pid()
        self.assertIn("serveur.pid", journal.getvalue())
        self.assertIn("No space left on device", journal.getvalue())
        self.assertFalse(self.fichier.exists())

    def test_main_sert_meme_quand_serveur_pid_ne_peut_pas_s_ecrire(self):
        illisible = Path(self.tmp.name) / "dossier-absent" / "serveur.pid"    # write_text lève FileNotFoundError
        with mock.patch.object(app, "fichier_pid", return_value=illisible), mock.patch.object(P, "journaliser") as journal:
            servi = self.lancer_main_sans_serveur()
        self.assertEqual(servi, [True])    # le serveur est arrivé jusqu'à serve_forever
        self.assertEqual(journal.call_count, 1)
        self.assertEqual(journal.call_args.args[0], "serveur.pid")

    def test_main_rend_le_signal_d_arret_qu_il_a_trouve(self):
        """Dans un test (ou tout programme qui appelle main()), le gestionnaire de SIGTERM ne doit pas survivre au serveur :
        sinon le `timeout` qui arrête la suite de tests est avalé."""
        avant = signal.getsignal(signal.SIGTERM)
        self.lancer_main_sans_serveur()
        self.assertIs(signal.getsignal(signal.SIGTERM), avant)


class TestSecondServeur(unittest.TestCase):
    """Un second `app.py` lancé sur un port déjà pris ne doit rien toucher du dossier de données de l'app qui tourne : il
    prend le port d'abord, et sort sans avoir purgé la corbeille ni « repris » les analyses de l'autre."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.data = Path(self.tmp.name) / "data"
        patch = mock.patch.object(P, "DATA", self.data)
        patch.start()
        self.addCleanup(patch.stop)
        self.occupant = socket.socket()
        self.addCleanup(self.occupant.close)
        self.occupant.bind(("127.0.0.1", 0))
        self.occupant.listen()
        self.port = self.occupant.getsockname()[1]

    def poser(self, chemin, donnees):
        chemin.parent.mkdir(parents=True, exist_ok=True)
        P.ecrire_json(chemin, donnees)

    def photo(self):
        return {str(c.relative_to(self.data)): (c.read_bytes() if c.is_file() else None)
                for c in sorted(self.data.rglob("*"))}

    def lancer_main(self):
        with mock.patch.object(sys, "argv", ["app.py", "--port", str(self.port)]), mock.patch("builtins.print"):
            with self.assertRaises(OSError):
                app.main()

    def test_port_pris_rien_n_est_modifie(self):
        # une analyse que l'app vivante est en train de travailler, et une vieille chose à la corbeille
        self.poser(self.data / "en-cours" / "meta.json", {"id": "en-cours", "etape": "transcription"})
        self.poser(self.data / "rangee" / "meta.json", {"id": "rangee", "etape": "pret", "swipe": {"etape": "fiche"}})
        self.poser(self.data / ".corbeille" / "vieille-20200101-120000" / "meta.json", {"id": "vieille"})
        avant = self.photo()
        self.lancer_main()
        self.assertEqual(self.photo(), avant)
        self.assertEqual(P.lire_json(self.data / "en-cours" / "meta.json")["etape"], "transcription")
        self.assertTrue((self.data / ".corbeille" / "vieille-20200101-120000").is_dir())
        self.assertFalse((self.data / "serveur.pid").exists())

    def test_port_pris_le_dossier_de_donnees_n_est_meme_pas_cree(self):
        self.assertFalse(self.data.exists())
        self.lancer_main()
        self.assertFalse(self.data.exists())

    def test_port_libre_les_donnees_sont_toujours_preparees_avant_de_servir(self):
        """Le contraire : sur un port libre, la corbeille est purgée et les analyses coupées sont reprises (ordre inchangé
        pour le serveur qui part vraiment)."""
        self.poser(self.data / "en-cours" / "meta.json", {"id": "en-cours", "etape": "transcription"})
        self.poser(self.data / ".corbeille" / "vieille-20200101-120000" / "meta.json", {"id": "vieille"})
        self.occupant.close()
        servi = []

        class FauxServeur:
            daemon_threads = False

            def __init__(self, *a, **k):
                pass

            def serve_forever(self):
                servi.append(True)
                raise KeyboardInterrupt

        with mock.patch.object(app, "ThreadingHTTPServer", FauxServeur), mock.patch.object(sys, "argv", ["app.py"]), \
                mock.patch("builtins.print"):
            app.main()
        self.assertEqual(servi, [True])
        self.assertEqual(P.lire_json(self.data / "en-cours" / "meta.json")["etape"], "erreur")
        self.assertFalse((self.data / ".corbeille" / "vieille-20200101-120000").exists())


if __name__ == "__main__":
    unittest.main()
