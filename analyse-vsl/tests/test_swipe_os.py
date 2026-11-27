"""Tests de swipe_os : la fiche, le transcript et la ligne d'INDEX d'une VSL rangée dans `a-moi/swipe-vsl/` de l'OS Copywriting.

Chaque test travaille dans un dossier OS temporaire : rien n'est écrit dans un vrai OS Copywriting.
"""
import re
import shutil
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import landing as LA
import pipeline as P
import swipe_os as Q
import swipe_resume as S
from tests import fixtures as F

LIGNE_TABLE = re.compile(r"^\| `([^`]+)` \| ([^|]*?) \|")
SLUG_ESSAI = "marque-essai-zone-of-genius"


def racine_temporaire(test):
    """Un dossier OS Copywriting jetable : son `swipe/`, et un INDEX de `a-moi/swipe-vsl/` qui a déjà trois lignes
    (deux avant le chemin des tests dans l'ordre de la table, une après), pour que l'insertion triée se vérifie."""
    tmp = tempfile.TemporaryDirectory()
    test.addCleanup(tmp.cleanup)
    racine = Path(tmp.name)
    (racine / "swipe").mkdir()
    base = racine / "a-moi" / "swipe-vsl"
    base.mkdir(parents=True)
    lignes = [Q.ENTETE_INDEX.rstrip("\n"),
              "| `aaa-premiere/fiche.md` | video-vsl | a | b | c |",
              "| `bbb-seconde/fiche.md` | video-vsl | a | b | c |",
              "| `zzz-derniere/fiche.md` | video-vsl | a | b | c |",
              ""]
    (base / "INDEX.md").write_text("\n".join(lignes), encoding="utf-8")
    return racine


def setUpModule():
    """Le chemin des données écrit dans la fiche ne dépend pas de l'endroit où ce dépôt est cloné."""
    global _patch_data
    _patch_data = mock.patch.object(Q, "_dossier_data", return_value="~/analyse-vsl/data")
    _patch_data.start()


def tearDownModule():
    _patch_data.stop()


def remarques_essai():
    return S.remarques(F.transcript_essai(), F.notes_essai())


def resume_v2():
    """Le résumé tel que le rendait la version 2 : sans les trois listes tirées des remarques."""
    return {k: v for k, v in F.resume_essai().items() if k not in S.LISTES_REMARQUES}


def landing_essai():
    """La landing d'essai avec ses annotations, comme `landing.contenu` la donne à la fiche."""
    return LA.contenu(F.landing_essai(), F.notes_landing_essai())


def prises_essai():
    """Deux prises gardées telles que `enregistrements.gardees` les rend : la 2e n'est pas encore transcrite."""
    return [{"n": 1, "titre": "Essai", "duree": 134.5, "dans_swipe": True,
             "chemin": Path("/Users/marie/analyse-vsl/data/essai/videos/1/ecran.mp4")},
            {"n": 3, "titre": "Plan B", "duree": 12.0, "dans_swipe": False,
             "chemin": Path("/Users/marie/analyse-vsl/data/essai/videos/3/camera-seule.mp4")}]


def voisine(lignes, place, pas):
    """La ligne de table (objet `re.Match`) la plus proche de `lignes[place]` dans le sens `pas` (-1 ou +1),
    en sautant les lignes de table d'une autre forme (en-tête, ligne en lien) ; None au bord de la table."""
    k = place + pas
    while 0 <= k < len(lignes) and lignes[k].startswith("|"):
        m = LIGNE_TABLE.match(lignes[k])
        if m:
            return m
        k += pas
    return None


def lignes_de_la_table(texte):
    """(numéro de ligne, (Type, Fiche)) de chaque ligne de la table, dans l'ordre du fichier."""
    sortie = []
    for i, ligne in enumerate(texte.split("\n")):
        m = LIGNE_TABLE.match(ligne)
        if m:
            sortie.append((i, (m.group(2), m.group(1))))
    return sortie


class TestTc(unittest.TestCase):
    def test_tc_est_celui_de_swipe_resume(self):
        self.assertIs(Q.tc, S.tc)
        self.assertEqual(Q.tc(65), "01:05")
        self.assertEqual(Q.tc(3725), "1:02:05")


