"""Tests de la route « Transcrire » d'une prise (app.py) : le serveur local, la liste, le fichier servi, les refus.

Un vrai serveur local (port libre, jamais 8777) sur un P.DATA jetable. Whisper n'est JAMAIS lancé : `EN.TRANSCRIRE` est le
faux script de tests/test_transcription_prises.py (même JSON que transcrire.py, aucun modèle téléchargé).
"""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import app
import enregistrements as EN
import pipeline as P
from tests.test_app_enregistrements import ServeurEssai
from tests.test_enregistrements import prise_finie
from tests.test_swipe import IDENT
from tests.test_transcription_prises import FAUX_WHISPER, attendre_la_fin

DEJA = "Une transcription tourne déjà : attends qu'elle finisse."
ANALYSE_TRANSCRIT = "L'analyse transcrit déjà une vidéo : attends qu'elle finisse."
OCCUPEE = "L'app est occupée (une analyse ou un rangement tourne) : attends qu'elle ait fini."
PRISE_EN_COURS = "Cette vidéo est en cours de transcription : attends qu'elle finisse."
ANALYSE_EN_COURS = "Une prise de cette analyse est en cours de transcription : attends qu'elle finisse."
INTROUVABLE = "Cette vidéo n'existe plus : recharge la liste."


class Serveur(ServeurEssai):
    def setUp(self):
        super().setUp()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        faux = Path(tmp.name) / "faux_transcrire.py"
        faux.write_text(FAUX_WHISPER, encoding="utf-8")
        self.go = Path(tmp.name) / "go"
        for patch in (mock.patch.object(EN, "TRANSCRIRE", faux),
                      mock.patch.dict(os.environ, {"FAUX_JOURNAL": str(Path(tmp.name) / "journal.jsonl")})):
            patch.start()
            self.addCleanup(patch.stop)
        self.addCleanup(self.fin_de_l_essai)

    def fin_de_l_essai(self):
        self.go.touch()
        attendre_la_fin()
        self.assertEqual(EN._EN_COURS, set())
        self.assertTrue(P.VERROU_LOURD.acquire(blocking=False), "le verrou lourd est resté pris")
        P.VERROU_LOURD.release()

    def retenir(self):
        patch = mock.patch.dict(os.environ, {"FAUX_ATTENTE": str(self.go)})
        patch.start()
        self.addCleanup(patch.stop)

    def transcrire(self, n=1):
        return self.appeler("POST", f"/api/analyses/{IDENT}/videos/{n}/transcrire")

    def transcription(self, n=1):
        return next(v for v in self.videos() if v["n"] == n).get("transcription")


class TestRoute(Serveur):
    def test_transcrire_rend_la_prise_en_cours_puis_la_liste_dit_pret(self):
        prise_finie()
        self.retenir()
        code, corps = self.transcrire()
        self.assertEqual(code, 200)
        self.assertEqual(corps["video"]["n"], 1)
        self.assertEqual(corps["video"]["transcription"]["etat"], "en_cours")
        self.assertEqual(self.transcription()["etat"], "en_cours")
        self.go.touch()
        attendre_la_fin()
        self.assertEqual(self.transcription(), {"etat": "pret", "detail": "", "debut": self.transcription()["debut"],
                                                "duree_estimee": EN.estimation(corps["video"]["duree"])})

    def test_le_texte_se_lit_dans_le_navigateur(self):
        prise_finie()
        self.assertEqual(self.requete("GET", f"/media/{IDENT}/videos/1/transcription.md")[0], 404)   # pas encore
        self.transcrire()
        attendre_la_fin()
        code, octets, entetes = self.requete("GET", f"/media/{IDENT}/videos/1/transcription.md")
        self.assertEqual(code, 200)
        self.assertEqual(entetes["Content-Type"], "text/plain; charset=utf-8")
        lignes = octets.decode("utf-8").splitlines()
        self.assertEqual(lignes[1:], ["[00:00] Bonjour à toi.", "[01:05] Voici la suite."])

    def test_une_prise_inconnue_404_et_une_prise_en_enregistrement_400(self):
        self.assertEqual(self.transcrire(7), (404, {"erreur": INTROUVABLE}))
        self.creer()
        code, corps = self.transcrire(1)
        self.assertEqual(code, 400)
        self.assertEqual(corps, {"erreur": "Cet enregistrement est en cours : arrête-le avant de le transcrire."})
        self.assertEqual(self.requete("POST", f"/api/analyses/{IDENT}/videos/x/transcrire")[0], 404)

    def test_une_prise_sans_son_dit_son_erreur_dans_la_liste(self):
        from tests.test_transcription_prises import rendre_muet
        prise_finie()
        rendre_muet(EN.dossier_video(IDENT, 1) / "ecran.mp4")
        self.assertEqual(self.transcrire()[0], 200)
        attendre_la_fin()
        t = self.transcription()
        self.assertEqual((t["etat"], t["detail"]), ("erreur", "Cette prise n'a pas de son : rien à transcrire."))


