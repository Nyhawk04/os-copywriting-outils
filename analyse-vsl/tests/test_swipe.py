"""Tests de swipe.py : « Ranger dans mon swipe », de la fiche PDF jusqu'à la fiche rangée dans `a-moi/swipe-vsl/`.

Chaque test travaille dans des données jetables (`P.DATA`) et dans un dossier OS Copywriting jetable ; le modèle (Claude)
et Chrome (le PDF) sont remplacés : rien ne part au dehors.
"""
import contextlib
import io
import json
import os
import re
import sys
import threading
import time
import unittest
import urllib.error
import urllib.request
import tempfile
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

import app
import enregistrements as EN
import pipeline as P
import swipe as S
import swipe_os as Q
import swipe_resume as SR
from tests import fixtures as F
from tests.test_enregistrements import prise_finie
from tests.test_swipe_os import SLUG_ESSAI, racine_temporaire, setUpModule, tearDownModule  # noqa: F401  (le chemin des données)

IDENT = "essai"


def donnees_temporaires(test):
    """Un P.DATA jetable avec l'analyse « essai » : meta (prête), transcript, notes et une fausse vidéo."""
    tmp = tempfile.TemporaryDirectory()
    test.addCleanup(tmp.cleanup)
    patch = mock.patch.object(P, "DATA", Path(tmp.name))
    patch.start()
    test.addCleanup(patch.stop)
    d = P.dossier(IDENT)
    d.mkdir()
    P.ecrire_json(d / "meta.json", F.meta_essai())
    P.ecrire_json(d / "transcript.json", F.transcript_essai())
    P.ecrire_json(d / "notes.json", F.notes_essai())
    (d / "video.mp4").write_bytes(b"fausse video")
    return d


def interdire_le_reel(test):
    """Filet de sécurité : si un test laissait partir un vrai appel au modèle (le cas d'un `ranger` lancé avec ses
    valeurs par défaut), l'appel échoue au lieu de partir."""
    patch = mock.patch.object(P, "claude_json", side_effect=AssertionError("pas d'appel réel dans les tests"))
    patch.start()
    test.addCleanup(patch.stop)


def swipe_de(ident=IDENT):
    return P.lire_json(P.dossier(ident) / "meta.json")["swipe"]


def prise_gardee(titre, garder=True):
    """Une vraie prise (un MP4 fabriqué par ffmpeg, passé par l'API du module), gardée ou laissée « à décider ».
    Rend son numéro."""
    v = prise_finie(IDENT)
    EN.modifier(IDENT, v["n"], titre=titre, garder=garder)
    return v["n"]


def attendre_la_fin(test, ident=IDENT, delai=10):
    """Attend que le rangement de `ident` soit terminé (le fil a libéré son verrou)."""
    fin = time.time() + delai
    while S.rangement_en_cours(ident):
        if time.time() > fin:
            test.fail("le rangement ne s'est pas terminé")
        time.sleep(0.01)


class TestEtatSwipe(unittest.TestCase):
    def setUp(self):
        self.d = donnees_temporaires(self)

    def test_fusionne_la_fiche_cle_par_cle(self):
        S.etat_swipe(IDENT, etape="fiche", fiche={"slug": "a", "chemin": "c"})
        rendu = S.etat_swipe(IDENT, fiche={"erreur": "oups"})
        self.assertEqual(rendu["fiche"], {"slug": "a", "chemin": "c", "erreur": "oups"})
        self.assertEqual(rendu["etape"], "fiche")
        self.assertEqual(swipe_de(), rendu)

    def test_garde_le_reste_de_meta(self):
        S.etat_swipe(IDENT, etape="pdf")
        meta = P.lire_json(self.d / "meta.json")
        self.assertEqual(meta["titre"], F.meta_essai()["titre"])
        self.assertEqual(meta["etape"], "pret")  # l'étape de l'analyse n'est pas celle du rangement

    def test_maj_meta_ne_perd_aucune_ecriture_concurrente(self):
        """Le rangement et le pipeline écrivent le même meta.json : sans verrou, une écriture en écrase une autre."""
        fils = [threading.Thread(target=lambda i=i: [P.maj_meta(IDENT, **{f"k{i}_{j}": j}) for j in range(25)])
                for i in range(8)]
        ancien = sys.getswitchinterval()
        sys.setswitchinterval(1e-6)
        try:
            for f in fils:
                f.start()
            for f in fils:
                f.join(30)
        finally:
            sys.setswitchinterval(ancien)
        meta = P.lire_json(self.d / "meta.json")
        manquantes = [f"k{i}_{j}" for i in range(8) for j in range(25) if f"k{i}_{j}" not in meta]
        self.assertEqual(manquantes, [])

    def test_etat_swipe_et_pipeline_ne_s_ecrasent_pas(self):
        def pipeline():
            for j in range(40):
                P.maj_meta(IDENT, detail=f"Téléchargement : {j} %")

        def rangement():
            for j in range(40):
                S.etat_swipe(IDENT, detail=f"étape {j}")

        fils = [threading.Thread(target=pipeline), threading.Thread(target=rangement)]
        for f in fils:
            f.start()
        for f in fils:
            f.join(30)
        meta = P.lire_json(self.d / "meta.json")
        self.assertEqual(meta["swipe"]["detail"], "étape 39")
        self.assertEqual(meta["titre"], F.meta_essai()["titre"])