class TestFiche(unittest.TestCase):
    def test_fiche_sections_et_frontmatter(self):
        fiche = Q.rendre_fiche(F.meta_essai(), F.resume_essai(), remarques_essai(), "essai", None)
        self.assertTrue(fiche.startswith("---\ntype: video-vsl\n"))
        entete = fiche.split("\n---\n")[0]
        for champ in ("thematique: >-\n  Unicité personnelle", "secteur: >-\n  Formation e-commerce",
                      "mecanisme: >-\n  Le talent invisible", "statut: inspiration",
                      "date: 26/10/2026"):
            self.assertIn(champ, entete)
        self.assertIn("source: >-\n  Marque Essai, https://x.com/marqueessai/status/2114764112895037679?s=20"
                      " · analysée dans l'app Analyse VSL le 19/11/2026", entete)
        self.assertIn("# Swipe : Marque Essai : zone of genius", fiche)
        for titre in ("## Pourquoi ça marche (2-3 lignes)", "## À imiter quand", "## Le contenu",
                      "### Fiche technique", "### Structure minutée", "### Formules à reprendre",
                      "### Remarques de Marie"):
            self.assertIn(f"\n{titre}\n", fiche)
        self.assertIn("non dit dans la VSL", fiche)
        titres = re.findall(r"^## .*$", fiche, re.M)
        self.assertEqual(titres[-1], "## Mes ajouts")
        fin = fiche.split("## Mes ajouts")[1].strip()
        self.assertEqual(fin, "<!-- Zone libre : l'app ne réécrit jamais cette section. -->")

    def test_fiche_pointe_vers_les_pieces_et_la_copie_locale(self):
        fiche = Q.rendre_fiche(F.meta_essai(), F.resume_essai(), [], "essai", None)
        encart = [l for l in fiche.split("\n") if l.startswith(">")]
        encart = "\n".join(encart)
        for piece in ("[transcript.md](transcript.md)", "[fiche-annotee.pdf](fiche-annotee.pdf)",
                      "https://x.com/marqueessai/status/2114764112895037679?s=20",
                      "~/analyse-vsl/data/essai/video.mp4"):
            self.assertIn(piece, encart)
        self.assertNotIn("Voir aussi", encart)
        self.assertTrue(fiche.split("\n---\n")[1].lstrip().startswith("<!-- analyse: essai -->"))

    def test_fiche_mes_videos_avant_mes_ajouts(self):
        fiche = Q.rendre_fiche(F.meta_essai(), F.resume_essai(), remarques_essai(), "essai", None, videos=prises_essai())
        self.assertIn("\n## Mes vidéos\n\n"
                      "- **Essai** · 2 min 14 · `~/analyse-vsl/data/essai/videos/1/ecran.mp4`\n"
                      "- **Plan B** · 0 min 12 · `~/analyse-vsl/data/essai/videos/3/camera-seule.mp4`\n"
                      "\n## Mes ajouts\n", fiche)
        self.assertNotIn("/Users", fiche)               # le chemin part de « ~ » : pas de nom d'utilisateur dans la fiche
        titres = re.findall(r"^## .*$", fiche, re.M)
        self.assertEqual(titres[-2:], ["## Mes vidéos", "## Mes ajouts"])
        self.assertLess(fiche.index("### Remarques de Marie"), fiche.index("## Mes vidéos"))

    def test_fiche_sans_prise_gardee_n_a_pas_de_partie_mes_videos(self):
        for videos in ((), [], None):
            with self.subTest(videos=videos):
                args = (F.meta_essai(), F.resume_essai(), remarques_essai(), "essai", None)
                fiche = Q.rendre_fiche(*args) if videos is None else Q.rendre_fiche(*args, videos=videos)
                self.assertNotIn("Mes vidéos", fiche)

    def test_prise_sans_duree_connue_n_affiche_que_son_titre_et_son_chemin(self):
        prise = {**prises_essai()[0], "duree": 0}
        fiche = Q.rendre_fiche(F.meta_essai(), F.resume_essai(), [], "essai", None, videos=[prise])
        self.assertIn("\n- **Essai** · `~/analyse-vsl/data/essai/videos/1/ecran.mp4`\n", fiche)

    def test_titre_de_prise_sur_une_seule_ligne_sans_faux_titre(self):
        prise = {**prises_essai()[0], "titre": "Piège\r\n## Mes ajouts\n| a | b |"}
        fiche = Q.rendre_fiche(F.meta_essai(), F.resume_essai(), [], "essai", None, videos=[prise])
        self.assertIn("\n- **Piège ## Mes ajouts | a | b |** · 2 min 14 · ", fiche)
        self.assertEqual(len(re.findall(r"^## Mes ajouts[ \t]*$", fiche, re.M)), 1)

    def test_fiche_sans_pdf_ne_le_promet_pas(self):
        fiche = Q.rendre_fiche(F.meta_essai(), F.resume_essai(), [], "essai", None, avec_pdf=False)
        self.assertNotIn("fiche-annotee.pdf", fiche)
        self.assertIn("[transcript.md](transcript.md)", fiche)

    def test_fiche_technique_moments_et_tirets(self):
        fiche = Q.rendre_fiche(F.meta_essai(), F.resume_essai(), [], "essai", None)
        self.assertIn("| Champ | Ce que dit la VSL | Moment |", fiche)
        self.assertIn("| Marque | Marque Essai | 00:35 |", fiche)
        self.assertIn("| Prix | non dit dans la VSL | - |", fiche)
        self.assertIn("| Appel à l'action | Rejoins le programme | 03:00 |", fiche)
        self.assertIn("| Champ | Analyse |", fiche)
        self.assertIn("| Cible | Débutants qui doutent de leur valeur. |", fiche)

    def test_fiche_montre_les_tags_secteur_en_plus_du_texte(self):
        fiche = Q.rendre_fiche(F.meta_essai(), F.resume_essai(), [], "essai", None)
        self.assertIn("| Secteur | Formation e-commerce |", fiche)
        self.assertIn("| Tags secteur | E-commerce, Formation |", fiche)
        sans = F.resume_essai()
        del sans["secteurs"]
        self.assertNotIn("Tags secteur", Q.rendre_fiche(F.meta_essai(), sans, [], "essai", None))

    def test_structure_et_formules(self):
        fiche = Q.rendre_fiche(F.meta_essai(), F.resume_essai(), [], "essai", None)
        self.assertIn("| Début | Fin | Étape | Ce qui s'y passe |", fiche)
        self.assertIn("| 00:00 | 00:11 | Accroche | Question sur la mort, puis l'unicité des empreintes. |", fiche)
        self.assertIn("- **[00:02]** « One in one. That's guaranteed. »", fiche)
        self.assertIn("  - Traduction : Une sur une. C'est garanti.", fiche)
        self.assertIn("  - Pourquoi : Une évidence énoncée avec calme, qui installe le ton.", fiche)

    def test_remarques_recopiees_avec_leur_timecode(self):
        rem = remarques_essai() + [
            {"t": 90.0, "genre": "texte", "texte": "Un texte\nsur deux lignes", "citation": ""},
            {"t": 95.0, "genre": "passage", "texte": "", "citation": "Une phrase surlignée"}]
        fiche = Q.rendre_fiche(F.meta_essai(), F.resume_essai(), rem, "essai", None)
        bloc = fiche.split("### Remarques de Marie\n")[1].split("\n## Mes ajouts")[0]
        self.assertIn("- **[00:00] Note posée** : Ouverture par la mort : choc immédiat.", bloc)
        self.assertIn("- **[00:12] Passage** « no one had the same fingerprint as you. … It's one of a kind. » "
                      ": Preuve concrète : l'empreinte digitale.", bloc)
        self.assertIn("- **[00:50] Commentaire vidéo** : Le prix arrive ici, après toute la preuve.", bloc)
        self.assertIn("- **[01:30] Texte sur la page** : Un texte\n  sur deux lignes", bloc)
        self.assertIn("- **[01:35] Passage** « Une phrase surlignée »\n", bloc)  # pas de « : » sans texte
        self.assertNotIn("Aucune remarque", bloc)

    def test_sans_notes_ni_traduction(self):
        transcript = F.transcript_essai()
        for p in transcript["paragraphes"]:
            del p["traduction"]
        fiche = Q.rendre_fiche(F.meta_essai(), F.resume_essai(), S.remarques(transcript, {}), "essai", None)
        self.assertIn("Aucune remarque dans l'analyse.", fiche)
        texte = Q.rendre_transcript(F.meta_essai(), transcript)
        self.assertNotIn("**FR**", texte)
        self.assertEqual(texte.count("**EN**"), 3)

    def test_cellules_sans_barre_ni_retour_a_la_ligne(self):
        resume = F.resume_essai()
        resume["faits"]["offre"]["valeur"] = "Un | deux\ntrois"
        resume["structure"][0]["resume"] = "a|b"
        fiche = Q.rendre_fiche(F.meta_essai(), resume, [], "essai", None)
        self.assertIn("| Offre | Un / deux trois | 00:40 |", fiche)
        self.assertIn("| Accroche | a/b |", fiche)

    def test_date_de_publication_absente_prend_celle_de_l_analyse(self):
        meta = F.meta_essai()
        del meta["publiee"]
        fiche = Q.rendre_fiche(meta, F.resume_essai(), [], "essai", None)
        self.assertIn("\ndate: 19/11/2026\n", fiche)

    def test_aucun_tiret_cadratin_dans_le_texte_genere(self):
        fiche = Q.rendre_fiche(F.meta_essai(), F.resume_essai(), remarques_essai(), "essai", "autre/fiche.md")
        self.assertNotIn("—", fiche)
        self.assertNotIn("—", Q.rendre_transcript(F.meta_essai(), F.transcript_essai()))

    def test_voir_aussi_rendu_en_lien_relatif(self):
        fiche = Q.rendre_fiche(F.meta_essai(), F.resume_essai(), [], "essai", "tunnels/x/03-video.md")
        self.assertIn("> Voir aussi : [tunnels/x/03-video.md](../tunnels/x/03-video.md)", fiche)