class TestUneSeuleALaFois(Serveur):
    def test_une_deuxieme_demande_pendant_la_premiere_409(self):
        prise_finie()
        prise_finie()
        self.retenir()
        self.assertEqual(self.transcrire(1)[0], 200)
        self.assertEqual(self.transcrire(2), (409, {"erreur": DEJA}))
        self.assertEqual(self.transcrire(1), (409, {"erreur": DEJA}))
        self.assertIsNone(self.transcription(2))

    def test_une_analyse_qui_transcrit_409_et_rien_ne_part(self):
        prise_finie()
        P.maj_meta(IDENT, etape="transcription")
        self.assertEqual(self.transcrire(), (409, {"erreur": ANALYSE_TRANSCRIT}))
        self.assertEqual(EN._EN_COURS, set())
        self.assertIsNone(self.transcription())

    def test_une_analyse_autre_que_celle_de_la_prise_compte_aussi(self):
        prise_finie()
        (P.DATA / "autre").mkdir()
        P.maj_meta("autre", id="autre", etape="transcription")
        self.assertEqual(self.transcrire(), (409, {"erreur": ANALYSE_TRANSCRIT}))

    def test_une_analyse_qui_telecharge_ou_un_rangement_409(self):
        prise_finie()
        self.assertTrue(P.VERROU_LOURD.acquire(blocking=False))
        try:
            self.assertEqual(self.transcrire(), (409, {"erreur": OCCUPEE}))
        finally:
            P.VERROU_LOURD.release()
        self.assertEqual(self.transcrire()[0], 200)       # une fois libre, ça part

    def test_supprimer_ou_refaire_la_prise_pendant_la_transcription_409(self):
        prise_finie()
        self.retenir()
        self.transcrire()
        self.assertEqual(self.appeler("DELETE", f"/api/analyses/{IDENT}/videos/1"), (409, {"erreur": PRISE_EN_COURS}))
        self.assertEqual([v["n"] for v in self.videos()], [1])
        self.go.touch()
        attendre_la_fin()
        code, corps = self.appeler("DELETE", f"/api/analyses/{IDENT}/videos/1")
        self.assertEqual(code, 200)
        self.assertTrue(corps["corbeille"])

    def test_supprimer_l_analyse_pendant_la_transcription_d_une_prise_409(self):
        prise_finie()
        self.retenir()
        self.transcrire()
        self.assertEqual(self.appeler("DELETE", f"/api/analyses/{IDENT}"), (409, {"erreur": ANALYSE_EN_COURS}))
        self.assertTrue(P.dossier(IDENT).is_dir())

    def test_une_autre_prise_peut_se_supprimer_pendant_la_transcription(self):
        prise_finie()
        prise_finie()
        self.retenir()
        self.transcrire(1)
        code, _ = self.appeler("DELETE", f"/api/analyses/{IDENT}/videos/2")
        self.assertEqual(code, 200)


class TestOccupe(Serveur):
    def version(self):
        return self.appeler("GET", "/api/version")[1]

    def test_transcription_apparait_dans_ce_que_l_app_fait(self):
        prise_finie()
        self.assertEqual(self.version()["occupe"], [])
        self.retenir()
        self.transcrire()
        self.assertEqual(self.version()["occupe"], ["transcription"])
        self.go.touch()
        attendre_la_fin()
        self.assertEqual(self.version()["occupe"], [])

    def test_une_transcription_restee_en_cours_sur_le_disque_n_occupe_pas(self):
        prise_finie()
        donnees = P.lire_json(P.dossier(IDENT) / "videos.json")
        donnees["videos"][0]["transcription"] = {"etat": "en_cours", "detail": "", "debut": "x", "duree_estimee": 1}
        P.ecrire_json(P.dossier(IDENT) / "videos.json", donnees)
        self.assertEqual(self.version()["occupe"], [])

    def test_l_ordre_est_stable_avec_un_enregistrement_en_meme_temps(self):
        prise_finie()
        self.retenir()
        self.transcrire()
        self.creer()           # une 2e prise s'enregistre pendant que la 1re se transcrit
        self.assertEqual(self.version()["occupe"], ["enregistrement", "transcription"])


class TestDemarrage(Serveur):
    def test_une_transcription_en_cours_au_demarrage_devient_une_erreur(self):
        prise_finie()
        donnees = P.lire_json(P.dossier(IDENT) / "videos.json")
        donnees["videos"][0]["transcription"] = {"etat": "en_cours", "detail": "", "debut": "2026-11-26T10:00:00",
                                                 "duree_estimee": 60}
        P.ecrire_json(P.dossier(IDENT) / "videos.json", donnees)
        P.maj_meta(IDENT, id=IDENT, etape="pret")
        app.reprendre_interrompues()
        t = P.lire_json(P.dossier(IDENT) / "videos.json")["videos"][0]["transcription"]
        self.assertEqual((t["etat"], t["detail"]), ("erreur", "Transcription interrompue : relance-la."))
        self.assertEqual(self.transcrire()[0], 200)      # et on peut la relancer
        attendre_la_fin()
        self.assertEqual(self.transcription()["etat"], "pret")


if __name__ == "__main__":
    unittest.main()