class TestPdfSwipe(unittest.TestCase):
    def setUp(self):
        self.d = donnees_temporaires(self)

    def test_images_des_commentaires_puis_impression(self):
        vus = []
        with mock.patch.object(P, "image_a", side_effect=lambda ident, t: vus.append((ident, t))), \
                mock.patch.object(P, "imprimer_pdf", side_effect=lambda url, sortie: Path(sortie)) as imprimer:
            sortie = S.pdf_swipe(IDENT, 8777)
        self.assertEqual(vus, [(IDENT, 50.0)])  # le commentaire de notes_essai, à 50 s
        imprimer.assert_called_once_with(f"http://127.0.0.1:8777/fiche/{IDENT}?impression=1",
                                         self.d / "fiches" / "fiche-swipe.pdf")
        self.assertEqual(sortie, self.d / "fiches" / "fiche-swipe.pdf")

    def test_un_ancien_pdf_ne_passe_pas_pour_un_pdf_neuf(self):
        (self.d / "fiches").mkdir()
        (self.d / "fiches" / "fiche-swipe.pdf").write_bytes(b"x" * 5000)
        existait = []

        def echec(url, sortie):
            existait.append(Path(sortie).exists())
            raise RuntimeError("Chrome n'a pas fini le PDF en 2 min")

        with mock.patch.object(P, "image_a"), mock.patch.object(P, "imprimer_pdf", side_effect=echec):
            with self.assertRaises(RuntimeError):
                S.pdf_swipe(IDENT, 8777)
        self.assertEqual(existait, [False])  # supprimé avant l'impression : une panne reste une panne

    def test_sans_notes_pas_d_image(self):
        (self.d / "notes.json").unlink()
        with mock.patch.object(P, "image_a") as image, \
                mock.patch.object(P, "imprimer_pdf", side_effect=lambda url, sortie: Path(sortie)):
            S.pdf_swipe(IDENT, 8777)
        image.assert_not_called()



class RangerBase(unittest.TestCase):
    """Le décor d'un rangement : données jetables, dossier OS jetable, faux modèle et faux PDF."""

    def setUp(self):
        self.d = donnees_temporaires(self)
        interdire_le_reel(self)
        self.racine = racine_temporaire(self)
        self.appels = []
        self.pdf_en_panne = None
        self.ports = []
        patch = mock.patch.object(S, "pdf_swipe", self.faux_pdf)
        patch.start()
        self.addCleanup(patch.stop)

    def faux_pdf(self, ident, port):
        self.ports.append(port)
        if self.pdf_en_panne:
            raise RuntimeError(self.pdf_en_panne)
        sortie = P.dossier(ident) / "fiches" / "fiche-swipe.pdf"
        sortie.parent.mkdir(exist_ok=True)
        sortie.write_bytes(b"%PDF-1.4 essai")
        return sortie

    def appel(self, systeme, entree, schema):
        self.appels.append((systeme, entree, schema))
        return F.resume_essai()

    def ranger(self, appel=None, racine=None):
        S.ranger(IDENT, 8777, racine=racine or self.racine, appel=appel or self.appel)

    @property
    def swipe_vsl(self):
        return self.racine / "a-moi" / "swipe-vsl"

    @property
    def dossier_fiche(self):
        return self.swipe_vsl / SLUG_ESSAI

    def fiche(self):
        return (self.dossier_fiche / "fiche.md").read_text(encoding="utf-8")

    def lignes_index(self):
        texte = (self.swipe_vsl / "INDEX.md").read_text(encoding="utf-8")
        return [l for l in texte.split("\n") if f"{SLUG_ESSAI}/fiche.md" in l]

    def os_en_lecture_seule(self):
        os.chmod(self.swipe_vsl, 0o555)
        self.addCleanup(os.chmod, self.swipe_vsl, 0o755)  # avant le nettoyage du dossier temporaire (dernier entré, premier sorti)