class TestFicheV3(unittest.TestCase):
    """Les sections de la fiche v3 : remarques recopiées, mesures, landing. Sans landing, rien d'autre ne change."""

    def fiche(self, **kw):
        args = dict(meta=F.meta_essai(), resume=F.resume_essai(), rem=remarques_essai(), ident="essai",
                    voir_aussi=None, transcript=F.transcript_essai())
        args.update(kw)
        return Q.rendre_fiche(**args)

    def test_sans_landing_la_fiche_est_celle_d_avant_aux_sections_v3_pres(self):
        attendu = (P.ICI / "tests" / "attendus" / "fiche_avant_v3.md").read_text(encoding="utf-8")
        # la fiche que rendait le code d'avant la v3 (fichier fabriqué avec lui) : sans transcript, pas de mesures
        self.assertEqual(Q.rendre_fiche(F.meta_essai(), resume_v2(), remarques_essai(), "essai", None), attendu)
        # avec le transcript, seule la table « Mesures » s'ajoute
        avec = self.fiche(resume=resume_v2())
        self.assertIn("\n### Mesures\n\n", avec)
        self.assertEqual(re.sub(r"### Mesures\n\n(?:\|[^\n]*\n)+\n", "", avec), attendu)

    def test_sans_landing_ni_colonne_ni_lien_ni_section(self):
        fiche = self.fiche()
        for absent in ("Ce que dit la page", "landing", "Landing", "Promesse de la page"):
            self.assertNotIn(absent, fiche)
        self.assertIn("| Champ | Ce que dit la VSL | Moment |", fiche)

    def test_a_reprendre_a_eviter_et_decisions_sont_des_citations_avec_leur_instant(self):
        resume = F.resume_essai()
        resume["a_eviter"] = [{"t": 12.0, "texte": "Preuve concrète :\nl'empreinte digitale."}]
        fiche = self.fiche(resume=resume)
        self.assertIn("\n### À reprendre\n\n- **[00:00]** « Ouverture par la mort : choc immédiat. »\n"
                      "- **[00:12]** « Preuve concrète : l'empreinte digitale. »\n", fiche)
        self.assertIn("\n### À éviter\n\n- **[00:12]** « Preuve concrète : l'empreinte digitale. »\n", fiche)
        self.assertIn("\n### Mes décisions\n\n- **[00:50]** « Le prix arrive ici »\n", fiche)

    def test_un_champ_vide_apres_controle_n_a_pas_de_titre(self):
        for vide in ({"pourquoi_ca_marche": "", "a_imiter_quand": "   "}, {"pourquoi_ca_marche": None, "a_imiter_quand": 3}):
            with self.subTest(vide=vide):
                fiche = self.fiche(resume={**F.resume_essai(), **vide})
                self.assertNotIn("## Pourquoi ça marche", fiche)
                self.assertNotIn("## À imiter quand", fiche)
                self.assertNotIn("\n\n\n", fiche)                    # pas de trou à la place des titres
                self.assertIn("## Le contenu", fiche)
        sans = {k: v for k, v in F.resume_essai().items() if k not in ("pourquoi_ca_marche", "a_imiter_quand")}
        self.assertNotIn("## Pourquoi ça marche", self.fiche(resume=sans))
        self.assertIn("## À imiter quand", self.fiche(resume={**sans, "a_imiter_quand": "Un cas."}))

    def test_ces_sections_sont_au_dessus_des_formules(self):
        resume = F.resume_essai()
        resume["a_eviter"] = [{"t": 12.0, "texte": "l'empreinte digitale"}]
        fiche = self.fiche(resume=resume)
        places = [fiche.index(f"\n### {t}\n") for t in ("Structure minutée", "À reprendre", "À éviter", "Mes décisions",
                                                          "Formules à reprendre")]
        self.assertEqual(places, sorted(places))

    def test_une_liste_vide_n_a_pas_de_titre(self):
        fiche = self.fiche()                            # la fixture n'a rien à éviter
        self.assertNotIn("À éviter", fiche)
        fiche = self.fiche(resume={**F.resume_essai(), "a_reprendre": [], "decisions": []})
        for titre in ("À reprendre", "À éviter", "Mes décisions"):
            self.assertNotIn(titre, fiche)

    def test_un_resume_sans_les_champs_v3_ou_abime_ne_plante_pas(self):
        for resume in (resume_v2(), {**F.resume_essai(), "a_reprendre": None, "a_eviter": "x", "decisions": [None, 3, {"t": 1}]}):
            fiche = self.fiche(resume=resume)
            self.assertNotIn("À reprendre", fiche)
            self.assertIn("### Mesures", fiche)

    def test_mesures_juste_apres_la_fiche_technique(self):
        fiche = self.fiche()
        self.assertLess(fiche.index("### Fiche technique"), fiche.index("### Mesures"))
        self.assertLess(fiche.index("| Champ | Analyse |"), fiche.index("### Mesures"))
        self.assertLess(fiche.index("### Mesures"), fiche.index("### Structure minutée"))
        bloc = fiche.split("### Mesures\n\n")[1].split("\n\n### ")[0]
        self.assertEqual(bloc.split("\n"), [
            "| Mesure | Valeur |", "|---|---|",
            "| Durée de la VSL | 3 min 04 |",
            "| Mots | 92 |",
            "| Mots par minute | 30 |",
            "| Part de la VSL avant le premier appel à l'action | 97 % |",
            "| Part de la VSL avant le prix | - |",
            "| Part de la VSL avant la garantie | - |",
            "| Durée de l'étape « Accroche » | 6 % |",
            "| Durée de l'étape « Preuve » | 7 % |",
            "| Durée de l'étape « Tension » | 2 % |"])

    def test_mesures_sans_duree_aucune_valeur_inventee(self):
        meta = F.meta_essai()
        del meta["duree"]
        bloc = self.fiche(meta=meta).split("### Mesures\n\n")[1].split("\n\n### ")[0]
        self.assertIn("| Durée de la VSL | - |", bloc)
        self.assertIn("| Mots par minute | - |", bloc)
        self.assertIn("| Part de la VSL avant le premier appel à l'action | - |", bloc)
        self.assertIn("| Durée de l'étape « Preuve » | - |", bloc)
        self.assertIn("| Mots | 92 |", bloc)

    def test_lignes_mesures(self):
        import mesures as M
        lignes = Q.lignes_mesures(M.mesurer(F.transcript_essai(), F.resume_essai(), 184.7))
        self.assertEqual(lignes[:3], [("Durée de la VSL", "3 min 04"), ("Mots", "92"), ("Mots par minute", "30")])
        self.assertEqual(lignes[-1], ("Durée de l'étape « Tension »", "2 %"))

    def test_avec_landing_le_lien_la_colonne_et_les_lignes_de_la_page(self):
        fiche = self.fiche(resume=F.resume_avec_landing(), landing=landing_essai())
        encart = "\n".join(l for l in fiche.split("\n") if l.startswith(">"))
        self.assertIn("Transcript minuté : [transcript.md](transcript.md). "
                      "Texte de la landing : [landing.md](landing.md). "
                      "Fiche annotée : [fiche-annotee.pdf](fiche-annotee.pdf).", encart)
        self.assertIn("| Champ | Ce que dit la VSL | Ce que dit la page | Moment |", fiche)
        self.assertIn("| Marque | Marque Essai | - | 00:35 |", fiche)
        self.assertIn("| Prix | non dit dans la VSL | Seulement 97 € une fois. | - |", fiche)
        self.assertIn("| Garantie | non dit dans la VSL | Garantie 30 jours satisfait ou remboursé | - |", fiche)
        self.assertIn("| Appel à l'action | Rejoins le programme | - | 03:00 |", fiche)
        self.assertIn("| Promesse de la page | - | Le programme en ligne qui change ta vie. | - |", fiche)
        self.assertIn("| Preuves sur la page | - | Rejoins 5 000 élèves aujourd'hui. | - |", fiche)

    def test_avec_landing_une_valeur_non_dite_sur_la_page_est_ecrite_telle_quelle(self):
        resume = F.resume_avec_landing()
        resume["landing"]["garantie"] = "non dit sur la page"
        fiche = self.fiche(resume=resume, landing=landing_essai())
        self.assertIn("| Garantie | non dit dans la VSL | non dit sur la page | - |", fiche)

    def test_une_landing_dont_le_resume_n_a_pas_le_champ_ne_plante_pas(self):
        fiche = self.fiche(resume=F.resume_essai(), landing=landing_essai())
        self.assertIn("| Prix | non dit dans la VSL | - | - |", fiche)
        self.assertIn("| Promesse de la page | - | - | - |", fiche)

    def test_les_annotations_de_la_landing_sont_recopiees_avec_le_texte_de_la_page(self):
        fiche = self.fiche(resume=F.resume_avec_landing(), landing=landing_essai())
        bloc = fiche.split("\n### Mes annotations de la landing\n\n")[1].split("\n\n## Mes ajouts")[0]
        self.assertEqual(bloc.split("\n"), [
            "- **[page 1] Passage** « programme » : Promesse floue",
            "- **[page 1] Note posée** « Seulement 97 € une fois. » : Prix bas, à comparer à la VSL.",
            "- **[page 2] Texte sur la page** (haut de la page) : La garantie est tout en bas.",
            "- **[page 2] Passage** « remboursé 🔥 »"])
        self.assertLess(fiche.index("### Remarques de Marie"), fiche.index("### Mes annotations de la landing"))

    def test_les_annotations_de_la_landing_restent_avant_mes_videos_et_mes_ajouts(self):
        fiche = self.fiche(resume=F.resume_avec_landing(), landing=landing_essai(), videos=prises_essai())
        titres = re.findall(r"^#{2,3} .*$", fiche, re.M)
        self.assertEqual(titres[-4:], ["### Remarques de Marie", "### Mes annotations de la landing", "## Mes vidéos",
                                       "## Mes ajouts"])

    def test_landing_sans_annotation_pas_de_section(self):
        landing = LA.contenu(F.landing_essai(), F.notes_essai())
        fiche = self.fiche(resume=F.resume_avec_landing(), landing=landing)
        self.assertNotIn("Mes annotations de la landing", fiche)
        self.assertIn("Ce que dit la page", fiche)

    def test_une_annotation_de_plusieurs_lignes_garde_son_retrait(self):
        landing = landing_essai()
        landing["annotations"][0]["texte"] = "Première ligne\nSeconde ligne"
        fiche = self.fiche(resume=F.resume_avec_landing(), landing=landing)
        self.assertIn("« programme » : Première ligne\n  Seconde ligne\n", fiche)

    def test_aucun_tiret_cadratin_avec_landing(self):
        self.assertNotIn("—", self.fiche(resume=F.resume_avec_landing(), landing=landing_essai()))


