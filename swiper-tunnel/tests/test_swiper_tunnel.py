"""Tests de /swiper-tunnel : les scripts du skill, sur des données jetables. Rien ne sort sur le réseau, aucun Chrome ne s'ouvre.

Lancer : python3 -m unittest discover -s tests -v   (depuis le dossier swiper-tunnel)
Ce que ces tests ne couvrent pas : la capture réelle d'une page par Chrome, le téléchargement réel de sous-titres et la
connexion réelle à une boîte email. Ceux-là se vérifient à la main (voir le README).
"""
from __future__ import annotations

import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from email.message import EmailMessage
from pathlib import Path
from unittest import mock

RACINE = Path(__file__).resolve().parent.parent
SCRIPTS = RACINE / "skill" / "scripts"
sys.path.insert(0, str(SCRIPTS))

import capturer_page  # noqa: E402
import chemins  # noqa: E402
import indexer_tunnel  # noqa: E402
import lire_boite_swipe as boite  # noqa: E402
import recuperer_video  # noqa: E402
import reparer_liens  # noqa: E402
import verifier_templates  # noqa: E402
import vtt_vers_note  # noqa: E402

try:
    from PIL import Image
except ImportError:  # pragma: no cover
    Image = None


def lancer(module, *arguments):
    """Lance `module.main()` comme en ligne de commande. Rend (code de sortie, sortie standard, sortie d'erreur)."""
    sortie, erreur = io.StringIO(), io.StringIO()
    code = 0
    with mock.patch.object(sys, "argv", [module.__name__, *arguments]), redirect_stdout(sortie), redirect_stderr(erreur):
        try:
            module.main()
        except SystemExit as fin:
            code = fin.code if isinstance(fin.code, int) else 1
    return code, sortie.getvalue(), erreur.getvalue()