class TestRanger(RangerBase):
    def test_rangement_complet(self):
        with mock.patch.object(S, "etat_swipe", wraps=S.etat_swipe) as etat:
            self.ranger()
        etapes = [(c.kwargs["etape"], c.kwargs.get("detail")) for c in etat.call_args_list if "etape" in c.kwargs]
        self.assertEqual([e for e, _ in etapes], ["pdf", "resume", "fiche", "fini"])
        self.assertEqual(dict(etapes)["pdf"], "Fiche PDF")
        self.assertEqual(dict(etapes)["resume"], "Résumé (Claude, environ 1 min)")

        sw = swipe_de()
        self.assertEqual(sw["etape"], "fini")
        self.assertEqual(sw["detail"], "Rangé dans ton OS Copywriting.")
        self.assertEqual(sw["fiche"]["chemin"], f"a-moi/swipe-vsl/{SLUG_ESSAI}/fiche.md")
        self.assertEqual(sw["fiche"]["slug"], SLUG_ESSAI)
        self.assertFalse(sw["fiche"].get("erreur"))
        self.assertEqual(sorted(p.name for p in self.dossier_fiche.iterdir()),
                         ["fiche-annotee.pdf", "fiche.md", "transcript.md"])
        self.assertEqual(sw["avertissements"], [])
        self.assertTrue(sw["range_le"])
        self.assertEqual(self.ports, [8777])
        (ligne,) = self.lignes_index()
        self.assertIn("| E-commerce, Formation |", ligne)          # les tags « Secteur » du résumé

    def test_rien_d_autre_que_la_fiche_n_est_cree(self):
        """Ni envoi au dehors, ni vidéo 720p, ni clé : le rangement ne touche que a-moi/swipe-vsl/ et les données de l'analyse."""
        self.ranger()
        self.assertEqual(sorted(p.name for p in self.racine.iterdir()), ["a-moi", "swipe"])
        self.assertEqual(sorted(p.name for p in (self.racine / "a-moi").iterdir()), ["swipe-vsl"])
        self.assertFalse((self.d / "video-720.mp4").exists())
        self.assertEqual(sorted(swipe_de()), ["avertissements", "detail", "etape", "fiche", "range_le"])

    def test_le_resume_prend_les_tags_de_secteur_du_code(self):
        self.ranger()
        self.assertIn("# Tags Secteur existants : " + ", ".join(SR.SECTEURS) + "\n", self.appels[0][1])
        self.assertIn("# Marques existantes : aucune\n", self.appels[0][1])

    def test_un_os_neuf_recoit_son_dossier_et_son_index(self):
        """Un OS Copywriting qui n'a encore ni `a-moi/swipe-vsl/` ni INDEX : l'app les crée, la ligne y est."""
        neuf = self.racine.parent / (self.racine.name + "-neuf")
        (neuf / "swipe").mkdir(parents=True)
        self.addCleanup(lambda: __import__("shutil").rmtree(neuf, ignore_errors=True))
        self.ranger(racine=neuf)
        index = (neuf / "a-moi" / "swipe-vsl" / "INDEX.md").read_text(encoding="utf-8")
        self.assertTrue(index.startswith("# Mes VSL swipées"))
        self.assertEqual(index.count(f"| `{SLUG_ESSAI}/fiche.md` |"), 1)
        self.assertTrue((neuf / "a-moi" / "swipe-vsl" / SLUG_ESSAI / "fiche.md").is_file())

    def test_echec_resume_arrete_tout(self):
        def en_panne(systeme, entree, schema):
            raise RuntimeError("claude a dépassé 600 s et a été arrêté")

        self.ranger(appel=en_panne)
        sw = swipe_de()
        self.assertEqual(sw["etape"], "erreur")
        self.assertIn("claude a dépassé 600 s", sw["detail"])
        self.assertNotIn("Traceback", sw["detail"])
        self.assertFalse(self.dossier_fiche.exists())
        self.assertEqual(self.lignes_index(), [])

    def test_os_inaccessible_donne_erreur_et_dit_quoi_faire(self):
        self.os_en_lecture_seule()
        self.ranger()
        sw = swipe_de()
        self.assertEqual(sw["etape"], "erreur")
        self.assertIn("Ton OS Copywriting n'a pas pu recevoir la fiche", sw["fiche"]["erreur"])
        self.assertNotIn("range_le", sw)  # rien n'a été rangé : pas de date de rangement
        self.assertIn("Reclique sur le bouton du swipe", sw["detail"])

    def test_echec_pdf_est_un_avertissement_pas_une_erreur(self):
        self.pdf_en_panne = "Chrome n'a pas fini le PDF en 2 min"
        self.ranger()
        sw = swipe_de()
        self.assertEqual(sw["etape"], "fini")
        self.assertEqual(len(sw["avertissements"]), 1)
        self.assertIn("Chrome n'a pas fini le PDF en 2 min", sw["avertissements"][0])
        self.assertIn("PDF", sw["avertissements"][0])
        self.assertFalse((self.dossier_fiche / "fiche-annotee.pdf").exists())
        self.assertTrue((self.dossier_fiche / "fiche.md").is_file())

    def test_une_fiche_sans_son_titre_mes_ajouts_n_est_pas_touchee_et_le_dit(self):
        self.ranger()
        fiche = self.dossier_fiche / "fiche.md"
        fiche.write_text(fiche.read_text(encoding="utf-8").replace("## Mes ajouts", "## Autre titre"), encoding="utf-8")
        avant = fiche.read_bytes()
        self.ranger()
        self.assertEqual(fiche.read_bytes(), avant)
        sw = swipe_de()
        self.assertEqual(sw["etape"], "fini")
        self.assertEqual(sw["avertissements"], [Q.AVERTISSEMENT_SANS_MARQUEUR])

    def test_reclic_reutilise_le_slug(self):
        self.ranger()
        premier = swipe_de()
        self.ranger()
        second = swipe_de()
        self.assertEqual(second["fiche"]["slug"], premier["fiche"]["slug"])
        self.assertEqual(second["fiche"]["chemin"], premier["fiche"]["chemin"])
        self.assertEqual(len(self.lignes_index()), 1)
        self.assertEqual(len(self.appels), 1)  # le résumé est en cache : un seul appel au modèle
        self.assertEqual(second["etape"], "fini")

    def test_reclic_envoie_le_slug_memorise(self):
        P.maj_meta(IDENT, swipe={"fiche": {"slug": "mon-slug", "chemin": "a-moi/swipe-vsl/mon-slug/fiche.md"}})
        recu = {}

        def faux_os(ident, meta, resume, rem, transcript, pdf=None, racine=None, slug=None, videos=(), landing=None):
            recu.update(slug=slug, landing=landing, racine=racine)
            return {"slug": slug, "chemin": "a-moi/swipe-vsl/mon-slug/fiche.md"}

        with mock.patch.object(Q, "ranger_os", faux_os):
            self.ranger()
        self.assertEqual(recu["slug"], "mon-slug")
        self.assertIsNone(recu["landing"])                              # pas de capture de landing : rien à ranger
        self.assertEqual(recu["racine"], self.racine)

    def test_reclic_efface_les_avertissements_et_les_erreurs_de_la_fois_precedente(self):
        self.pdf_en_panne = "Chrome n'a pas fini le PDF en 2 min"
        self.os_en_lecture_seule()
        self.ranger()
        avant = swipe_de()
        self.assertTrue(avant["avertissements"])
        self.assertTrue(avant["fiche"]["erreur"])

        os.chmod(self.swipe_vsl, 0o755)
        self.pdf_en_panne = None
        self.ranger()
        apres = swipe_de()
        self.assertEqual(apres["avertissements"], [])
        self.assertFalse(apres["fiche"]["erreur"])
        self.assertTrue(apres["fiche"]["slug"])
        self.assertEqual(apres["etape"], "fini")

    def test_le_debut_du_rangement_efface_tout_meme_si_le_resume_echoue(self):
        """L'erreur et les avertissements de la fois précédente disparaissent dès le départ, pas seulement en fin de course."""
        self.pdf_en_panne = "Chrome n'a pas fini le PDF en 2 min"
        self.os_en_lecture_seule()
        self.ranger()
        avant = swipe_de()
        self.assertTrue(avant["fiche"]["erreur"] and avant["avertissements"])

        os.chmod(self.swipe_vsl, 0o755)
        self.pdf_en_panne = None
        (self.d / "resume.json").unlink()   # sans cache, le modèle est rappelé : ici il échoue

        def en_panne(systeme, entree, schema):
            raise RuntimeError("claude a dépassé 600 s et a été arrêté")

        self.ranger(appel=en_panne)
        apres = swipe_de()
        self.assertEqual(apres["etape"], "erreur")
        self.assertEqual((apres["fiche"]["erreur"], apres["avertissements"]), ("", []))