class TestLandingMd(unittest.TestCase):
    def test_le_texte_de_la_page_sans_images(self):
        texte = Q.rendre_landing(F.meta_essai(), landing_essai())
        self.assertTrue(texte.startswith("# Landing : Zone de génie\n"))
        self.assertIn("https://exemple.com/zone-de-genie", texte)
        self.assertIn("[fiche.md](fiche.md)", texte)
        self.assertIn("\n\n" + F.texte_landing_essai() + "\n", texte)
        self.assertTrue(texte.endswith("🔥\n"))
        for image in ("![", "<img", ".jpg"):
            self.assertNotIn(image, texte)
        self.assertNotIn("annotation", texte.lower())          # les annotations sont dans la fiche
        self.assertNotIn("trop longue", texte)

    def test_une_page_tronquee_le_dit(self):
        landing = landing_essai()
        landing["tronquee"] = True
        self.assertIn("La page était trop longue : la capture s'arrête avant sa fin.", Q.rendre_landing(F.meta_essai(), landing))

    def test_sans_titre_de_capture_celui_de_la_video(self):
        landing = {**landing_essai(), "titre": ""}
        self.assertTrue(Q.rendre_landing(F.meta_essai(), landing).startswith("# Landing : Marque Essai is officially live\n"))

    def test_sans_adresse_pas_de_source(self):
        landing = {**landing_essai(), "url": ""}
        self.assertNotIn("Source", Q.rendre_landing(F.meta_essai(), landing))


class TestFusion(unittest.TestCase):
    def test_fusion_garde_mes_ajouts_et_statut(self):
        ancienne = Q.rendre_fiche(F.meta_essai(), F.resume_essai(), [], "essai", None)
        ancienne = ancienne.replace("statut: inspiration", "statut: fait-sourcé")
        ancienne = ancienne.rstrip("\n") + "\n\nMa remarque perso\n"
        resume = F.resume_essai()
        resume["pourquoi_ca_marche"] = "Un texte tout neuf."
        nouvelle = Q.rendre_fiche(F.meta_essai(), resume, [], "essai", None)

        fusion = Q.fusionner_fiche(nouvelle, ancienne)

        self.assertIn("Ma remarque perso", fusion.split("## Mes ajouts")[1])
        self.assertIn("\nstatut: fait-sourcé\n", fusion)
        self.assertNotIn("statut: inspiration", fusion)
        self.assertIn("Un texte tout neuf.", fusion)  # le reste vient de la nouvelle
        self.assertNotIn("L'ouverture par la mort crée un choc", fusion)
        self.assertEqual(fusion.count("## Mes ajouts"), 1)

    def test_fusion_ancienne_sans_marqueur_est_rendue_telle_quelle(self):
        nouvelle = Q.rendre_fiche(F.meta_essai(), F.resume_essai(), [], "essai", None)
        ancienne = nouvelle.replace("## Mes ajouts", "## Autre titre").replace("statut: inspiration", "statut: fait-sourcé")
        ancienne += "\nMon texte à moi\n"
        self.assertEqual(Q.fusionner_fiche(nouvelle, ancienne), ancienne)

    def test_fusion_sans_ancienne_ou_statut_inchange(self):
        nouvelle = Q.rendre_fiche(F.meta_essai(), F.resume_essai(), [], "essai", None)
        self.assertEqual(Q.fusionner_fiche(nouvelle, None), nouvelle)
        self.assertEqual(Q.fusionner_fiche(nouvelle, nouvelle), nouvelle)


TRANSCRIPTION_PRISE = "# Transcription : Essai\n[00:00] Bonjour à toi.\n[01:05] Voici la suite.\n"
CHEMIN_PRISE_1 = "~/analyse-vsl/data/essai/videos/1/ecran.mp4"


def prises_transcrites(**sur_la_prise_3):
    """Les prises d'essai, la 1re avec sa transcription (le texte de `transcription.md`, comme `gardees` le rend)."""
    prises = prises_essai()
    prises[0]["transcription"] = TRANSCRIPTION_PRISE
    prises[1].update(sur_la_prise_3)
    return prises


