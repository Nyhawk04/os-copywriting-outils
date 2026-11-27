"""Les outils que l'app lance (claude, yt-dlp, Chrome) sur un Mac qui n'est pas réglé comme celui de l'auteur : où on les
cherche, et ce que le membre lit quand ils manquent ou refusent. Rien n'est lancé pour de vrai : `subprocess` est remplacé,
et les dossiers « maison » sont des dossiers temporaires.
"""
import contextlib
import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import pipeline as P

NODE = shutil.which("node")   # cherché avant que les tests ne changent le PATH
SCHEMA = {"type": "object", "properties": {"a": {"type": "number"}}, "required": ["a"]}


def executable(chemin, texte="#!/bin/sh\nexit 0\n"):
    chemin = Path(chemin)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_text(texte, encoding="utf-8")
    chemin.chmod(0o755)
    return chemin


class Maison(unittest.TestCase):
    """Un HOME et un PATH à soi : ni le claude ni le Chrome du Mac qui lance les tests ne comptent."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.racine = Path(self.tmp.name).resolve()
        self.maison = self.racine / "maison"
        self.maison.mkdir()
        self.path = self.racine / "path"
        self.path.mkdir()
        env = mock.patch.dict(os.environ, {"HOME": str(self.maison), "PATH": str(self.path)})
        env.start()
        self.addCleanup(env.stop)


class TestTrouverClaude(Maison):
    def test_rien_nulle_part(self):
        self.assertIsNone(P.trouver_claude())

    def test_le_path_d_abord(self):
        dans_path = executable(self.path / "claude")
        executable(self.maison / ".local/bin/claude")
        self.assertEqual(P.trouver_claude(), str(dans_path))

    def test_local_bin(self):
        voulu = executable(self.maison / ".local/bin/claude")
        executable(self.maison / ".claude/local/claude")
        self.assertEqual(P.trouver_claude(), str(voulu))

    def test_claude_local(self):
        voulu = executable(self.maison / ".claude/local/claude")
        self.assertEqual(P.trouver_claude(), str(voulu))

    def test_nvm_la_version_la_plus_recente_en_premier(self):
        base = self.maison / ".nvm/versions/node"
        for version in ("v18.20.4", "v9.11.2", "v22.10.0", "v22.9.0"):
            executable(base / version / "bin/claude")
        self.assertEqual(P.trouver_claude(), str(base / "v22.10.0/bin/claude"))

    def test_nvm_un_dossier_sans_claude_ou_non_executable_est_passe(self):
        base = self.maison / ".nvm/versions/node"
        (base / "v24.0.0/bin").mkdir(parents=True)                 # la plus récente, mais sans claude
        (base / "v23.0.0/bin").mkdir(parents=True)
        (base / "v23.0.0/bin/claude").write_text("", encoding="utf-8")   # présent, mais pas exécutable
        voulu = executable(base / "v20.0.0/bin/claude")
        self.assertEqual(P.trouver_claude(), str(voulu))

    def test_un_dossier_nvm_sans_numero_ne_plante_pas(self):
        base = self.maison / ".nvm/versions/node"
        executable(base / "system/bin/claude")
        voulu = executable(base / "v20.0.0/bin/claude")
        self.assertEqual(P.trouver_claude(), str(voulu))


def reponse(sortie=None, erreur=None, code=0, brut=None, stderr=""):
    if brut is None:
        brut = json.dumps({"is_error": bool(erreur), "result": erreur or "", "structured_output": sortie})
    return SimpleNamespace(stdout=brut, stderr=stderr, returncode=code)


class TestMessagesClaude(Maison):
    """Chaque panne connue de `claude -p` devient une phrase française qui dit quoi faire ; le texte brut reste dans le
    journal (la sortie d'erreur du serveur, qui va dans data/serveur.log)."""

    def setUp(self):
        super().setUp()
        executable(self.path / "claude")
        self.travail = self.racine / "travail"
        self.travail.mkdir()

    def appeler(self, **reponse_claude):
        journal = io.StringIO()
        with mock.patch("pipeline.subprocess.run", return_value=reponse(**reponse_claude)) as run, \
                contextlib.redirect_stderr(journal):
            with self.assertRaises(RuntimeError) as c:
                P.claude_json("s", "e", SCHEMA, self.travail)
        return str(c.exception), run.call_count, journal.getvalue(), c.exception

    def test_pas_connecte(self):
        for brut in ("Invalid API key · Please run /login", "Not logged in · Please run /login",
                     "Error: not logged in", "Please run /login"):
            with self.subTest(brut):
                message, appels, journal, erreur = self.appeler(erreur=brut)
                self.assertIn("pas connecté", message)
                self.assertIn("claude", message)
                self.assertEqual(appels, 1, "se reconnecter n'arrive pas en réessayant")
                self.assertIsInstance(erreur, P.ErreurClaude)
                self.assertIn(brut, journal)
                self.assertNotIn(brut, message)

    def test_pas_connecte_ecrit_sur_la_sortie_d_erreur(self):
        message, appels, journal, _ = self.appeler(brut="", code=1, stderr="Invalid API key")
        self.assertIn("pas connecté", message)
        self.assertEqual(appels, 1)
        self.assertIn("Invalid API key", journal)

    def test_pas_connecte_en_texte_simple_sur_la_sortie(self):
        message, appels, _, _ = self.appeler(brut="Not logged in · Please run /login", code=1)
        self.assertIn("pas connecté", message)
        self.assertEqual(appels, 1)

    def test_limite_atteinte(self):
        for brut in ("Claude AI usage limit reached|1760000000", "Error: rate limit exceeded",
                     "5-hour limit reached ∙ resets 3pm", "You've hit your session limit"):
            with self.subTest(brut):
                message, appels, journal, erreur = self.appeler(erreur=brut)
                self.assertIn("limite", message)
                self.assertEqual(appels, 1)
                self.assertIsInstance(erreur, P.ErreurClaude)
                self.assertIn(brut, journal)

    def test_modele_indisponible(self):
        for brut in ("model 'claude-sonnet-5-5' not found", "The model claude-sonnet-5-5 is not available for your account",
                     "There's an issue with the selected model (claude-sonnet-5-5). It may not exist or you may not have access to it."):
            with self.subTest(brut):
                message, appels, journal, erreur = self.appeler(erreur=brut)
                self.assertIn("modèle", message)
                self.assertEqual(appels, 1)
                self.assertIsInstance(erreur, P.ErreurClaude)
                self.assertIn(brut, journal)

    def test_une_erreur_inconnue_est_generique_deux_essais_et_le_brut_au_journal(self):
        message, appels, journal, erreur = self.appeler(erreur="boom : quelque chose d'imprévu")
        self.assertEqual(appels, 2)
        self.assertIn("journal", message)
        self.assertNotIn("boom", message)
        self.assertNotIsInstance(erreur, P.ErreurClaude)
        self.assertIn("boom : quelque chose d'imprévu", journal)

    def test_une_sortie_illisible_reste_illisible_et_va_au_journal(self):
        message, appels, journal, _ = self.appeler(brut="pas du json du tout")
        self.assertEqual(appels, 2)
        self.assertIn("illisible", message)
        self.assertIn("pas du json du tout", journal)

    def test_claude_introuvable_au_lancement_sans_rien_lancer(self):
        (self.path / "claude").unlink()
        journal = io.StringIO()
        with mock.patch("pipeline.subprocess.run") as run, contextlib.redirect_stderr(journal):
            with self.assertRaises(P.ErreurClaude) as c:
                P.claude_json("s", "e", SCHEMA, self.travail)
        run.assert_not_called()
        self.assertIn("introuvable", str(c.exception))
        self.assertIn("Claude Code", str(c.exception))

    def test_claude_disparu_entre_la_recherche_et_le_lancement(self):
        journal = io.StringIO()
        with mock.patch("pipeline.subprocess.run", side_effect=FileNotFoundError(2, "No such file", "claude")) as run, \
                contextlib.redirect_stderr(journal):
            with self.assertRaises(P.ErreurClaude) as c:
                P.claude_json("s", "e", SCHEMA, self.travail)
        self.assertEqual(run.call_count, 1)
        self.assertIn("introuvable", str(c.exception))
        self.assertIn("No such file", journal.getvalue())

    def test_un_claude_sans_droits_dit_la_meme_chose(self):
        with mock.patch("pipeline.subprocess.run", side_effect=PermissionError(13, "Permission denied")), \
                contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(P.ErreurClaude):
                P.claude_json("s", "e", SCHEMA, self.travail)

    def test_la_commande_part_avec_le_chemin_trouve(self):
        with mock.patch("pipeline.subprocess.run", return_value=reponse({"a": 1})) as run:
            P.claude_json("s", "e", SCHEMA, self.travail)
        self.assertEqual(run.call_args.args[0][0], str(self.path / "claude"))


class TestTraductionSansClaude(Maison):
    """Sans claude, l'analyse finit « prête » avec l'alerte, jamais « erreur », et « Relancer la traduction » ne reste pas
    bloquée sur « Traduction en cours »."""

    PARAGRAPHES = [{"id": "p1", "debut": 0.0, "fin": 2.0, "texte": "One in one.", "segments": []}]

    def setUp(self):
        super().setUp()
        self.data = self.racine / "data"
        self.data.mkdir()
        patch = mock.patch.object(P, "DATA", self.data)
        patch.start()
        self.addCleanup(patch.stop)
        self.ident = "essai"
        P.dossier(self.ident).mkdir()
        P.ecrire_json(P.dossier(self.ident) / "meta.json", {"id": self.ident, "etape": "traduction", "langue": "en"})
        P.ecrire_json(P.dossier(self.ident) / "transcript.json",
                      {"langue": "en", "langue_traduction": None, "paragraphes": [dict(p) for p in self.PARAGRAPHES]})

    def meta(self):
        return P.lire_json(P.dossier(self.ident) / "meta.json")

    def test_l_analyse_finit_prete_avec_l_alerte(self):
        brut = {"langue": "en", "segments": [{"debut": 0.0, "fin": 2.0, "texte": "One in one."}]}
        faux = [mock.patch.object(P, "telecharger", return_value=(Path("v.mp4"), {"title": "T"})),
                mock.patch.object(P, "rendre_lisible", return_value=Path("v.mp4")),
                mock.patch.object(P, "duree", return_value=2.0),
                mock.patch.object(P, "transcrire", return_value=brut)]
        for f in faux:
            f.start()
            self.addCleanup(f.stop)
        with contextlib.redirect_stderr(io.StringIO()):
            P.analyser(self.ident, "https://x.com/a/status/1")   # aucun claude dans le PATH d'essai
        meta = self.meta()
        self.assertEqual(meta["etape"], "pret")
        self.assertIn("Traduction indisponible", meta["alerte"])
        self.assertIn("introuvable", meta["alerte"])

    def faux_pipeline_jusqu_a_la_traduction(self):
        brut = {"langue": "en", "segments": [{"debut": 0.0, "fin": 2.0, "texte": "One in one."}]}
        for f in (mock.patch.object(P, "telecharger", return_value=(Path("v.mp4"), {"title": "T"})),
                  mock.patch.object(P, "rendre_lisible", return_value=Path("v.mp4")),
                  mock.patch.object(P, "duree", return_value=2.0),
                  mock.patch.object(P, "transcrire", return_value=brut)):
            f.start()
            self.addCleanup(f.stop)

    def test_un_defaut_inattendu_de_la_traduction_finit_aussi_prete_avec_l_alerte(self):
        """Le transcript est écrit : la traduction qui casse (ici une réponse de claude sans « id », donc une KeyError) ne doit
        pas faire finir l'analyse en « erreur »."""
        self.faux_pipeline_jusqu_a_la_traduction()
        journal = io.StringIO()
        sortie_sans_id = {"traductions": [{"texte": "Un en un."}]}
        with mock.patch.object(P, "claude_json", return_value=sortie_sans_id), contextlib.redirect_stderr(journal):
            P.analyser(self.ident, "https://x.com/a/status/1")
        meta = self.meta()
        self.assertEqual((meta["etape"], meta["detail"]), ("pret", ""))
        self.assertIn("Traduction indisponible", meta["alerte"])
        self.assertNotIn("'id'", meta["alerte"])                              # pas le texte brut de la KeyError
        self.assertIn("KeyError", journal.getvalue())                         # le détail reste au journal
        transcript = P.lire_json(P.dossier(self.ident) / "transcript.json")   # et le transcript est bien là
        self.assertEqual(transcript["paragraphes"][0]["texte"], "One in one.")

    def test_n_importe_quelle_exception_de_la_traduction_finit_prete(self):
        self.faux_pipeline_jusqu_a_la_traduction()
        for erreur in (KeyError("id"), ZeroDivisionError("boum"), TypeError("x"), OSError("disque")):
            with self.subTest(type(erreur).__name__):
                P.maj_meta(self.ident, etape="traduction", alerte="")
                with mock.patch.object(P, "traduire", side_effect=erreur), contextlib.redirect_stderr(io.StringIO()):
                    P.analyser(self.ident, "https://x.com/a/status/1")
                self.assertEqual(self.meta()["etape"], "pret")
                self.assertIn("Traduction indisponible", self.meta()["alerte"])

    def test_une_panne_avant_la_traduction_finit_toujours_en_erreur(self):
        """Le contraire : seule la traduction est adoucie ; un téléchargement qui casse reste une erreur."""
        with mock.patch.object(P, "telecharger", side_effect=RuntimeError("lien cassé")), contextlib.redirect_stderr(io.StringIO()):
            P.analyser(self.ident, "https://x.com/a/status/1")
        self.assertEqual(self.meta()["etape"], "erreur")

    def test_relancer_la_traduction_finit_prete_avec_l_alerte(self):
        with contextlib.redirect_stderr(io.StringIO()):
            P.relancer_traduction(self.ident)
        meta = self.meta()
        self.assertEqual(meta["etape"], "pret")
        self.assertIn("introuvable", meta["alerte"])

    def test_relancer_la_traduction_ne_reste_jamais_bloquee_meme_sur_un_defaut_inattendu(self):
        journal = io.StringIO()
        with mock.patch.object(P, "traduire", side_effect=ZeroDivisionError("boum")), contextlib.redirect_stderr(journal):
            P.relancer_traduction(self.ident)
        meta = self.meta()
        self.assertEqual(meta["etape"], "pret")
        self.assertIn("Traduction indisponible", meta["alerte"])
        self.assertNotIn("boum", meta["alerte"])
        self.assertIn("boum", journal.getvalue())

    def test_une_erreur_definitive_n_appelle_pas_claude_pour_chaque_lot(self):
        paragraphes = [{"id": f"p{i}", "texte": "x"} for i in range(P.TAILLE_LOT * 6)]
        appels = []

        def lot(lot, cible, travail):
            appels.append(lot[0]["id"])
            raise P.ErreurClaude("Claude Code n'est pas connecté à ton compte")

        with mock.patch.object(P, "traduire_lot", lot), mock.patch.object(P, "LOTS_EN_PARALLELE", 1):
            with self.assertRaises(P.ErreurClaude):
                P.traduire(self.ident, paragraphes, "en")
        self.assertEqual(len(appels), 1)

    def test_traduire_lot_ne_reessaie_pas_une_erreur_definitive(self):
        with mock.patch.object(P, "claude_json", side_effect=P.ErreurClaude("Ta limite est atteinte")) as appel:
            with self.assertRaises(P.ErreurClaude) as c:
                P.traduire_lot([{"id": "p1", "texte": "x"}], "français", self.racine)
        self.assertEqual(appel.call_count, 1)
        self.assertEqual(str(c.exception), "Ta limite est atteinte")


class TestMessagesYtdlp(unittest.TestCase):
    def test_les_erreurs_courantes_sont_traduites(self):
        cas = {
            "Unsupported URL: https://exemple.fr/page": "ne mène pas",
            "ERROR: [youtube] abc: Private video. Sign in if you've been granted access to this video": "privée",
            "ERROR: [vimeo] 12: This video is private": "privée",
            "ERROR: Unable to download webpage: <urlopen error [Errno 8] nodename nor servname provided, or not known>": "connexion",
            "ERROR: [generic] Unable to download webpage: HTTPSConnectionPool(host='x', port=443): Max retries exceeded": "connexion",
            "ERROR: unable to download video data: HTTP Error 403: Forbidden": "refuse",
            "ERROR: [youtube] abc: Sign in to confirm your age. This video may be inappropriate for some users.": "refuse",
            "ERROR: [youtube] abc: Video unavailable": "introuvable",
            "ERROR: Unable to download webpage: HTTP Error 404: Not Found": "introuvable",
        }
        for brut, mot in cas.items():
            with self.subTest(brut):
                message = P.phrase_ytdlp(["autre ligne", brut])
                self.assertIsNotNone(message)
                self.assertIn(mot, message)
                self.assertNotIn("ERROR", message)

    def test_ffmpeg_absent_n_est_pas_une_video_introuvable(self):
        """« not found » dit aussi qu'ffmpeg manque : le membre ne doit pas aller vérifier un lien qui est bon, mais relancer
        l'installation."""
        for brut in ("ERROR: Postprocessing: ffprobe and ffmpeg not found. Please install or provide the path using --ffmpeg-location",
                     "ERROR: ffmpeg not found. Please install or provide the path using --ffmpeg-location",
                     "ERROR: ffprobe not found. Please install or provide the path using --ffmpeg-location",
                     "ERROR: Postprocessing: ffmpeg is not installed"):
            with self.subTest(brut):
                message = P.phrase_ytdlp(["autre ligne", brut])
                self.assertIsNotNone(message)
                self.assertIn("ffmpeg", message)
                self.assertIn("bash installer.sh", message)
                self.assertNotIn("lien", message)
                self.assertNotIn("introuvable", message)

    def test_un_vrai_404_reste_une_video_introuvable(self):
        message = P.phrase_ytdlp(["ERROR: Unable to download webpage: HTTP Error 404: Not Found"])
        self.assertIn("lien cassé", message)

    def test_une_erreur_inconnue_n_est_pas_traduite(self):
        self.assertIsNone(P.phrase_ytdlp(["ERROR: quelque chose d'imprévu"]))

    def test_telecharger_traduit_et_garde_le_brut_au_journal(self):
        brut = "ERROR: [youtube] abc: Private video. Sign in if you've been granted access to this video"
        journal = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(P, "DATA", Path(tmp)), \
                mock.patch.object(P, "lancer_ytdlp", return_value=(False, ["[youtube] abc: Downloading", brut])), \
                contextlib.redirect_stderr(journal):
            (Path(tmp) / "essai").mkdir()
            with self.assertRaises(RuntimeError) as c:
                P.telecharger("essai", "https://youtu.be/abc")
        self.assertIn("privée", str(c.exception))
        self.assertNotIn("Sign in", str(c.exception))
        self.assertIn(brut, journal.getvalue())

    def test_telecharger_garde_les_lignes_d_une_erreur_inconnue(self):
        journal = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(P, "DATA", Path(tmp)), \
                mock.patch.object(P, "lancer_ytdlp", return_value=(False, ["ERROR: quelque chose d'imprévu"])), \
                contextlib.redirect_stderr(journal):
            (Path(tmp) / "essai").mkdir()
            with self.assertRaises(RuntimeError) as c:
                P.telecharger("essai", "https://youtu.be/abc")
        self.assertIn("quelque chose d'imprévu", str(c.exception))
        self.assertIn("quelque chose d'imprévu", journal.getvalue())


class TestChrome(Maison):
    def chrome(self, dossier):
        return executable(Path(dossier) / "Google Chrome.app/Contents/MacOS/Google Chrome")

    def test_dans_applications(self):
        applications = self.racine / "Applications"
        voulu = self.chrome(applications)
        with mock.patch.object(P, "DOSSIERS_APPLICATIONS", (applications, self.maison / "Applications")):
            self.assertEqual(P.trouver_chrome(), str(voulu))

    def test_dans_les_applications_du_membre(self):
        voulu = self.chrome(self.maison / "Applications")
        with mock.patch.object(P, "DOSSIERS_APPLICATIONS", (self.racine / "Applications", self.maison / "Applications")):
            self.assertEqual(P.trouver_chrome(), str(voulu))

    def test_absent(self):
        with mock.patch.object(P, "DOSSIERS_APPLICATIONS", (self.racine / "Applications", self.maison / "Applications")):
            self.assertIsNone(P.trouver_chrome())

    def test_le_pdf_part_avec_le_chrome_trouve_et_dit_quand_il_manque(self):
        with mock.patch.object(P, "DOSSIERS_APPLICATIONS", (self.racine / "Applications",)):
            with self.assertRaises(RuntimeError) as c:
                P.imprimer_pdf("http://127.0.0.1:1/x", self.racine / "x.pdf")
            self.assertIn("Google Chrome est introuvable", str(c.exception))
            voulu = self.chrome(self.racine / "Applications")
            lances = []

            class FauxProc:
                def __init__(self, commande, **kw):
                    lances.append(commande)
                    sortie = [a for a in commande if a.startswith("--print-to-pdf=")][0].split("=", 1)[1]
                    Path(sortie).write_bytes(b"%PDF" + b"0" * 2000)

                def wait(self, timeout=None):
                    return 0

            with mock.patch("pipeline.subprocess.Popen", FauxProc):
                sortie = P.imprimer_pdf("http://127.0.0.1:1/x", self.racine / "x.pdf")
        self.assertEqual(lances[0][0], str(voulu))
        self.assertTrue(sortie.exists())


@unittest.skipUnless(NODE, "node n'est pas installé : la capture de la landing n'est pas essayée")
class TestChromeDeLaCapture(Maison):
    """capturer_landing.mjs lance le Chrome de /Applications ou celui de ~/Applications. Le Chrome d'essai écrit son
    chemin puis laisse la capture échouer vite (le port qu'il annonce est fermé) : rien n'est photographié."""

    def lancer(self, applications):
        marque = self.racine / "lance.txt"
        for dossier in applications:
            executable(Path(dossier) / "Google Chrome.app/Contents/MacOS/Google Chrome", f"""#!/bin/bash
echo "$0" >> "{marque}"
for a in "$@"; do case "$a" in --user-data-dir=*) printf '1\n/devtools\n' > "${{a#--user-data-dir=}}/DevToolsActivePort";; esac; done
""")
        env = {**os.environ, "ANALYSE_VSL_APPLICATIONS": ":".join(str(a) for a in applications)}
        env.pop("CHROME", None)
        fini = subprocess.run([NODE, str(P.ICI / "capturer_landing.mjs"), "http://127.0.0.1:9/", str(self.racine / "sortie")],
                              capture_output=True, text=True, timeout=60, env=env)
        return marque.read_text(encoding="utf-8").splitlines() if marque.exists() else [], fini

    def test_chrome_des_applications_du_membre(self):
        lances, fini = self.lancer([self.racine / "A", self.maison / "Applications"])
        self.assertNotEqual(fini.returncode, 0)
        self.assertEqual(lances, [str(self.racine / "A/Google Chrome.app/Contents/MacOS/Google Chrome")])

    def test_chrome_introuvable_dit_pourquoi(self):
        env = {**os.environ, "ANALYSE_VSL_APPLICATIONS": str(self.racine / "vide")}
        env.pop("CHROME", None)
        fini = subprocess.run([NODE, str(P.ICI / "capturer_landing.mjs"), "http://127.0.0.1:9/", str(self.racine / "sortie")],
                              capture_output=True, text=True, timeout=60, env=env)
        self.assertEqual(fini.returncode, 1)
        self.assertIn("Google Chrome est introuvable", fini.stderr)


if __name__ == "__main__":
    unittest.main()