class TestRangerV3(RangerBase):
    """Les fiches utiles de bout en bout : la landing, les remarques recopiées, les mesures, les anciens résumés."""

    def poser_la_landing(self):
        (self.d / "landing").mkdir()
        P.ecrire_json(self.d / "landing" / "landing.json", F.landing_essai())
        P.ecrire_json(self.d / "notes.json", F.notes_landing_essai())

    def appel_landing(self, systeme, entree, schema):
        self.appels.append((systeme, entree, schema))
        return F.resume_avec_landing()

    def test_sans_landing_la_fiche_a_les_sections_v3_et_rien_de_la_landing(self):
        self.ranger()
        fiche = self.fiche()
        for present in ("### Mesures", "### À reprendre", "### Mes décisions"):
            self.assertIn(present, fiche)
        for absent in ("landing", "Ce que dit la page", "Mes annotations"):
            self.assertNotIn(absent, fiche)
        self.assertFalse((self.dossier_fiche / "landing.md").exists())
        self.assertIs(self.appels[0][2], SR.SCHEMA_RESUME)
        self.assertEqual(swipe_de()["avertissements"], [])

    def test_avec_landing_la_fiche_la_dit(self):
        self.poser_la_landing()
        self.ranger(appel=self.appel_landing)
        self.assertEqual(sorted(p.name for p in self.dossier_fiche.iterdir()),
                         ["fiche-annotee.pdf", "fiche.md", "landing.md", "transcript.md"])
        self.assertEqual((self.dossier_fiche / "landing.md").read_text(encoding="utf-8").count("Rejoins 5 000 élèves"), 1)
        fiche = self.fiche()
        self.assertIn("[landing.md](landing.md)", fiche)
        self.assertIn("| Prix | non dit dans la VSL | Seulement 97 € une fois. | - |", fiche)
        self.assertIn("- **[page 1] Passage** « programme » : Promesse floue", fiche)
        self.assertIn("# Landing : le texte de la page de vente", self.appels[0][1])     # le modèle a reçu la page
        self.assertEqual(swipe_de()["avertissements"], [])
        self.assertEqual(swipe_de()["etape"], "fini")

    def test_une_landing_abimee_n_empeche_pas_le_rangement(self):
        """Des positions de surlignage qui ne sont pas des nombres : la landing se range quand même, sans erreur."""
        self.poser_la_landing()
        notes = F.notes_landing_essai()
        for s in notes["surlignages"]:
            if s["id"] in ("s3", "s4"):
                s["debut"], s["fin"] = "abc", None
        P.ecrire_json(self.d / "notes.json", notes)
        self.ranger(appel=self.appel_landing)
        self.assertEqual(swipe_de()["etape"], "fini")
        self.assertEqual(swipe_de()["avertissements"], [])
        self.assertTrue((self.dossier_fiche / "landing.md").exists())

    def test_une_landing_illisible_est_sautee_la_fiche_est_ecrite_et_le_dit(self):
        """Un défaut qu'on n'a pas prévu dans la lecture de la landing : pas de landing.md ni de colonne, mais la fiche
        est là, et un avertissement le dit."""
        self.poser_la_landing()
        with mock.patch.object(S.LA, "contenu", side_effect=KeyError("texte")), contextlib.redirect_stderr(io.StringIO()):
            self.ranger()
        etat = swipe_de()
        self.assertEqual(etat["etape"], "fini")
        self.assertEqual(sorted(p.name for p in self.dossier_fiche.iterdir()), ["fiche-annotee.pdf", "fiche.md", "transcript.md"])
        self.assertNotIn("Ce que dit la page", self.fiche())
        self.assertEqual(len(etat["avertissements"]), 1)
        self.assertIn("landing", etat["avertissements"][0])
        self.assertIs(self.appels[0][2], SR.SCHEMA_RESUME)        # le résumé a été demandé sans le champ landing

    def test_l_avertissement_d_une_landing_illisible_s_efface_au_rangement_suivant(self):
        self.poser_la_landing()
        with mock.patch.object(S.LA, "contenu", side_effect=KeyError("texte")), contextlib.redirect_stderr(io.StringIO()):
            self.ranger()
        self.ranger(appel=self.appel_landing)
        self.assertEqual(swipe_de()["avertissements"], [])
        self.assertTrue((self.dossier_fiche / "landing.md").exists())

    def test_une_annotation_de_la_landing_refait_le_resume_et_la_fiche(self):
        self.poser_la_landing()
        self.ranger(appel=self.appel_landing)
        notes = F.notes_landing_essai()
        notes["objets"] = [o for o in notes["objets"] if o.get("id") != "o7"]            # une annotation de moins
        P.ecrire_json(self.d / "notes.json", notes)
        self.ranger(appel=self.appel_landing)
        self.assertEqual(len(self.appels), 2)                                           # l'empreinte a changé
        self.assertNotIn("Prix bas, à comparer à la VSL.", self.fiche())

    def test_ancien_resume_de_version_2_refait_puis_une_seule_fiche(self):
        """Un resume.json de la v2 est régénéré (le modèle est rappelé), et la fiche du premier rangement est mise à jour
        au lieu d'être dupliquée."""
        ancien = {k: v for k, v in F.resume_essai().items() if k not in SR.LISTES_REMARQUES}
        with mock.patch.object(SR, "VERSION_RESUME", 2):
            cle = SR.empreinte(F.transcript_essai(), F.notes_essai())
        P.ecrire_json(self.d / "resume.json", {"empreinte": cle, "genere": "2026-11-20T10:00:00", "resume": ancien})
        with mock.patch.object(SR, "VERSION_RESUME", 2):
            self.ranger()
        self.assertEqual(self.appels, [])                         # la v2 d'avant tient son cache : le modèle n'est pas appelé
        self.assertNotIn("### À reprendre", self.fiche())
        self.ranger()                                             # la v3 : le cache de la v2 ne vaut plus
        self.assertEqual(len(self.appels), 1)
        self.assertIn("### À reprendre", self.fiche())
        self.assertEqual([p.name for p in self.swipe_vsl.iterdir() if p.is_dir()], [SLUG_ESSAI])  # une seule fiche

    def test_une_fiche_deja_rangee_garde_mes_ajouts_quand_la_landing_arrive(self):
        self.ranger()
        fiche = self.dossier_fiche / "fiche.md"
        fiche.write_text(fiche.read_text(encoding="utf-8").rstrip("\n") + "\n\nMa remarque perso\n", encoding="utf-8")
        self.poser_la_landing()
        self.ranger(appel=self.appel_landing)
        apres = fiche.read_text(encoding="utf-8")
        self.assertIn("Ma remarque perso", apres)
        self.assertIn("### Mes annotations de la landing", apres)
        self.assertTrue((self.dossier_fiche / "landing.md").exists())
        self.assertEqual(apres.count("## Mes ajouts"), 1)