class TestPrisesTranscrites(unittest.TestCase):
    """Une prise gardée qui a sa transcription : `prise-<n>.md` à côté de la fiche, et un lien dans « Mes vidéos »."""

    def fiche(self, videos):
        return Q.rendre_fiche(F.meta_essai(), F.resume_essai(), [], "essai", None, videos=videos)

    def ranger(self, racine, videos):
        return Q.ranger_os(ident="essai", meta=F.meta_essai(), resume=F.resume_essai(), rem=remarques_essai(),
                           transcript=F.transcript_essai(), pdf=None, racine=racine, videos=videos)

    def test_la_ligne_de_la_prise_lie_sa_transcription(self):
        fiche = self.fiche(prises_transcrites())
        self.assertIn(f"\n- **Essai** · 2 min 14 · `{CHEMIN_PRISE_1}` · [transcription](prise-1.md)\n", fiche)
        self.assertNotIn("prise-3.md", fiche)             # la prise 3 n'a pas de transcription : sa ligne ne change pas
        self.assertIn("\n- **Plan B** · 0 min 12 · `~/analyse-vsl/data/essai/videos/3/camera-seule.mp4`\n", fiche)

    def test_le_lien_de_la_transcription_ferme_la_ligne_de_la_prise(self):
        fiche = self.fiche(prises_transcrites(transcription=TRANSCRIPTION_PRISE))
        self.assertIn("camera-seule.mp4` · [transcription](prise-3.md)\n", fiche)

    def test_sans_transcription_la_fiche_est_celle_d_avant(self):
        avant = self.fiche(prises_essai())
        for sans in (None, ""):
            with self.subTest(transcription=sans):
                self.assertEqual(self.fiche([{**v, "transcription": sans} for v in prises_essai()]), avant)
        self.assertNotIn("transcription", avant)

    def test_ranger_ecrit_prise_n_md_avec_le_meme_texte(self):
        racine = racine_temporaire(self)
        self.ranger(racine, prises_transcrites())
        dossier = racine / "a-moi" / "swipe-vsl" / SLUG_ESSAI
        self.assertEqual(sorted(p.name for p in dossier.iterdir()), ["fiche.md", "prise-1.md", "transcript.md"])
        self.assertEqual((dossier / "prise-1.md").read_text(encoding="utf-8"), TRANSCRIPTION_PRISE)
        self.assertIn("[transcription](prise-1.md)", (dossier / "fiche.md").read_text(encoding="utf-8"))

    def test_ranger_sans_transcription_ne_pose_aucun_fichier_de_plus(self):
        racine = racine_temporaire(self)
        self.ranger(racine, prises_essai())
        dossier = racine / "a-moi" / "swipe-vsl" / SLUG_ESSAI
        self.assertEqual(sorted(p.name for p in dossier.iterdir()), ["fiche.md", "transcript.md"])

    def test_un_reclic_reecrit_la_prise_et_garde_mes_ajouts(self):
        racine = racine_temporaire(self)
        self.ranger(racine, prises_transcrites())
        dossier = racine / "a-moi" / "swipe-vsl" / SLUG_ESSAI
        fiche = dossier / "fiche.md"
        fiche.write_text(fiche.read_text(encoding="utf-8").rstrip("\n") + "\n\nMa remarque perso\n", encoding="utf-8")
        autre = "# Transcription : Essai\n[00:03] Autre texte.\n"
        videos = prises_transcrites()
        videos[0]["transcription"] = autre
        self.assertNotIn("avertissement", self.ranger(racine, videos))
        self.assertEqual((dossier / "prise-1.md").read_text(encoding="utf-8"), autre)
        apres = fiche.read_text(encoding="utf-8")
        self.assertIn("Ma remarque perso", apres)
        self.assertEqual(apres.count("## Mes vidéos"), 1)
        self.assertEqual(apres.count("[transcription](prise-1.md)"), 1)

    def test_une_fiche_sans_son_titre_mes_ajouts_reste_telle_quelle_et_la_prise_est_quand_meme_ecrite(self):
        racine = racine_temporaire(self)
        self.ranger(racine, prises_essai())
        dossier = racine / "a-moi" / "swipe-vsl" / SLUG_ESSAI
        fiche = dossier / "fiche.md"
        coupee = fiche.read_text(encoding="utf-8").replace("## Mes ajouts", "## Autre titre")
        fiche.write_text(coupee, encoding="utf-8")
        resultat = self.ranger(racine, prises_transcrites())
        self.assertIn("avertissement", resultat)
        self.assertEqual(fiche.read_text(encoding="utf-8"), coupee)
        self.assertTrue((dossier / "prise-1.md").exists())


class TestTranscript(unittest.TestCase):
    def test_transcript_un_bloc_par_paragraphe(self):
        texte = Q.rendre_transcript(F.meta_essai(), F.transcript_essai())
        self.assertIn("# Transcript : Marque Essai is officially live", texte)
        self.assertEqual(re.findall(r"^## .*$", texte, re.M),
                         ["## [00:00 → 00:11]", "## [00:12 → 00:25]", "## [00:30 → 00:33]"])
        bloc = texte.split("## [00:12 → 00:25]\n")[1].split("\n## ")[0]
        lignes = [l for l in bloc.split("\n") if l.strip()]
        self.assertTrue(lignes[0].startswith("**EN** Out of the 117 million people"))
        self.assertTrue(lignes[1].startswith("**FR** Sur les 117 millions de personnes"))

    def test_transcript_suit_la_langue_du_transcript(self):
        transcript = F.transcript_essai()
        transcript["langue"] = "es"
        texte = Q.rendre_transcript(F.meta_essai(), transcript)
        self.assertIn("**ES** Do you know", texte)
        self.assertIn("**FR** Tu sais", texte)


class TestIndex(unittest.TestCase):
    def test_ligne_index(self):
        ligne = Q.ligne_index(f"{SLUG_ESSAI}/fiche.md", F.resume_essai())
        self.assertEqual(
            ligne,
            f"| `{SLUG_ESSAI}/fiche.md` | video-vsl | Unicité personnelle comme point d'entrée vers "
            "l'e-commerce. | E-commerce, Formation | Le talent invisible : une qualité unique que la personne "
            "ne voit pas encore. |")

    def test_ligne_index_sans_tag_garde_le_texte_du_secteur(self):
        sans, vide = F.resume_essai(), F.resume_essai()
        del sans["secteurs"]
        vide["secteurs"] = []
        for resume in (sans, vide):
            self.assertIn("| Formation e-commerce |", Q.ligne_index("video-vsl/x/fiche.md", resume))

    def test_ligne_index_sans_barre_ni_retour_a_la_ligne(self):
        resume = F.resume_essai()
        del resume["secteurs"]
        resume["analyse"]["secteur"] = "A | B\nC"
        self.assertIn("| A / B C |", Q.ligne_index("video-vsl/x/fiche.md", resume))
        resume["secteurs"] = ["A | B"]
        self.assertIn("| A / B |", Q.ligne_index("video-vsl/x/fiche.md", resume))

    def test_index_insere_trie_puis_remplace(self):
        racine = racine_temporaire(self)
        index = racine / "a-moi" / "swipe-vsl" / "INDEX.md"
        depart = index.read_text(encoding="utf-8")
        chemin = f"{SLUG_ESSAI}/fiche.md"

        Q.maj_index(index, Q.ligne_index(chemin, F.resume_essai()), chemin)
        apres = index.read_text(encoding="utf-8")
        lignes = apres.split("\n")
        place = next(i for i, l in enumerate(lignes) if l.startswith(f"| `{chemin}` "))
        # dans la table : après son en-tête, et entre deux lignes qui l'encadrent dans l'ordre (Type, Fiche)
        self.assertGreater(place, lignes.index("## La table"))
        precedente, suivante = voisine(lignes, place, -1), voisine(lignes, place, +1)
        cle = ("video-vsl", chemin)
        self.assertIsNotNone(precedente)
        self.assertIsNotNone(suivante)
        self.assertLess((precedente.group(2), precedente.group(1)), cle)
        self.assertLess(cle, (suivante.group(2), suivante.group(1)))
        self.assertEqual(len(lignes_de_la_table(apres)), len(lignes_de_la_table(depart)) + 1)
        self.assertEqual(len(lignes), len(depart.split("\n")) + 1)

        # 2e appel, autre thématique : une seule ligne pour ce chemin, avec le nouveau texte
        resume = F.resume_essai()
        resume["analyse"]["thematique"] = "Une autre thématique"
        Q.maj_index(index, Q.ligne_index(chemin, resume), chemin)
        final = index.read_text(encoding="utf-8")
        propres = [l for l in final.split("\n") if l.startswith(f"| `{chemin}` ")]
        self.assertEqual(len(propres), 1)
        self.assertIn("Une autre thématique", propres[0])
        self.assertNotIn("Unicité personnelle", final)
        self.assertEqual(len(final.split("\n")), len(lignes))
        # le reste du fichier est resté tel quel, et aucun fichier temporaire ne traîne
        sans = [l for l in final.split("\n") if not l.startswith(f"| `{chemin}` ")]
        self.assertEqual(sans, depart.split("\n"))
        self.assertEqual(list((racine / "a-moi" / "swipe-vsl").glob("*.tmp")), [])

    def test_index_insere_en_fin_de_table_quand_rien_n_est_plus_grand(self):
        racine = racine_temporaire(self)
        index = racine / "a-moi" / "swipe-vsl" / "INDEX.md"
        chemin = "zz-dossier/x/fiche.md"
        ligne = f"| `{chemin}` | zzz-type | a | b | c |"
        Q.maj_index(index, ligne, chemin)
        lignes = index.read_text(encoding="utf-8").split("\n")
        place = lignes.index(ligne)
        self.assertTrue(lignes[place - 1].startswith("| `"))
        self.assertFalse(lignes[place + 1].startswith("|"))  # la table finit là : ce qui la suit reste après

    def test_deux_rangements_en_meme_temps_gardent_les_deux_lignes(self):
        """Sans verrou, les deux fils liraient l'INDEX avant que l'un des deux l'écrive : une ligne se perdrait.
        L'écriture est ralentie pour que le chevauchement soit certain, pas seulement possible."""
        racine = racine_temporaire(self)
        index = racine / "a-moi" / "swipe-vsl" / "INDEX.md"
        vraie_ecriture = Q._ecrire

        def lente(chemin, texte):
            time.sleep(0.15)
            vraie_ecriture(chemin, texte)

        chemins = ["video-vsl/zz-premiere/fiche.md", "video-vsl/zz-seconde/fiche.md"]
        with mock.patch.object(Q, "_ecrire", lente):
            fils = [threading.Thread(target=Q.maj_index, args=(index, f"| `{c}` | video-vsl | a | b | c |", c))
                    for c in chemins]
            for fil in fils:
                fil.start()
            for fil in fils:
                fil.join(timeout=10)
        texte = index.read_text(encoding="utf-8")
        for c in chemins:
            self.assertEqual(texte.count(f"| `{c}` "), 1, c)

    def test_ecriture_dans_un_fichier_voisin_au_nom_unique_et_sans_reste(self):
        racine = racine_temporaire(self)
        cible = racine / "a-moi" / "swipe-vsl" / "essai.md"
        noms = []
        vrai_replace = Path.replace

        def note(self, destination):
            noms.append(self.name)
            return vrai_replace(self, destination)

        with mock.patch.object(Path, "replace", note):
            Q._ecrire(cible, "un")
            Q._ecrire(cible, "deux")
        self.assertEqual(cible.read_text(encoding="utf-8"), "deux")
        self.assertEqual(len(set(noms)), 2)                       # un nom différent à chaque écriture
        self.assertTrue(all(n.startswith("essai.md.") and n.endswith(".tmp") for n in noms))
        self.assertEqual(list((racine / "a-moi" / "swipe-vsl").glob("essai.md.*")), [])
        # une écriture qui échoue ne laisse pas son fichier voisin derrière elle
        with mock.patch.object(Path, "replace", side_effect=OSError("disque plein")):
            with self.assertRaises(OSError):
                Q._ecrire(cible, "trois")
        self.assertEqual(cible.read_text(encoding="utf-8"), "deux")
        self.assertEqual(list((racine / "a-moi" / "swipe-vsl").glob("essai.md.*")), [])

    def test_index_sans_table_refuse(self):
        racine = racine_temporaire(self)
        index = racine / "a-moi" / "swipe-vsl" / "INDEX.md"
        index.write_text("# Rien ici\n", encoding="utf-8")
        with self.assertRaises(ValueError):
            Q.maj_index(index, "| `video-vsl/x/fiche.md` | video-vsl | a | b | c |", "video-vsl/x/fiche.md")
        self.assertEqual(index.read_text(encoding="utf-8"), "# Rien ici\n")