class OSJetable(unittest.TestCase):
    """Un faux OS Copywriting : un dossier qui a son `swipe/`."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.os = Path(tmp.name).resolve() / "mon-os"
        (self.os / "swipe").mkdir(parents=True)
        self.tunnel = self.os / "a-moi" / "swipe-tunnels" / "marque-essai-2026"


class TestChemins(OSJetable):
    def test_os_explicite(self):
        self.assertEqual(chemins.dossier_os(str(self.os)), self.os)

    def test_un_dossier_sans_swipe_est_refuse(self):
        with self.assertRaises(SystemExit), redirect_stderr(io.StringIO()) as erreur:
            chemins.dossier_os(str(self.os.parent))
        self.assertIn("pas un OS Copywriting", erreur.getvalue())

    def test_l_os_se_trouve_depuis_un_sous_dossier(self):
        (self.os / "regles").mkdir()
        ancien = Path.cwd()
        os.chdir(self.os / "regles")
        self.addCleanup(os.chdir, ancien)
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop(chemins.VARIABLE, None)
            self.assertEqual(chemins.dossier_os(), self.os)

    def test_hors_d_un_os_le_message_dit_quoi_faire(self):
        ancien = Path.cwd()
        os.chdir(tempfile.gettempdir())
        self.addCleanup(os.chdir, ancien)
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop(chemins.VARIABLE, None)
            with self.assertRaises(SystemExit), redirect_stderr(io.StringIO()) as erreur:
                chemins.dossier_os()
        self.assertIn("--os", erreur.getvalue())

    def test_noms_dangereux_refuses(self):
        for slug in ("../autre", "Majuscule", "a/b", "", "-x", "a--b"):
            with self.assertRaises(SystemExit), redirect_stderr(io.StringIO()):
                chemins.verifier_slug(slug)
        for nom in ("../x", "a/b", ".cache", ""):
            with self.assertRaises(SystemExit), redirect_stderr(io.StringIO()):
                chemins.verifier_nom(nom)
        self.assertEqual(chemins.verifier_slug("marque-nom-2026"), "marque-nom-2026")
        self.assertEqual(chemins.verifier_nom("2026-11-27-page-offre"), "2026-11-27-page-offre")


@unittest.skipUnless(Image, "Pillow sert seulement à fabriquer des JPEG d'essai")
class TestPdfEtTexte(OSJetable):
    def jpeg(self, nom, largeur, hauteur, mode="RGB"):
        chemin = self.os / nom
        Image.new(mode, (largeur, hauteur), 200).save(chemin, "JPEG")
        return chemin

    def test_dimensions_jpeg(self):
        self.assertEqual(capturer_page.dimensions_jpeg(self.jpeg("a.jpg", 320, 200).read_bytes()), (320, 200, 3))
        self.assertEqual(capturer_page.dimensions_jpeg(self.jpeg("b.jpg", 50, 70, "L").read_bytes()), (50, 70, 1))

    def test_le_pdf_est_bien_forme(self):
        pdf = self.os / "essai.pdf"
        n = capturer_page.ecrire_pdf([self.jpeg("a.jpg", 1280, 1815), self.jpeg("b.jpg", 1280, 900)], pdf)
        octets = pdf.read_bytes()
        self.assertEqual(n, 2)
        self.assertTrue(octets.startswith(b"%PDF-1.4"))
        self.assertTrue(octets.rstrip().endswith(b"%%EOF"))
        self.assertIn(b"/Count 2", octets)
        # chaque entrée de la table xref pointe vraiment sur « N 0 obj » : un PDF dont les décalages mentent ne s'ouvre pas
        debut = int(re.search(rb"startxref\n(\d+)", octets).group(1))
        entrees = re.findall(rb"(\d{10}) 00000 n ", octets[debut:])
        self.assertEqual(len(entrees), 2 + 3 * 2)   # le catalogue, la liste des pages, puis 3 objets par image
        for numero, decalage in enumerate(entrees, 1):
            self.assertTrue(octets[int(decalage):].startswith(b"%d 0 obj" % numero), numero)

    def test_un_fichier_qui_n_est_pas_un_jpeg_est_refuse(self):
        faux = self.os / "faux.jpg"
        faux.write_bytes(b"pas une image")
        with self.assertRaises(ValueError):
            capturer_page.dimensions_jpeg(faux.read_bytes())


class TestTexteDeLaPage(unittest.TestCase):
    def test_blocs_separes_par_une_ligne_vide(self):
        donnees = {"textes": [
            {"page": 0, "y": 10, "h": 20, "texte": "Titre"},
            {"page": 0, "y": 32, "h": 20, "texte": "suite du titre"},
            {"page": 0, "y": 120, "h": 16, "texte": "Un autre bloc"},
            {"page": 1, "y": 5, "h": 16, "texte": "Page suivante"},
        ]}
        self.assertEqual(capturer_page.texte_de(donnees), "Titre\nsuite du titre\n\nUn autre bloc\nPage suivante")

    def test_page_sans_texte(self):
        self.assertEqual(capturer_page.texte_de({}), "")


VTT = """WEBVTT
Kind: captions
Language: en

00:00:01.000 --> 00:00:03.000
Bonjour <c>tout le monde</c>

00:00:03.000 --> 00:00:05.000
Bonjour tout le monde
voici la suite