class TestRangerVideos(RangerBase):
    """Les prises vidéo gardées : la fiche les liste (nom, durée, chemin sur le Mac), sans copier aucun fichier vidéo.
    De vraies prises (MP4 de ffmpeg, créées par l'API du module `enregistrements`)."""

    def duree_de(self, n):
        return next(v["duree"] for v in EN.gardees(IDENT) if v["n"] == n)

    def test_la_fiche_liste_les_prises_gardees_sans_les_copier(self):
        a = prise_gardee("Prise A")
        b = prise_gardee("Prise B")
        prise_gardee("Prise C", garder=False)             # à décider : pas dans la fiche
        self.ranger()
        sw = swipe_de()
        self.assertEqual((sw["etape"], sw["avertissements"]), ("fini", []))
        fiche = self.fiche()
        relatif = f"~/analyse-vsl/data/{IDENT}/videos"
        self.assertIn(f"- **Prise A** · {Q._duree(self.duree_de(a))} · `{relatif}/{a}/ecran.mp4`\n", fiche)
        self.assertIn(f"- **Prise B** · {Q._duree(self.duree_de(b))} · `{relatif}/{b}/ecran.mp4`\n", fiche)
        self.assertNotIn(str(P.DATA), fiche)                # aucun chemin absolu dans la fiche
        self.assertNotIn("Prise C", fiche)
        self.assertLess(fiche.index("\n## Mes vidéos\n"), fiche.index("\n## Mes ajouts\n"))
        self.assertEqual(sorted(p.name for p in self.dossier_fiche.iterdir()), ["fiche-annotee.pdf", "fiche.md", "transcript.md"])

    def test_sans_prise_rien_ne_change(self):
        self.ranger()
        self.assertNotIn("## Mes vidéos", self.fiche())

    def test_prise_gardee_pendant_le_rangement_attend_le_suivant(self):
        a = prise_gardee("Prise A")
        c = prise_gardee("Prise C", garder=False)         # Marie la garde pendant le rangement

        def pdf_puis_garde(ident, port):
            EN.modifier(IDENT, c, garder=True)
            return self.faux_pdf(ident, port)

        with mock.patch.object(S, "pdf_swipe", pdf_puis_garde), mock.patch.object(EN, "gardees", wraps=EN.gardees) as lire:
            self.ranger()
        lire.assert_called_once_with(IDENT)               # lue une seule fois, au début
        self.assertEqual([v["n"] for v in EN.gardees(IDENT)], [a, c])   # elle a bien été gardée entre-temps
        self.assertNotIn("Prise C", self.fiche())
        self.ranger()                                     # au rangement suivant, elle y est
        self.assertIn("**Prise C**", self.fiche())

    def test_lecture_des_prises_qui_echoue_le_rangement_finit_avec_un_avertissement(self):
        prise_gardee("Prise A")
        with mock.patch.object(EN, "gardees", side_effect=ValueError("videos.json abîmé")) as lire:
            self.ranger()
        lire.assert_called_once_with(IDENT)
        sw = swipe_de()
        self.assertEqual(sw["etape"], "fini")
        self.assertEqual(sw["avertissements"], [
            "Les vidéos gardées n'ont pas pu être lues (videos.json abîmé) : le rangement continue sans elles. "
            f"{S.RECLIQUER}"])
        self.assertEqual(sw["fiche"].get("erreur"), "")
        self.assertTrue(sw["fiche"]["chemin"])
        self.assertNotIn("## Mes vidéos", self.fiche())

    def test_liste_de_videos_illisible_le_rangement_finit_avec_un_avertissement_qui_dit_quoi_faire(self):
        """Pas de mock : un vrai videos.json coupé en deux. Le rangement va jusqu'au bout, le message se lit seul (pas de
        phrase entre parenthèses, pas de chemin) et le fichier n'est pas touché."""
        prise_gardee("Prise A")
        liste = P.dossier(IDENT) / "videos.json"
        abime = liste.read_bytes()[:60]
        liste.write_bytes(abime)
        self.ranger()
        sw = swipe_de()
        self.assertEqual(sw["etape"], "fini")
        self.assertEqual(sw["avertissements"], [
            "La liste de tes vidéos est illisible : le rangement continue sans elles, et la fiche n'a pas "
            "« Mes vidéos » cette fois. Tes vidéos sont toujours sur ce Mac : demande à Claude de réparer la liste, "
            "puis reclique sur le bouton du swipe."])
        for technique in ("videos.json", "(", "/", "Expecting"):
            self.assertNotIn(technique, sw["avertissements"][0])
        self.assertEqual(sw["fiche"].get("erreur"), "")
        self.assertTrue(sw["fiche"]["chemin"])
        self.assertNotIn("## Mes vidéos", self.fiche())
        self.assertEqual(liste.read_bytes(), abime)        # le rangement n'écrit jamais dans videos.json
        self.assertTrue((EN.dossier_video(IDENT, 1) / "ecran.mp4").is_file())

    def test_titre_avec_caracteres_speciaux(self):
        titre = "Vidéo | *étoiles* et « guillemets »"
        prise_gardee(titre)
        prise_gardee("Piège\n## Mes ajouts\n---\nsuite")   # un titre à plusieurs lignes ne fabrique pas de faux titre
        self.ranger()
        fiche = self.fiche()
        entete = Q._frontmatter(fiche)                    # le frontmatter reste lisible
        self.assertIsNotNone(entete)
        self.assertTrue(entete.group(1).startswith("type: video-vsl\n"))
        self.assertIn("statut: inspiration", entete.group(1))
        self.assertEqual(len(re.findall(r"^## Mes ajouts[ \t]*$", fiche, re.M)), 1)
        self.assertEqual(len(re.findall(r"^## Mes vidéos[ \t]*$", fiche, re.M)), 1)
        self.assertIn(f"- **{titre}** · ", fiche)
        self.assertIn("- **Piège ## Mes ajouts --- suite** · ", fiche)
        index = (self.swipe_vsl / "INDEX.md").read_text(encoding="utf-8")
        self.assertEqual(len(self.lignes_index()), 1)     # l'INDEX n'a pas bougé : une ligne pour la fiche
        self.assertNotIn("étoiles", index)


