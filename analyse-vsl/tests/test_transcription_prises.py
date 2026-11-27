"""Tests de la transcription d'une prise vidéo (enregistrements.py) : Whisper local, un processus à part, une seule
transcription à la fois, l'état dans videos.json.

Whisper n'est JAMAIS lancé pour de vrai : `EN.TRANSCRIRE` pointe vers un faux script qui écrit le même JSON que
`transcrire.py` (il ne télécharge aucun modèle, il n'importe pas mlx_whisper). ffmpeg et ffprobe sont les vrais, sur des
prises de 2 secondes.
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import enregistrements as EN
import pipeline as P
from tests.test_enregistrements import IDENT, donnees_temporaires, pistes_de, prise_finie

SEGMENTS = [{"debut": 0.0, "fin": 2.1, "texte": "Bonjour à toi.", "mots": []},
            {"debut": 65.4, "fin": 70.0, "texte": "Voici la suite.", "mots": []}]

# Même sortie que transcrire.py : {"langue", "segments": [{"debut", "fin", "texte", "mots"}]}. Les variables d'environnement
# règlent le comportement : FAUX_JOURNAL (note ce que l'audio reçu a comme flux), FAUX_ATTENTE (attend que ce fichier
# existe : la transcription reste « en cours » le temps qu'on veut), FAUX_ECHEC (échoue), FAUX_SEGMENTS (le JSON rendu).
FAUX_WHISPER = r'''
import json, os, subprocess, sys, time
audio, sortie = sys.argv[1], sys.argv[2]
journal = os.environ.get("FAUX_JOURNAL")
if journal:
    sonde = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=channels,sample_rate", "-of", "json", audio],
                           capture_output=True, text=True).stdout
    with open(journal, "a", encoding="utf-8") as f:
        f.write(json.dumps({"audio": audio, "flux": json.loads(sonde)["streams"]}) + "\n")
attente = os.environ.get("FAUX_ATTENTE")
if attente:
    fin = time.time() + 30
    while not os.path.exists(attente) and time.time() < fin:
        time.sleep(0.05)
if os.environ.get("FAUX_ECHEC"):
    sys.stderr.write("mlx_whisper : panne simulée\n")
    sys.exit(1)
brut = os.environ.get("FAUX_SEGMENTS")
segments = json.loads(brut) if brut is not None else %s
with open(sortie, "w", encoding="utf-8") as f:
    json.dump({"langue": "fr", "segments": segments}, f, ensure_ascii=False)
''' % json.dumps(SEGMENTS)


def rendre_muet(chemin):
    """Retire le son d'un MP4 (la vidéo est recopiée telle quelle)."""
    tmp = chemin.with_name("muet-" + chemin.name)
    P.executer(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-i", str(chemin), "-an", "-c", "copy", str(tmp)], 60)
    tmp.replace(chemin)


def attendre_la_fin():
    """Le fil de transcription a fini (rien ne tourne plus)."""
    fil = EN._fil
    if fil is not None:
        fil.join(60)
        assert not fil.is_alive(), "la transcription ne finit pas"


class Base(unittest.TestCase):
    def setUp(self):
        self.d = donnees_temporaires(self)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.outils = Path(tmp.name)
        faux = self.outils / "faux_transcrire.py"
        faux.write_text(FAUX_WHISPER, encoding="utf-8")
        for patch in (mock.patch.object(EN, "TRANSCRIRE", faux),
                      mock.patch.dict(os.environ, {"FAUX_JOURNAL": str(self.outils / "journal.jsonl")})):
            patch.start()
            self.addCleanup(patch.stop)
        self.go = self.outils / "go"
        self.addCleanup(self.fin_de_l_essai)

    def fin_de_l_essai(self):
        """Rien ne reste en route : le fil est fini, les verrous sont rendus."""
        self.go.touch()
        attendre_la_fin()
        self.assertEqual(EN._EN_COURS, set())
        self.assertTrue(P.VERROU_LOURD.acquire(blocking=False), "le verrou lourd est resté pris")
        P.VERROU_LOURD.release()

    def retenir(self):
        """Les prochaines transcriptions restent « en cours » jusqu'à `liberer`."""
        patch = mock.patch.dict(os.environ, {"FAUX_ATTENTE": str(self.go)})
        patch.start()
        self.addCleanup(patch.stop)

    def liberer(self):
        self.go.touch()
        attendre_la_fin()

    def prise(self, **kw):
        return prise_finie(**kw)

    def lancer(self, n=1):
        v = EN.lancer_transcription(IDENT, n)
        attendre_la_fin()
        return v

    def etat(self, n=1):
        return next(v for v in EN.lister(IDENT) if v["n"] == n)

    def ecrit(self, n=1):
        return (EN.dossier_video(IDENT, n) / "transcription.md").read_text(encoding="utf-8")

    def appels_ffmpeg(self, executer):
        return [c.args[0] for c in executer.call_args_list if c.args[0][0] == "ffmpeg"]


class TestTranscrire(Base):
    def test_ecrit_transcription_md_avec_un_titre_puis_une_ligne_par_segment(self):
        v = self.prise()
        v = EN.modifier(IDENT, v["n"], titre="Ma voix")
        EN.lancer_transcription(IDENT, 1)
        attendre_la_fin()
        self.assertEqual(self.ecrit().splitlines(),
                         ["# Transcription : Ma voix", "[00:00] Bonjour à toi.", "[01:05] Voici la suite."])
        t = self.etat()["transcription"]
        self.assertEqual((t["etat"], t["detail"]), ("pret", ""))

    def test_le_retour_dit_en_cours_avec_le_debut_et_l_estimation(self):
        self.prise()
        self.retenir()
        v = EN.lancer_transcription(IDENT, 1)
        t = v["transcription"]
        self.assertEqual(t["etat"], "en_cours")
        self.assertRegex(t["debut"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d$")
        self.assertEqual(t["duree_estimee"], EN.estimation(v["duree"]))
        self.assertEqual(self.etat()["transcription"]["etat"], "en_cours")    # et le fichier le garde
        self.liberer()
        self.assertEqual(self.etat()["transcription"]["etat"], "pret")

    def test_l_estimation_est_un_ordre_de_grandeur_qui_grandit_avec_la_duree(self):
        self.assertEqual(EN.estimation(0), 30)
        self.assertLess(EN.estimation(60), EN.estimation(600))
        self.assertLess(EN.estimation(600), 600)      # Whisper lit plus vite que la parole

    def test_l_audio_est_un_wav_mono_16k_et_il_est_retire_apres(self):
        self.prise()
        self.lancer()
        appel = json.loads((self.outils / "journal.jsonl").read_text(encoding="utf-8").splitlines()[0])
        self.assertEqual((appel["flux"][0]["sample_rate"], appel["flux"][0]["channels"]), ("16000", 1))
        self.assertEqual(sorted(p.name for p in EN.dossier_video(IDENT, 1).iterdir() if p.suffix in (".wav", ".json")), [])

    def test_whisper_tourne_dans_un_processus_a_part(self):
        self.prise()
        with mock.patch.object(P, "executer", wraps=P.executer) as executer:
            self.lancer()
        commandes = [c.args[0] for c in executer.call_args_list]
        whisper = [c for c in commandes if str(EN.TRANSCRIRE) in c]
        self.assertEqual(len(whisper), 1)
        self.assertEqual(whisper[0][0], sys.executable)

    def test_la_camera_porte_le_micro_elle_passe_avant_la_piste_principale(self):
        """`ecran.mp4` mêle la voix et le son de la VSL ; `camera.mp4` n'a que le micro : c'est elle qu'on transcrit."""
        self.prise(mode="onglet", pistes=["ecran", "camera"])
        with mock.patch.object(P, "executer", wraps=P.executer) as executer:
            self.lancer()
        entrees = [c[c.index("-i") + 1] for c in self.appels_ffmpeg(executer) if "-ar" in c]
        self.assertEqual(entrees, [str(EN.dossier_video(IDENT, 1) / "camera.mp4")])

    def test_sans_camera_a_part_la_piste_principale_sert(self):
        for mode, pistes in (("onglet", ["ecran"]), ("camera", ["camera-seule"])):
            with self.subTest(mode=mode):
                v = self.prise(mode=mode, pistes=pistes)
                with mock.patch.object(P, "executer", wraps=P.executer) as executer:
                    self.lancer(v["n"])
                entrees = [c[c.index("-i") + 1] for c in self.appels_ffmpeg(executer) if "-ar" in c]
                self.assertEqual(entrees, [str(EN.dossier_video(IDENT, v["n"]) / f"{pistes[0]}.mp4")])

    def test_une_camera_sans_son_laisse_la_piste_principale(self):
        self.prise(mode="onglet", pistes=["ecran", "camera"])
        rendre_muet(EN.dossier_video(IDENT, 1) / "camera.mp4")
        self.assertEqual(pistes_de(EN.dossier_video(IDENT, 1) / "camera.mp4"), ["video"])
        with mock.patch.object(P, "executer", wraps=P.executer) as executer:
            self.lancer()
        entrees = [c[c.index("-i") + 1] for c in self.appels_ffmpeg(executer) if "-ar" in c]
        self.assertEqual(entrees, [str(EN.dossier_video(IDENT, 1) / "ecran.mp4")])
        self.assertEqual(self.etat()["transcription"]["etat"], "pret")

    def test_aucun_fichier_avec_du_son_dit_pas_de_son(self):
        self.prise(mode="onglet", pistes=["ecran", "camera"])
        for piste in ("ecran", "camera"):
            rendre_muet(EN.dossier_video(IDENT, 1) / f"{piste}.mp4")
        self.lancer()
        t = self.etat()["transcription"]
        self.assertEqual((t["etat"], t["detail"]), ("erreur", "Cette prise n'a pas de son : rien à transcrire."))
        self.assertFalse((EN.dossier_video(IDENT, 1) / "transcription.md").exists())
        self.assertFalse((self.outils / "journal.jsonl").exists())       # Whisper n'a pas été lancé

    def test_un_fichier_video_disparu_est_dit(self):
        self.prise()
        (EN.dossier_video(IDENT, 1) / "ecran.mp4").unlink()
        self.lancer()
        t = self.etat()["transcription"]
        self.assertEqual(t["etat"], "erreur")
        self.assertIn("introuvable", t["detail"])

    def test_whisper_en_echec_donne_une_erreur_et_nettoie(self):
        self.prise()
        with mock.patch.dict(os.environ, {"FAUX_ECHEC": "1"}):
            self.lancer()
        t = self.etat()["transcription"]
        self.assertEqual(t["etat"], "erreur")
        self.assertTrue(t["detail"].startswith("La transcription n'a pas abouti"), t["detail"])
        self.assertTrue(t["detail"].endswith("relance-la."), t["detail"])
        self.assertFalse((EN.dossier_video(IDENT, 1) / "transcription.md").exists())
        self.assertEqual(sorted(p.name for p in EN.dossier_video(IDENT, 1).iterdir() if p.suffix in (".wav", ".json")), [])

    def test_aucune_parole_detectee(self):
        self.prise()
        with mock.patch.dict(os.environ, {"FAUX_SEGMENTS": "[]"}):
            self.lancer()
        t = self.etat()["transcription"]
        self.assertEqual((t["etat"], t["detail"]), ("erreur", "Aucune parole détectée dans cette prise."))
        self.assertFalse((EN.dossier_video(IDENT, 1) / "transcription.md").exists())

    def test_retranscrire_remplace_le_texte(self):
        self.prise()
        self.lancer()
        neuf = json.dumps([{"debut": 3.0, "fin": 4.0, "texte": "Autre texte.", "mots": []}])
        with mock.patch.dict(os.environ, {"FAUX_SEGMENTS": neuf}):
            self.lancer()
        self.assertEqual(self.ecrit().splitlines()[1:], ["[00:03] Autre texte."])
        self.assertEqual(self.etat()["transcription"]["etat"], "pret")

    def test_une_erreur_n_efface_pas_la_transcription_deja_la(self):
        self.prise()
        self.lancer()
        avant = self.ecrit()
        with mock.patch.dict(os.environ, {"FAUX_ECHEC": "1"}):
            self.lancer()
        self.assertEqual(self.ecrit(), avant)
        self.assertEqual(self.etat()["transcription"]["etat"], "erreur")

    def test_les_refus_de_la_prise(self):
        with self.assertRaises(FileNotFoundError):
            EN.lancer_transcription(IDENT, 1)
        EN.creer(IDENT, "onglet", ["ecran"])
        with self.assertRaises(ValueError) as e:
            EN.lancer_transcription(IDENT, 1)
        self.assertEqual(str(e.exception), "Cet enregistrement est en cours : arrête-le avant de le transcrire.")
        self.assertEqual(EN._EN_COURS, set())
        self.assertNotIn("transcription", self.etat())

    def test_une_prise_sans_image_se_refuse_avec_son_message(self):
        v = EN.creer(IDENT, "onglet", ["ecran"])
        EN.finir(IDENT, v["n"])
        with self.assertRaises(ValueError) as e:
            EN.lancer_transcription(IDENT, v["n"])
        self.assertEqual(str(e.exception), EN.AUCUNE_IMAGE)


class TestUneSeuleALaFois(Base):
    def test_une_deuxieme_transcription_est_refusee_pendant_la_premiere(self):
        self.prise()
        self.prise()
        self.retenir()
        EN.lancer_transcription(IDENT, 1)
        with self.assertRaises(EN.Occupe) as e:
            EN.lancer_transcription(IDENT, 2)
        self.assertEqual(str(e.exception), "Une transcription tourne déjà : attends qu'elle finisse.")
        self.assertNotIn("transcription", self.etat(2))          # la 2e n'a pas été touchée
        self.liberer()
        EN.lancer_transcription(IDENT, 2)                        # la place est rendue
        attendre_la_fin()
        self.assertEqual(self.etat(2)["transcription"]["etat"], "pret")

    def test_la_meme_prise_ne_se_relance_pas_pendant_qu_elle_tourne(self):
        self.prise()
        self.retenir()
        EN.lancer_transcription(IDENT, 1)
        with self.assertRaises(EN.Occupe):
            EN.lancer_transcription(IDENT, 1)

    def test_pendant_la_transcription_le_verrou_lourd_est_pris_et_rendu_ensuite(self):
        self.prise()
        self.retenir()
        EN.lancer_transcription(IDENT, 1)
        self.assertFalse(P.VERROU_LOURD.acquire(blocking=False))   # une analyse attendrait : jamais deux Whisper à la fois
        self.liberer()
        self.assertTrue(P.VERROU_LOURD.acquire(blocking=False))
        P.VERROU_LOURD.release()

    def test_une_analyse_qui_travaille_refuse_et_son_verrou_n_est_pas_rendu(self):
        self.prise()
        self.assertTrue(P.VERROU_LOURD.acquire(blocking=False))      # une analyse (téléchargement, Whisper) ou un rangement
        try:
            with self.assertRaises(EN.Occupe) as e:
                EN.lancer_transcription(IDENT, 1)
            self.assertEqual(str(e.exception), EN.APP_OCCUPEE)
            self.assertEqual(EN._EN_COURS, set())
            self.assertNotIn("transcription", self.etat())
            self.assertFalse(P.VERROU_LOURD.acquire(blocking=False))  # il est toujours à l'analyse
        finally:
            P.VERROU_LOURD.release()

    def test_pendant_la_transcription_supprimer_la_prise_est_refuse(self):
        self.prise()
        self.retenir()
        EN.lancer_transcription(IDENT, 1)
        with self.assertRaises(EN.Occupe) as e:
            EN.supprimer(IDENT, 1)
        self.assertEqual(str(e.exception), EN.PRISE_EN_TRANSCRIPTION)
        self.assertTrue((EN.dossier_video(IDENT, 1) / "ecran.mp4").exists())
        self.assertEqual([v["n"] for v in EN.lister(IDENT)], [1])
        self.liberer()
        self.assertIsNotNone(EN.supprimer(IDENT, 1))               # une fois finie, elle se supprime comme avant

    def test_transcription_en_cours_dit_laquelle(self):
        self.prise()
        self.assertFalse(EN.transcription_en_cours(IDENT))
        self.retenir()
        EN.lancer_transcription(IDENT, 1)
        self.assertTrue(EN.transcription_en_cours(IDENT))
        self.assertTrue(EN.transcription_en_cours(IDENT, 1))
        self.assertFalse(EN.transcription_en_cours(IDENT, 2))
        self.assertFalse(EN.transcription_en_cours("autre"))

    def test_lister_pendant_la_transcription_ne_la_croit_pas_morte(self):
        self.prise()
        self.retenir()
        EN.lancer_transcription(IDENT, 1)
        self.assertEqual(EN.lister(IDENT)[0]["transcription"]["etat"], "en_cours")
        self.assertEqual(EN.lister(IDENT)[0]["transcription"]["etat"], "en_cours")


class TestReprise(Base):
    def ecrire_etat(self, transcription):
        v = self.prise()
        donnees = P.lire_json(P.dossier(IDENT) / "videos.json")
        donnees["videos"][-1]["transcription"] = transcription
        P.ecrire_json(P.dossier(IDENT) / "videos.json", donnees)
        return v

    def test_une_transcription_restee_en_cours_devient_une_erreur_qui_dit_de_relancer(self):
        self.ecrire_etat({"etat": "en_cours", "detail": "", "debut": "2026-11-26T10:00:00", "duree_estimee": 60})
        t = EN.lister(IDENT)[-1]["transcription"]
        self.assertEqual((t["etat"], t["detail"]), ("erreur", "Transcription interrompue : relance-la."))
        self.assertEqual((t["debut"], t["duree_estimee"]), ("2026-11-26T10:00:00", 60))
        self.assertEqual(P.lire_json(P.dossier(IDENT) / "videos.json")["videos"][-1]["transcription"]["etat"], "erreur")

    def test_pret_et_erreur_ne_bougent_pas(self):
        for t in ({"etat": "pret", "detail": ""}, {"etat": "erreur", "detail": "autre chose"}):
            with self.subTest(t=t):
                self.ecrire_etat(t)
                self.assertEqual(EN.lister(IDENT)[-1]["transcription"], t)

    def test_une_prise_interrompue_peut_se_relancer(self):
        v = self.ecrire_etat({"etat": "en_cours", "detail": "", "debut": "2026-11-26T10:00:00", "duree_estimee": 60})
        EN.lister(IDENT)
        self.lancer(v["n"])
        self.assertEqual(self.etat(v["n"])["transcription"]["etat"], "pret")


class TestAnciensDonnees(Base):
    def test_un_videos_json_sans_transcription_marche_comme_avant(self):
        v = self.prise()
        self.assertNotIn("transcription", EN.lister(IDENT)[0])
        EN.modifier(IDENT, v["n"], titre="Neuf", garder=True)
        self.assertNotIn("transcription", EN.lister(IDENT)[0])
        self.assertEqual([(g["n"], g["transcription"]) for g in EN.gardees(IDENT)], [(1, None)])

    def test_modifier_garde_la_transcription(self):
        self.prise()
        self.lancer()
        EN.modifier(IDENT, 1, titre="Autre titre", dans_swipe=False)
        self.assertEqual(self.etat()["transcription"]["etat"], "pret")

    def test_gardees_porte_le_texte_d_une_transcription_prete(self):
        self.prise()
        self.lancer()
        EN.modifier(IDENT, 1, garder=True)
        (g,) = EN.gardees(IDENT)
        self.assertEqual(g["transcription"], self.ecrit())
        self.assertTrue(g["transcription"].startswith("# Transcription : "))

    def test_gardees_ignore_une_transcription_qui_n_est_pas_prete_ou_dont_le_fichier_manque(self):
        self.prise()
        self.lancer()
        EN.modifier(IDENT, 1, garder=True)
        donnees = P.lire_json(P.dossier(IDENT) / "videos.json")
        donnees["videos"][0]["transcription"]["etat"] = "erreur"
        P.ecrire_json(P.dossier(IDENT) / "videos.json", donnees)
        self.assertIsNone(EN.gardees(IDENT)[0]["transcription"])
        donnees["videos"][0]["transcription"]["etat"] = "pret"
        P.ecrire_json(P.dossier(IDENT) / "videos.json", donnees)
        (EN.dossier_video(IDENT, 1) / "transcription.md").unlink()
        self.assertIsNone(EN.gardees(IDENT)[0]["transcription"])

    def test_la_corbeille_garde_la_transcription_et_la_remet(self):
        self.prise()
        self.lancer()
        avant = self.ecrit()
        nom = EN.supprimer(IDENT, 1)
        EN.restaurer(nom)
        self.assertEqual(self.etat()["transcription"]["etat"], "pret")
        self.assertEqual(self.ecrit(), avant)


if __name__ == "__main__":
    unittest.main()