00:01:10.000 --> 00:01:12.000
Le prix est de 97 euros
"""


class TestVideo(OSJetable):
    def test_vtt_dedoublonne_et_groupe_par_minute(self):
        vtt = self.os / "x.vtt"
        vtt.write_text(VTT, encoding="utf-8")
        self.assertEqual(vtt_vers_note.par_minute(vtt_vers_note.lire_vtt(vtt)),
                         [(0, "Bonjour tout le monde voici la suite"), (1, "Le prix est de 97 euros")])

    def test_la_note_est_rangee_dans_les_bruts(self):
        vtt = self.os / "x.vtt"
        vtt.write_text(VTT, encoding="utf-8")
        code, sortie, _ = lancer(vtt_vers_note, str(vtt), "marque-essai-2026", "2026-11-27-video", "Ma vidéo",
                                 "https://exemple.test/v", "--os", str(self.os))
        note = self.tunnel / "bruts" / "videos" / "2026-11-27-video.md"
        self.assertEqual(code, 0, sortie)
        texte = note.read_text(encoding="utf-8")
        self.assertIn("source: https://exemple.test/v", texte)
        self.assertIn("**[01:00]** Le prix est de 97 euros", texte)
        self.assertIn("**[00:00]** Bonjour tout le monde voici la suite", texte)

    def faux_telechargement(self, avec_piste):
        def telecharger(yt_dlp, url, dossier, langues):
            if avec_piste:
                (dossier / "abc.en-orig.vtt").write_text(VTT, encoding="utf-8")
            return sorted(dossier.glob("*.vtt")), "Ma vidéo", ""
        return telecharger

    def test_recuperer_une_video_avec_sous_titres(self):
        with mock.patch.object(recuperer_video, "trouver_yt_dlp", return_value="yt-dlp"), \
                mock.patch.object(recuperer_video, "telecharger_sous_titres", self.faux_telechargement(True)):
            code, sortie, _ = lancer(recuperer_video, "https://exemple.test/v", "marque-essai-2026", "2026-11-27-v", "--os", str(self.os))
        self.assertEqual(code, 0, sortie)
        self.assertIn("en-orig", sortie)
        self.assertTrue((self.tunnel / "bruts" / "videos" / "2026-11-27-v.md").is_file())

    def test_sans_sous_titres_le_code_est_2_et_rien_n_est_ecrit(self):
        with mock.patch.object(recuperer_video, "trouver_yt_dlp", return_value="yt-dlp"), \
                mock.patch.object(recuperer_video, "telecharger_sous_titres", self.faux_telechargement(False)):
            code, sortie, _ = lancer(recuperer_video, "https://exemple.test/v", "marque-essai-2026", "2026-11-27-v", "--os", str(self.os))
        self.assertEqual(code, 2)
        self.assertIn("Analyse VSL", sortie)
        self.assertFalse((self.tunnel / "bruts" / "videos" / "2026-11-27-v.md").exists())

    def test_un_brut_existant_n_est_jamais_ecrase(self):
        dossier = self.tunnel / "bruts" / "videos"
        dossier.mkdir(parents=True)
        (dossier / "2026-11-27-v.md").write_text("ancien", encoding="utf-8")
        with mock.patch.object(recuperer_video, "trouver_yt_dlp", return_value="yt-dlp"), \
                mock.patch.object(recuperer_video, "telecharger_sous_titres", self.faux_telechargement(True)):
            code, _, erreur = lancer(recuperer_video, "https://exemple.test/v", "marque-essai-2026", "2026-11-27-v", "--os", str(self.os))
        self.assertEqual(code, 1)
        self.assertIn("existe déjà", erreur)
        self.assertEqual((dossier / "2026-11-27-v.md").read_text(encoding="utf-8"), "ancien")


class TestBoite(OSJetable):
    def message(self):
        m = EmailMessage()
        m["Subject"] = "Ta place est réservée !"
        m["From"] = "Auteur <contact@exemple.test>"
        m["Date"] = "Fri, 27 Nov 2026 10:00:00 +0100"
        m.set_content("Bonjour,\nRegarde ici : https://exemple.test/video, puis https://exemple.test/offre.\nEt encore https://exemple.test/video")
        return m

    def test_criteres_imap_avec_mois_en_anglais(self):
        self.assertEqual(boite.critere("exemple.test", "2026-11-01", "2026-12-05"),
                         ["FROM", '"exemple.test"', "SINCE", "01-Nov-2026", "BEFORE", "05-Dec-2026"])
        self.assertEqual(boite.critere(None, None, None), ["ALL"])

    def test_critere_refuse_un_guillemet(self):
        with self.assertRaises(SystemExit), redirect_stderr(io.StringIO()):
            boite.critere('a" OR ALL', None, None)

    def test_liens_dedoublonnes_dans_l_ordre(self):
        texte = boite.texte_du_message(self.message())
        self.assertEqual(boite.liens_du_message(texte), ["https://exemple.test/video", "https://exemple.test/offre"])

    def test_le_brut_est_ecrit_avec_ses_liens(self):
        message = self.message()
        texte = boite.texte_du_message(message)
        dossier = self.tunnel / "bruts" / "emails"
        dossier.mkdir(parents=True)
        chemin = boite.ecrire_brut(message, texte, boite.liens_du_message(texte), dossier)
        self.assertEqual(chemin.name, "2026-11-27-ta-place-est-reservee.md")
        contenu = chemin.read_text(encoding="utf-8")
        self.assertIn("1. https://exemple.test/video", contenu)
        self.assertIn("2. https://exemple.test/offre", contenu)

    def test_le_fichier_de_reglages_se_prepare_en_lecture_privee_et_refuse_les_marques(self):
        reglages = self.os / "reglages" / "boite.env"
        with mock.patch.object(boite, "FICHIER_REGLAGES", reglages):
            code, _, _ = lancer(boite, "--preparer")
            self.assertEqual(code, 0)
            self.assertEqual(reglages.stat().st_mode & 0o777, 0o600)
            with self.assertRaises(SystemExit), redirect_stderr(io.StringIO()) as erreur:
                boite.charger_env()
            self.assertIn("A_COLLER", erreur.getvalue())
            code, _, erreur = lancer(boite, "--preparer")   # un deuxième passage n'écrase rien
            self.assertEqual(code, 1)
            reglages.write_text("SWIPE_IMAP_USER=a@exemple.test\nSWIPE_IMAP_PASSWORD='abcd efgh'\n", encoding="utf-8")
            self.assertEqual(boite.charger_env()["SWIPE_IMAP_PASSWORD"], "abcd efgh")

    def test_la_connexion_est_toujours_en_lecture_seule(self):
        faux = mock.MagicMock()
        with mock.patch.object(boite.imaplib, "IMAP4_SSL", return_value=faux):
            boite.connecter({"SWIPE_IMAP_USER": "a@exemple.test", "SWIPE_IMAP_PASSWORD": "abcd efgh"}, "INBOX")
        faux.login.assert_called_once_with("a@exemple.test", "abcdefgh")
        faux.select.assert_called_once_with('"INBOX"', readonly=True)


class TestFiches(OSJetable):
    def ecrire(self, chemin, texte):
        chemin.parent.mkdir(parents=True, exist_ok=True)
        chemin.write_text(texte, encoding="utf-8")

    def test_l_index_est_regenere_depuis_les_frontmatter(self):
        self.ecrire(self.tunnel / "01-pub-accroche.md",
                    "---\ntunnel: marque-essai-2026\nordre: 01\ntype: pub\nrole: accroche payante\nmecanisme: curiosité, preuve | chiffrée\n---\n# x\n")
        self.ecrire(self.tunnel / "_carte.md", "---\ntype: tunnel\ntunnel: marque-essai-2026\n---\n# carte\n")
        self.ecrire(self.tunnel / "templates" / "email-relance.md",
                    "---\ntype: template\ntunnel: marque-essai-2026\nrole-tunnel: >-\n  Relance de J+2.\nmecanisme: rareté\n---\n")
        self.ecrire(self.tunnel / "bruts" / "pages" / "x.md", "pas indexé")
        self.ecrire(self.tunnel / "02-sans-entete.md", "rien")
        code, sortie, _ = lancer(indexer_tunnel, "--os", str(self.os))
        index = (self.os / "a-moi" / "swipe-tunnels" / "INDEX.md").read_text(encoding="utf-8")
        self.assertEqual(code, 0, sortie)
        self.assertIn("| `marque-essai-2026/01-pub-accroche.md` | marque-essai-2026 | pub | accroche payante | curiosité, preuve / chiffrée |", index)
        self.assertIn("| `marque-essai-2026/templates/email-relance.md` | marque-essai-2026 | template | Relance de J+2. | rareté |", index)
        self.assertIn("marque-essai-2026/_carte.md", index)
        self.assertNotIn("bruts", index)
        self.assertIn("02-sans-entete.md n'a pas de frontmatter", sortie)

    def test_les_liens_se_recalent_sur_le_numero_et_a_blanc_rien_n_est_ecrit(self):
        self.ecrire(self.tunnel / "01-pub-accroche.md", "Suite : [la page](02-page-devinee.md) et [la carte](_carte.md) et [web](https://x.test/03-a.md)\n")
        self.ecrire(self.tunnel / "02-page-offre-reelle.md", "Retour : [la pub](01-pub-accroche.md#haut)\n")
        avant = (self.tunnel / "01-pub-accroche.md").read_text(encoding="utf-8")
        code, sortie, _ = lancer(reparer_liens, "marque-essai-2026", "--os", str(self.os))
        self.assertEqual(code, 0)
        self.assertIn("02-page-devinee  ->  02-page-offre-reelle", sortie)
        self.assertEqual((self.tunnel / "01-pub-accroche.md").read_text(encoding="utf-8"), avant)
        lancer(reparer_liens, "marque-essai-2026", "--appliquer", "--os", str(self.os))
        apres = (self.tunnel / "01-pub-accroche.md").read_text(encoding="utf-8")
        self.assertIn("[la page](02-page-offre-reelle.md)", apres)
        self.assertIn("[la carte](_carte.md)", apres)
        self.assertIn("(https://x.test/03-a.md)", apres)
        self.assertIn("(01-pub-accroche.md#haut)", (self.tunnel / "02-page-offre-reelle.md").read_text(encoding="utf-8"))

    def test_les_templates_sont_controles(self):
        base = "---\ntype: template\npour: email\nmecanisme: rareté\ntunnel: marque-essai-2026\nrole-tunnel: >-\n  Relance.\nsource: relevé\n---\n"
        self.ecrire(self.tunnel / "templates" / "bon.md", base + "BLOC : 40 mots.\n")
        self.ecrire(self.tunnel / "templates" / "incomplet.md", "---\ntype: template\n---\nBLOC\n")
        self.ecrire(self.tunnel / "templates" / "copie.md", base + "Rejoins Marque Essai pour 97 euros.\n")
        self.ecrire(self.tunnel / "mots-origine.txt", "# propres au tunnel\nMarque Essai\n97 euros\n")
        code, sortie, _ = lancer(verifier_templates, "marque-essai-2026", "--os", str(self.os))
        self.assertEqual(code, 1)
        self.assertNotIn("bon.md :", sortie)
        self.assertIn("incomplet.md : champ `pour` absent ou vide", sortie)
        self.assertIn("copie.md : contenu d'origine : « Marque Essai »", sortie)
        self.assertIn("copie.md : contenu d'origine : « 97 euros »", sortie)

    def test_sans_liste_de_mots_le_controle_le_dit(self):
        base = "---\ntype: template\npour: email\nmecanisme: rareté\ntunnel: t\nrole-tunnel: Relance.\nsource: relevé\n---\nBLOC\n"
        self.ecrire(self.tunnel / "templates" / "bon.md", base)
        code, sortie, _ = lancer(verifier_templates, "marque-essai-2026", "--os", str(self.os))
        self.assertEqual(code, 0)
        self.assertIn("pas de `mots-origine.txt`", sortie)


class TestCitations(OSJetable):
    def lancer(self, fiche, *bruts):
        return subprocess.run([sys.executable, str(SCRIPTS / "verifier_citations.py"), str(fiche), *map(str, bruts)],
                              capture_output=True, text=True, timeout=30)

    def test_une_citation_inventee_est_refusee(self):
        brut = self.os / "brut.txt"
        brut.write_text("Le prix est de 97 euros, une seule fois. Garantie de 30 jours.", encoding="utf-8")
        fiche = self.os / "fiche.md"
        fiche.write_text("> « Le prix est de 97 euros, une seule fois »\n> « Garantie de 60 jours »\n", encoding="utf-8")
        fini = self.lancer(fiche, brut)
        self.assertEqual(fini.returncode, 1)
        self.assertIn("ABSENTE  « Garantie de 60 jours »", fini.stdout)
        self.assertIn("1 citation(s) retrouvée(s)", fini.stdout)


class TestInstalleur(unittest.TestCase):
    @unittest.skipUnless(shutil.which("yt-dlp") and shutil.which("node") and Path("/Applications/Google Chrome.app").is_dir(),
                         "l'essai réel de l'installeur suppose yt-dlp, node et Chrome déjà installés (rien ne doit s'installer)")
    def test_le_lien_est_pose_sans_rien_ecraser(self):
        with tempfile.TemporaryDirectory() as maison:
            env = {**os.environ, "HOME": maison}
            env.pop("CLAUDE_CONFIG_DIR", None)
            for _ in range(2):   # une deuxième fois : rien ne change, rien ne casse
                fini = subprocess.run(["bash", str(RACINE / "installer.sh")], capture_output=True, text=True, env=env, timeout=120)
                self.assertEqual(fini.returncode, 0, fini.stderr)
            lien = Path(maison) / ".claude" / "skills" / "swiper-tunnel"
            self.assertTrue(lien.is_symlink())
            self.assertEqual(lien.resolve(), (RACINE / "skill").resolve())
            self.assertTrue((lien / "SKILL.md").is_file())
            lien.unlink()
            lien.mkdir()   # un vrai dossier qui n'est pas le nôtre : l'installeur refuse d'y toucher
            (lien / "perso.txt").write_text("à moi", encoding="utf-8")
            fini = subprocess.run(["bash", str(RACINE / "installer.sh")], capture_output=True, text=True, env=env, timeout=120)
            self.assertNotEqual(fini.returncode, 0)
            self.assertEqual((lien / "perso.txt").read_text(encoding="utf-8"), "à moi")

    def test_syntaxe_valide(self):
        fini = subprocess.run(["bash", "-n", str(RACINE / "installer.sh")], capture_output=True, text=True, timeout=30)
        self.assertEqual(fini.returncode, 0, fini.stderr)


class TestAucuneFuite(unittest.TestCase):
    """Le dépôt est public : rien de personnel ne doit rester dans ce dossier."""

    # écrits en morceaux : ce fichier ne doit pas se dénoncer lui-même
    INTERDITS = ["char" + "les", "copy" + r"\s?house", "copy" + "house", r"\bsrv" + r"1\b", "fren" + "chy", "no" + "tion",
                 r"/Users/(?!toi\b|marie\b)[A-Za-z]", r"\bsk-[A-Za-z0-9-]{8,}", r"[\w.+-]+@[\w-]+\.(?!test\b)[a-z]{2,}",
                 "ga" + "dzhi", "cail" + "leau", "mone" + "tise", "cat" + "toni", "hormo" + "zi"]

    def test_aucun_mot_chemin_ni_cle_personnel(self):
        motifs = [re.compile(m, re.I) for m in self.INTERDITS]
        trouvees = []
        for chemin in sorted(RACINE.rglob("*")):
            relatif = chemin.relative_to(RACINE)
            if not chemin.is_file() or {"__pycache__", ".git"} & set(relatif.parts) or chemin.suffix in {".pyc", ".DS_Store"}:
                continue
            if chemin == Path(__file__).resolve():
                continue
            for i, ligne in enumerate(chemin.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                if any(m.search(ligne) for m in motifs):
                    trouvees.append(f"{relatif}:{i}")
        self.assertEqual(trouvees, [], "du personnel est resté dans : " + ", ".join(trouvees[:20]))


if __name__ == "__main__":
    unittest.main()