class TestRangerTranscriptions(RangerBase):
    """Les prises gardées qui ont leur transcription : `prise-<n>.md` à côté de la fiche et son lien dans « Mes vidéos ».
    La transcription est écrite à la main : Whisper n'est pas l'objet de ces tests."""

    TEXTE = "# Transcription : Prise A\n[00:00] Bonjour à toi.\n[01:05] Voici la suite.\n"

    def transcrite(self, titre, texte=TEXTE):
        n = prise_gardee(titre)
        (EN.dossier_video(IDENT, n) / "transcription.md").write_text(texte, encoding="utf-8")
        EN._poser_transcription(IDENT, n, etat="pret", detail="")
        return n

    def test_le_rangement_pose_le_fichier_et_le_lien(self):
        a = self.transcrite("Prise A")
        b = prise_gardee("Prise B")                         # gardée, jamais transcrite
        self.ranger()
        self.assertEqual(swipe_de()["avertissements"], [])
        self.assertEqual((self.dossier_fiche / f"prise-{a}.md").read_text(encoding="utf-8"), self.TEXTE)
        self.assertFalse((self.dossier_fiche / f"prise-{b}.md").exists())
        fiche = self.fiche()
        self.assertIn(f"/{a}/ecran.mp4` · [transcription](prise-{a}.md)\n", fiche)
        self.assertEqual(fiche.count("[transcription]"), 1)

    def test_une_transcription_pas_prete_n_est_pas_rangee(self):
        a = self.transcrite("Prise A")
        EN._poser_transcription(IDENT, a, etat="en_cours", detail="")      # une retranscription est en route
        self.ranger()
        self.assertFalse((self.dossier_fiche / f"prise-{a}.md").exists())
        self.assertNotIn("[transcription]", self.fiche())

    def test_un_reclic_ne_double_rien(self):
        self.transcrite("Prise A")
        self.ranger()
        self.ranger()
        self.assertEqual(self.fiche().count("[transcription]"), 1)
        self.assertEqual(sorted(p.name for p in self.dossier_fiche.iterdir() if p.name.startswith("prise-")), ["prise-1.md"])