class TestMemeLien(unittest.TestCase):
    def ecrire_fiche(self, racine, rel, source, inline=False):
        chemin = racine / "a-moi" / "swipe-vsl" / rel
        chemin.parent.mkdir(parents=True, exist_ok=True)
        if inline:
            frontmatter = f"source: {source}"
        else:
            frontmatter = f"source: >-\n  {source}"
        chemin.write_text(f"---\ntype: video-vsl\n{frontmatter}\ndate: 2026-11-05\n---\n# Swipe : x\n",
                          encoding="utf-8")
        return chemin

    def test_meme_lien_sans_requete_ni_barre_finale(self):
        racine = racine_temporaire(self)
        self.ecrire_fiche(racine, "tunnels/x/03-video.md",
                          "Marque Essai, https://x.com/marqueessai/status/2114764112895037679/?s=46 · vu le 05/11")
        self.assertEqual(Q.chercher_meme_lien(racine, "https://x.com/marqueessai/status/2114764112895037679?s=20"),
                         "tunnels/x/03-video.md")

    def test_lien_inline_et_autre_lien_ignore(self):
        racine = racine_temporaire(self)
        self.ecrire_fiche(racine, "video-vsl/a.md", "https://x.com/u/status/1234", inline=True)
        self.assertEqual(Q.chercher_meme_lien(racine, "https://x.com/u/status/1234"), "video-vsl/a.md")
        # un lien plus long dont le nôtre n'est que le début n'est pas le même lien
        self.assertIsNone(Q.chercher_meme_lien(racine, "https://x.com/u/status/123"))
        self.assertIsNone(Q.chercher_meme_lien(racine, "https://x.com/u/status/9999"))
        self.assertIsNone(Q.chercher_meme_lien(racine, ""))

    def test_deux_videos_youtube_ne_se_confondent_pas(self):
        racine = racine_temporaire(self)
        self.ecrire_fiche(racine, "video-youtube/a.md", "https://www.youtube.com/watch?v=AAAA&t=10s")
        self.assertEqual(Q.chercher_meme_lien(racine, "https://www.youtube.com/watch?v=AAAA"),
                         "video-youtube/a.md")
        self.assertIsNone(Q.chercher_meme_lien(racine, "https://www.youtube.com/watch?v=BBBB"))

    def test_corps_et_fiche_exclue_ignores(self):
        racine = racine_temporaire(self)
        lien = "https://x.com/u/status/42"
        # le lien ailleurs que dans le frontmatter `source:` ne compte pas
        corps = racine / "a-moi" / "swipe-vsl" / "corps.md"
        corps.parent.mkdir(parents=True, exist_ok=True)
        corps.write_text(f"---\ntype: video-vsl\n---\n# Swipe\nSource : {lien}\n", encoding="utf-8")
        self.assertIsNone(Q.chercher_meme_lien(racine, lien))
        # la fiche qu'on est en train de réécrire ne se signale pas elle-même
        self.ecrire_fiche(racine, "video-vsl/moi/fiche.md", lien)
        self.assertEqual(Q.chercher_meme_lien(racine, lien), "video-vsl/moi/fiche.md")
        self.assertIsNone(Q.chercher_meme_lien(racine, lien, sauf="video-vsl/moi/fiche.md"))