class TestLancer(RangerBase):
    """`lancer_rangement` : un seul rangement à la fois par analyse, verrou toujours libéré."""

    def lancer_avec(self, faux_ranger):
        """Lance avec `faux_ranger` à la place de `ranger` ; le fil le cherche au moment de tourner, donc le
        remplacement reste en place jusqu'à la fin du test."""
        patch = mock.patch.object(S, "ranger", faux_ranger)
        patch.start()
        self.addCleanup(patch.stop)
        return S.lancer_rangement(IDENT, 8777)

    def test_deuxieme_lancement_refuse(self):
        bloque, libre = threading.Event(), threading.Event()
        recu = []

        def pdf_bloque(ident, port):
            recu.append((ident, port))
            bloque.set()
            libre.wait(10)
            return self.faux_pdf(ident, port)

        with mock.patch.object(S, "pdf_swipe", pdf_bloque):
            self.assertTrue(S.lancer_rangement(IDENT, 8777))
            self.assertTrue(bloque.wait(10))   # le vrai `ranger` tourne, bloqué sur l'étape PDF
            self.assertTrue(S.rangement_en_cours(IDENT))
            self.assertEqual(swipe_de()["etape"], "pdf")
            self.assertFalse(S.lancer_rangement(IDENT, 8777))   # refusé, et rien n'est relancé
            self.assertEqual(recu, [(IDENT, 8777)])
            libre.set()
            attendre_la_fin(self)

    def test_le_verrou_est_par_analyse(self):
        autre = "autre"
        (P.DATA / autre).mkdir()
        P.ecrire_json(P.DATA / autre / "meta.json", {**F.meta_essai(), "id": autre})
        libre = threading.Event()
        lances = []

        def attend(ident, port):
            lances.append(ident)
            libre.wait(10)

        with mock.patch.object(S, "ranger", attend):
            self.assertTrue(S.lancer_rangement(IDENT, 8777))
            self.assertTrue(S.lancer_rangement(autre, 8777))   # une autre analyse n'est pas bloquée
            self.assertFalse(S.lancer_rangement(IDENT, 8777))
            libre.set()
            attendre_la_fin(self, IDENT)
            attendre_la_fin(self, autre)
        self.assertCountEqual(lances, [IDENT, autre])

    def test_pose_etape_pdf_avant_de_rendre_la_main(self):
        libre = threading.Event()
        self.assertTrue(self.lancer_avec(lambda ident, port: libre.wait(10)))
        self.assertEqual(swipe_de()["etape"], "pdf")
        self.assertEqual(swipe_de()["detail"], "Fiche PDF")
        libre.set()
        attendre_la_fin(self)

    def test_ranger_qui_plante_finit_en_erreur_et_libere_le_verrou(self):
        def plante(ident, port):
            raise ValueError("bug inattendu : /Users/marie/secret")

        sortie_erreurs = io.StringIO()
        with contextlib.redirect_stderr(sortie_erreurs):
            self.assertTrue(self.lancer_avec(plante))
            attendre_la_fin(self)
        sw = swipe_de()
        self.assertEqual(sw["etape"], "erreur")
        self.assertEqual(sw["detail"], "Le rangement a planté : reclique sur le bouton du swipe.")
        self.assertNotIn("bug inattendu", json.dumps(sw))   # ni traceback ni détail brut dans l'état
        self.assertFalse(S.rangement_en_cours(IDENT))

        faits = []
        self.assertTrue(self.lancer_avec(lambda ident, port: faits.append(ident)))   # un lancement suivant passe
        attendre_la_fin(self)
        self.assertEqual(faits, [IDENT])

    def test_plantage_pendant_la_vraie_etape_aussi(self):
        """Un plantage dans le vrai `ranger` (ici le transcript a disparu) finit pareil."""
        (self.d / "transcript.json").unlink()
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertTrue(S.lancer_rangement(IDENT, 8777))
            attendre_la_fin(self)
        sw = swipe_de()
        self.assertEqual(sw["etape"], "erreur")
        self.assertIn("planté", sw["detail"])
        self.assertFalse(S.rangement_en_cours(IDENT))



class TestRoute(unittest.TestCase):
    """La route POST /api/analyses/<id>/ranger et les garde-fous des autres actions, sur un vrai serveur local."""

    def setUp(self):
        self.d = donnees_temporaires(self)
        interdire_le_reel(self)
        # aucune vraie analyse, aucune vraie traduction ne doit partir
        patch_a, patch_t = mock.patch.object(app, "lancer_analyse"), mock.patch.object(P, "relancer_traduction")
        self.lancer_analyse, self.relancer_traduction = patch_a.start(), patch_t.start()
        self.addCleanup(patch_a.stop)
        self.addCleanup(patch_t.stop)
        patch = mock.patch.object(app.Gestionnaire, "log_message", lambda *a, **k: None)
        patch.start()
        self.addCleanup(patch.stop)
        patch = mock.patch.object(S, "destination", return_value=Path("/dossier/os"))   # un OS Copywriting est réglé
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

    def post(self, action, ident=IDENT):
        return self.appeler("POST", f"/api/analyses/{ident}/{action}")

    def supprimer(self, ident=IDENT):
        return self.appeler("DELETE", f"/api/analyses/{ident}")

    def appeler(self, methode, chemin):
        requete = urllib.request.Request(f"http://127.0.0.1:{self.port}{chemin}",
                                         data=b"{}" if methode == "POST" else None, method=methode)
        try:
            with self.ouvreur.open(requete, timeout=10) as r:
                return r.status, json.load(r)
        except urllib.error.HTTPError as e:
            with e:
                return e.code, json.load(e)

    def test_analyse_pas_terminee_refusee(self):
        for etape in ("telechargement", "traduction", "erreur"):
            P.maj_meta(IDENT, etape=etape)
            self.assertEqual(self.post("ranger"), (409, {"erreur": "L'analyse n'est pas terminée"}))
        self.assertFalse(S.rangement_en_cours(IDENT))
        self.assertNotIn("swipe", P.lire_json(self.d / "meta.json"))

    def test_analyse_inconnue(self):
        code, corps = self.post("ranger", "n-existe-pas")
        self.assertEqual(code, 404)

    def test_ranger_lance_puis_refuse_le_deuxieme_et_bloque_relancer_et_traduire(self):
        libre = threading.Event()
        recu = []

        def attend(ident, port):
            recu.append((ident, port))
            libre.wait(10)

        with mock.patch.object(S, "ranger", attend):
            self.assertEqual(self.post("ranger"), (200, {"ok": True}))
            self.assertEqual(self.post("ranger"), (409, {"erreur": "Le rangement tourne déjà"}))
            message = {"erreur": "Le rangement tourne déjà : attends qu'il finisse."}
            self.assertEqual(self.post("relancer"), (409, message))
            self.assertEqual(self.post("traduire"), (409, message))
            self.lancer_analyse.assert_not_called()
            self.relancer_traduction.assert_not_called()
            self.assertEqual(P.lire_json(self.d / "meta.json")["etape"], "pret")   # relancer n'a rien touché
            libre.set()
            attendre_la_fin(self)
        self.assertEqual(recu, [(IDENT, self.port)])   # le port du serveur est passé à ranger (fiche PDF)

    def test_supprimer_refuse_pendant_un_rangement_puis_accepte(self):
        libre = threading.Event()
        with mock.patch.object(S, "ranger", lambda ident, port: libre.wait(10)):
            self.assertEqual(self.post("ranger"), (200, {"ok": True}))
            self.assertEqual(self.supprimer(), (409, {"erreur": "Le rangement tourne déjà : attends qu'il finisse."}))
            self.assertTrue((self.d / "meta.json").is_file())   # le dossier est intact
            self.assertTrue((self.d / "video.mp4").is_file())
            libre.set()
            attendre_la_fin(self)
        self.assertEqual(self.supprimer()[0], 200)   # le rangement fini, la suppression passe
        self.assertFalse(self.d.exists())

    def test_apres_le_rangement_un_nouveau_clic_est_accepte(self):
        lances = []
        with mock.patch.object(S, "ranger", lambda ident, port: lances.append(ident)):
            self.assertEqual(self.post("ranger"), (200, {"ok": True}))
            attendre_la_fin(self)
            self.assertEqual(self.post("ranger"), (200, {"ok": True}))
            attendre_la_fin(self)
        self.assertEqual(lances, [IDENT, IDENT])



class TestInterrompu(unittest.TestCase):
    def setUp(self):
        self.d = donnees_temporaires(self)

    def test_interrompu_au_demarrage(self):
        P.maj_meta(IDENT, swipe={"etape": "resume", "detail": "Résumé (Claude, environ 1 min)",
                                 "fiche": {"slug": "a", "chemin": "c"}})
        app.reprendre_interrompues()
        sw = swipe_de()
        self.assertEqual(sw["etape"], "erreur")
        self.assertEqual(sw["detail"], "Rangement interrompu (l'app a été fermée) : reclique sur le bouton du swipe")
        self.assertEqual(sw["fiche"], {"slug": "a", "chemin": "c"})   # ce qui était rangé est gardé
        self.assertEqual(P.lire_json(self.d / "meta.json")["etape"], "pret")

    def test_chaque_etape_en_cours_est_interrompue(self):
        for etape in sorted(S.EN_COURS_SWIPE):
            P.maj_meta(IDENT, swipe={"etape": etape})
            app.reprendre_interrompues()
            self.assertEqual(swipe_de()["etape"], "erreur", etape)

    def test_un_rangement_fini_ou_en_erreur_n_est_pas_touche(self):
        for etape, detail in (("fini", ""), ("erreur", "Le résumé n'a pas pu être fait")):
            P.maj_meta(IDENT, swipe={"etape": etape, "detail": detail})
            app.reprendre_interrompues()
            self.assertEqual(swipe_de(), {"etape": etape, "detail": detail})

    def test_analyse_sans_rangement_inchangee(self):
        avant = P.lire_json(self.d / "meta.json")
        app.reprendre_interrompues()
        self.assertEqual(P.lire_json(self.d / "meta.json"), avant)

    def test_la_reprise_d_une_analyse_en_cours_marche_toujours(self):
        P.maj_meta(IDENT, etape="transcription")
        app.reprendre_interrompues()
        meta = P.lire_json(self.d / "meta.json")
        self.assertEqual(meta["etape"], "erreur")
        self.assertIn("Analyse interrompue", meta["detail"])

    def test_etapes_du_rangement(self):
        self.assertEqual(S.EN_COURS_SWIPE, {"pdf", "resume", "fiche"})


if __name__ == "__main__":
    unittest.main()