class TestRanger(unittest.TestCase):
    def ranger(self, racine, **kw):
        args = dict(ident="essai", meta=F.meta_essai(), resume=F.resume_essai(), rem=remarques_essai(),
                    transcript=F.transcript_essai(), pdf=None, racine=racine)
        args.update(kw)
        return Q.ranger_os(**args)

    def test_ranger_ecrit_fiche_transcript_pdf_et_index(self):
        racine = racine_temporaire(self)
        pdf = racine / "source.pdf"
        pdf.write_bytes(b"%PDF-1.4 essai")
        resultat = self.ranger(racine, pdf=pdf)

        self.assertEqual(resultat, {"slug": SLUG_ESSAI, "chemin": f"a-moi/swipe-vsl/{SLUG_ESSAI}/fiche.md"})
        dossier = racine / "a-moi" / "swipe-vsl" / SLUG_ESSAI
        self.assertEqual(sorted(p.name for p in dossier.iterdir()), ["fiche-annotee.pdf", "fiche.md", "transcript.md"])
        self.assertEqual((dossier / "fiche-annotee.pdf").read_bytes(), b"%PDF-1.4 essai")
        fiche = (dossier / "fiche.md").read_text(encoding="utf-8")
        self.assertIn("<!-- analyse: essai -->", fiche)
        self.assertIn("[fiche-annotee.pdf](fiche-annotee.pdf)", fiche)
        self.assertIn("**EN**", (dossier / "transcript.md").read_text(encoding="utf-8"))
        index = (racine / "a-moi" / "swipe-vsl" / "INDEX.md").read_text(encoding="utf-8")
        self.assertEqual(index.count(f"| `{SLUG_ESSAI}/fiche.md` |"), 1)

    def test_ranger_sans_pdf(self):
        racine = racine_temporaire(self)
        self.ranger(racine)
        dossier = racine / "a-moi" / "swipe-vsl" / SLUG_ESSAI
        self.assertFalse((dossier / "fiche-annotee.pdf").exists())
        self.assertNotIn("fiche-annotee.pdf", (dossier / "fiche.md").read_text(encoding="utf-8"))

    def test_slug_collision(self):
        racine = racine_temporaire(self)
        autre = racine / "a-moi" / "swipe-vsl" / SLUG_ESSAI
        autre.mkdir(parents=True)
        (autre / "fiche.md").write_text("---\ntype: video-vsl\n---\n<!-- analyse: une-autre -->\n# Swipe\n",
                                        encoding="utf-8")
        resultat = self.ranger(racine)
        self.assertEqual(resultat["slug"], SLUG_ESSAI + "-2")
        self.assertEqual(resultat["chemin"], f"a-moi/swipe-vsl/{SLUG_ESSAI}-2/fiche.md")
        # l'autre analyse n'a pas bougé
        self.assertIn("une-autre", (autre / "fiche.md").read_text(encoding="utf-8"))
        # la même analyse rangée une 2e fois retrouve son dossier, sans en ouvrir un 3e
        self.assertEqual(self.ranger(racine)["slug"], SLUG_ESSAI + "-2")
        # une fiche sans repère d'analyse (écrite à la main) compte comme une autre analyse : on passe au suivant
        main = racine / "a-moi" / "swipe-vsl" / (SLUG_ESSAI + "-3")
        main.mkdir()
        (main / "fiche.md").write_text("# Une fiche faite à la main\n", encoding="utf-8")
        self.assertEqual(self.ranger(racine, ident="troisieme")["slug"], SLUG_ESSAI + "-4")

    def test_un_dossier_sans_fiche_est_libre(self):
        """Le reste d'un rangement raté (dossier créé, fiche jamais écrite) n'est pas l'analyse d'un autre :
        le rangement suivant le reprend au lieu d'ouvrir un `-2` et de laisser le dossier vide."""
        racine = racine_temporaire(self)
        base = racine / "a-moi" / "swipe-vsl"
        (base / SLUG_ESSAI).mkdir(parents=True)
        (base / SLUG_ESSAI / "transcript.md").write_text("reste d'un rangement raté", encoding="utf-8")
        resultat = self.ranger(racine)
        self.assertEqual(resultat["slug"], SLUG_ESSAI)
        self.assertTrue((base / SLUG_ESSAI / "fiche.md").exists())
        self.assertFalse((base / (SLUG_ESSAI + "-2")).exists())

    def test_slug_sans_doubler_la_marque(self):
        # le titre court « Marque Essai : zone of genius » porte déjà la marque de l'auteur
        racine = racine_temporaire(self)
        self.assertEqual(self.ranger(racine)["slug"], "marque-essai-zone-of-genius")

    def test_slug_prefixe_par_la_marque_absente_du_titre(self):
        racine = racine_temporaire(self)
        resume = F.resume_essai()
        resume["titre_court"] = "Le talent invisible"
        self.assertEqual(self.ranger(racine, resume=resume)["slug"], "marque-essai-le-talent-invisible")
        # un titre court qui ne commence pas par la marque entière reçoit quand même le préfixe
        resume["titre_court"] = "Ecom : talent"
        self.assertEqual(self.ranger(racine, resume=resume, ident="autre")["slug"], "marque-essai-ecom-talent")

    def test_slug_titre_court_vide_prend_le_titre_de_la_video(self):
        racine = racine_temporaire(self)
        resume = F.resume_essai()
        resume["titre_court"] = ""
        # « Marque Essai is officially live » commence déjà par la marque : pas de doublon
        self.assertEqual(self.ranger(racine, resume=resume)["slug"], "marque-essai-is-officially-live")
        meta = F.meta_essai()
        meta["titre"] = "Officially live"
        self.assertEqual(self.ranger(racine, resume=resume, meta=meta, ident="autre")["slug"],
                         "marque-essai-officially-live")

    def test_slug_sans_auteur_et_slug_borne_a_60(self):
        racine = racine_temporaire(self)
        meta = F.meta_essai()
        meta["auteur"] = ""
        self.assertEqual(self.ranger(racine, meta=meta)["slug"], "marque-essai-zone-of-genius")
        meta["auteur"] = "Marque Sans Rapport"
        resume = F.resume_essai()
        resume["titre_court"] = "Un sujet très long " * 6
        slug = self.ranger(racine, meta=meta, resume=resume, ident="long")["slug"]
        self.assertLessEqual(len(slug), 60)
        self.assertTrue(slug.startswith("marque-sans-rapport-un-sujet-tres-long"))
        self.assertFalse(slug.endswith("-"))

    def test_slug_recu_reutilise_tel_quel(self):
        racine = racine_temporaire(self)
        resultat = self.ranger(racine, slug="mon-slug-a-moi")
        self.assertEqual(resultat["slug"], "mon-slug-a-moi")
        self.assertTrue((racine / "a-moi" / "swipe-vsl" / "mon-slug-a-moi" / "fiche.md").exists())
        # même si le dossier existe déjà pour une autre analyse : le slug reçu gagne
        resultat = self.ranger(racine, ident="autre", slug="mon-slug-a-moi")
        self.assertEqual(resultat["slug"], "mon-slug-a-moi")

    def test_ranger_deux_fois_garde_mes_ajouts_et_statut(self):
        racine = racine_temporaire(self)
        self.ranger(racine)
        fiche = racine / "a-moi" / "swipe-vsl" / SLUG_ESSAI / "fiche.md"
        texte = fiche.read_text(encoding="utf-8").replace("statut: inspiration", "statut: fait-sourcé")
        fiche.write_text(texte.rstrip("\n") + "\n\nMa remarque perso\n", encoding="utf-8")

        resume = F.resume_essai()
        resume["a_imiter_quand"] = "Une nouvelle situation."
        self.assertNotIn("avertissement", self.ranger(racine, resume=resume))

        apres = fiche.read_text(encoding="utf-8")
        self.assertIn("Ma remarque perso", apres)
        self.assertIn("statut: fait-sourcé", apres)
        self.assertIn("Une nouvelle situation.", apres)
        self.assertNotIn("Voir aussi", apres)  # la fiche ne se signale pas elle-même
        index =(racine / "a-moi" / "swipe-vsl" / "INDEX.md").read_text(encoding="utf-8")
        self.assertEqual(index.count(f"| `{SLUG_ESSAI}/fiche.md` |"), 1)
        self.assertEqual(list((racine / "a-moi" / "swipe-vsl").rglob("*.tmp")), [])

    def test_reclic_garde_mes_ajouts_et_refait_mes_videos(self):
        racine = racine_temporaire(self)
        self.ranger(racine, videos=prises_essai())
        fiche = racine / "a-moi" / "swipe-vsl" / SLUG_ESSAI / "fiche.md"
        avant = fiche.read_text(encoding="utf-8")
        self.assertIn("## Mes vidéos", avant)
        fiche.write_text(avant.rstrip("\n") + "\n\nMa remarque perso\n", encoding="utf-8")

        self.assertNotIn("avertissement", self.ranger(racine, videos=prises_essai()[:1]))   # la 2e prise n'est plus gardée

        apres = fiche.read_text(encoding="utf-8")
        self.assertIn("Ma remarque perso", apres)                       # « Mes ajouts » reste à Marie
        self.assertEqual(apres.count("## Mes vidéos"), 1)
        self.assertIn("- **Essai** · 2 min 14 · ", apres)
        self.assertNotIn("Plan B", apres)                               # la partie suit les prises d'aujourd'hui
        self.assertLess(apres.index("## Mes vidéos"), apres.index("## Mes ajouts"))

        self.ranger(racine)                                             # plus aucune prise gardée : la partie disparaît
        sans = fiche.read_text(encoding="utf-8")
        self.assertNotIn("Mes vidéos", sans)
        self.assertIn("Ma remarque perso", sans)

    def test_ranger_avec_landing_ecrit_landing_md_a_cote_de_la_fiche(self):
        racine = racine_temporaire(self)
        self.ranger(racine, resume=F.resume_avec_landing(), landing=landing_essai())
        dossier = racine / "a-moi" / "swipe-vsl" / SLUG_ESSAI
        self.assertEqual(sorted(p.name for p in dossier.iterdir()), ["fiche.md", "landing.md", "transcript.md"])
        self.assertEqual((dossier / "landing.md").read_text(encoding="utf-8"),
                         Q.rendre_landing(F.meta_essai(), landing_essai()))
        fiche = (dossier / "fiche.md").read_text(encoding="utf-8")
        self.assertIn("[landing.md](landing.md)", fiche)
        self.assertIn("| Prix | non dit dans la VSL | Seulement 97 € une fois. | - |", fiche)
        self.assertEqual(list((racine / "a-moi" / "swipe-vsl").rglob("*.tmp")), [])

    def test_ranger_sans_landing_ne_cree_pas_landing_md(self):
        racine = racine_temporaire(self)
        self.ranger(racine)
        dossier = racine / "a-moi" / "swipe-vsl" / SLUG_ESSAI
        self.assertFalse((dossier / "landing.md").exists())
        self.assertNotIn("landing.md", (dossier / "fiche.md").read_text(encoding="utf-8"))

    def test_ranger_ecrit_les_mesures_dans_la_fiche(self):
        racine = racine_temporaire(self)
        self.ranger(racine)
        fiche = (racine / "a-moi" / "swipe-vsl" / SLUG_ESSAI / "fiche.md").read_text(encoding="utf-8")
        self.assertIn("| Mots par minute | 30 |", fiche)
        self.assertIn("### À reprendre", fiche)

    def test_reclic_avec_landing_garde_mes_ajouts_et_refait_landing_md(self):
        racine = racine_temporaire(self)
        self.ranger(racine, resume=F.resume_avec_landing(), landing=landing_essai())
        dossier = racine / "a-moi" / "swipe-vsl" / SLUG_ESSAI
        texte = (dossier / "fiche.md").read_text(encoding="utf-8")
        (dossier / "fiche.md").write_text(texte.rstrip("\n") + "\n\nMa remarque perso\n", encoding="utf-8")
        (dossier / "landing.md").write_text("vieux texte", encoding="utf-8")

        autre = landing_essai()
        autre["annotations"] = autre["annotations"][:1]
        self.assertNotIn("avertissement", self.ranger(racine, resume=F.resume_avec_landing(), landing=autre))
        self.assertIn("Ma remarque perso", (dossier / "fiche.md").read_text(encoding="utf-8"))
        self.assertEqual((dossier / "landing.md").read_text(encoding="utf-8"), Q.rendre_landing(F.meta_essai(), autre))

    def test_landing_md_s_ecrit_meme_quand_la_fiche_n_a_plus_son_titre_mes_ajouts(self):
        racine = racine_temporaire(self)
        self.ranger(racine)
        dossier = racine / "a-moi" / "swipe-vsl" / SLUG_ESSAI
        texte = (dossier / "fiche.md").read_text(encoding="utf-8").replace("## Mes ajouts", "## Autre titre")
        (dossier / "fiche.md").write_text(texte, encoding="utf-8")
        resultat = self.ranger(racine, resume=F.resume_avec_landing(), landing=landing_essai())
        self.assertIn("avertissement", resultat)
        self.assertEqual((dossier / "fiche.md").read_text(encoding="utf-8"), texte)    # la fiche reste intacte
        self.assertTrue((dossier / "landing.md").exists())                              # comme le transcript

    def test_fiche_sans_titre_mes_ajouts_reste_intacte(self):
        racine = racine_temporaire(self)
        self.ranger(racine)
        dossier = racine / "a-moi" / "swipe-vsl" / SLUG_ESSAI
        fiche = dossier / "fiche.md"
        texte = fiche.read_text(encoding="utf-8").replace("## Mes ajouts", "## Mon titre à moi")
        fiche.write_text(texte + "\nMon texte à moi\n", encoding="utf-8")
        avant = fiche.read_bytes()
        (dossier / "transcript.md").write_text("vieux transcript", encoding="utf-8")
        pdf = racine / "source.pdf"
        pdf.write_bytes(b"%PDF-1.4 neuf")
        resume = F.resume_essai()
        resume["analyse"]["thematique"] = "Une thématique toute neuve"

        resultat = self.ranger(racine, resume=resume, pdf=pdf)

        self.assertEqual(fiche.read_bytes(), avant)  # la fiche n'a pas bougé d'un octet
        self.assertEqual(resultat["avertissement"],
                         "La fiche n'a plus son titre « Mes ajouts » : elle n'a pas été mise à jour. "
                         "Remets le titre ## Mes ajouts à la fin de fiche.md pour que l'app la mette à jour.")
        self.assertEqual((resultat["slug"], resultat["chemin"]),
                         (SLUG_ESSAI, f"a-moi/swipe-vsl/{SLUG_ESSAI}/fiche.md"))
        # le reste est bien mis à jour
        self.assertIn("**EN**", (dossier / "transcript.md").read_text(encoding="utf-8"))
        self.assertEqual((dossier / "fiche-annotee.pdf").read_bytes(), b"%PDF-1.4 neuf")
        index = (racine / "a-moi" / "swipe-vsl" / "INDEX.md").read_text(encoding="utf-8")
        ligne = [l for l in index.split("\n") if l.startswith(f"| `{SLUG_ESSAI}/fiche.md` ")]
        self.assertEqual(len(ligne), 1)
        self.assertIn("Une thématique toute neuve", ligne[0])
        # une fois le titre remis, la fiche se met à jour et l'avertissement disparaît
        fiche.write_text(fiche.read_text(encoding="utf-8").replace("## Mon titre à moi", "## Mes ajouts"),
                         encoding="utf-8")
        self.assertNotIn("avertissement", self.ranger(racine, resume=resume))
        apres = fiche.read_text(encoding="utf-8")
        self.assertIn("Une thématique toute neuve", apres)
        self.assertIn("Mon texte à moi", apres)

    def test_voir_aussi(self):
        racine = racine_temporaire(self)
        existante = racine / "a-moi" / "swipe-vsl" / "autres" / "03-video.md"
        existante.parent.mkdir(parents=True)
        existante.write_text(
            "---\ntype: video-vsl\nsource: >-\n  Marque Essai, "
            "https://x.com/marqueessai/status/2114764112895037679 · le 05/11\n---\n# Swipe : l'autre\n",
            encoding="utf-8")
        avant = existante.read_bytes()

        self.ranger(racine)

        fiche = (racine / "a-moi" / "swipe-vsl" / SLUG_ESSAI / "fiche.md").read_text(encoding="utf-8")
        self.assertIn("Voir aussi : [autres/03-video.md](../autres/03-video.md)", fiche)
        self.assertEqual(existante.read_bytes(), avant)  # la fiche existante n'a pas bougé d'un octet
        # ranger une 2e fois ne fait pas voir la fiche à elle-même
        self.ranger(racine)
        fiche = (racine / "a-moi" / "swipe-vsl" / SLUG_ESSAI / "fiche.md").read_text(encoding="utf-8")
        self.assertEqual(fiche.count("Voir aussi"), 1)
        self.assertNotIn(f"{SLUG_ESSAI}/fiche.md](", fiche)


if __name__ == "__main__":
    unittest.main()
