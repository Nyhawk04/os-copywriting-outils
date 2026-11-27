"""La page d'une analyse, lue dans ses fichiers : fenêtres (dialogues modaux qui reçoivent le focus), aide des raccourcis,
bibliothèque (recherche, tri, compteur), contrastes de couleur lus dans les vraies feuilles de style, focus visible,
mise en page des commentaires et de la vidéo.

Ce que seul un vrai navigateur sait (le piège du focus, Échap, le défilement) est dans `tests/essai_confort.mjs`.
"""
import re
import unittest
from html.parser import HTMLParser
from pathlib import Path

ICI = Path(__file__).resolve().parent
STATIC = ICI.parent / "static"
INDEX = (STATIC / "index.html").read_text(encoding="utf-8")
STYLE = (STATIC / "style.css").read_text(encoding="utf-8")
PAGE = (STATIC / "page.css").read_text(encoding="utf-8")
APP = (STATIC / "app.js").read_text(encoding="utf-8")


class Balises(HTMLParser):
    """Les balises d'un fichier HTML, avec leurs attributs et leur ancêtre `#outils` éventuel."""

    def __init__(self, html):
        super().__init__()
        self.balises = []
        self._pile = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        dans_outils = any(a.get("id") == "outils" for _, a in self._pile) or attrs.get("id") == "outils"
        self.balises.append({"tag": tag, "attrs": attrs, "dans_outils": dans_outils})
        if tag not in ("meta", "link", "input", "br", "img", "path", "rect", "ellipse"):
            self._pile.append((tag, attrs))

    def handle_startendtag(self, tag, attrs):   # `<path d="…"/>` : une balise qui s'ouvre et se ferme seule
        dans_outils = any(a.get("id") == "outils" for _, a in self._pile)
        self.balises.append({"tag": tag, "attrs": dict(attrs), "dans_outils": dans_outils})

    def handle_endtag(self, tag):
        while self._pile:
            if self._pile.pop()[0] == tag:
                break


class TestPageIndex(unittest.TestCase):
    def setUp(self):
        self.balises = Balises(INDEX).balises

    def par_id(self, ident):
        trouvees = [b for b in self.balises if b["attrs"].get("id") == ident]
        self.assertEqual(len(trouvees), 1, f"#{ident} : {len(trouvees)} fois dans index.html")
        return trouvees[0]["attrs"]

    def test_confort_js_est_charge_avant_app_js(self):
        scripts = re.findall(r'<script src="/static/([\w.-]+)"></script>', INDEX)
        self.assertIn("confort.js", scripts)
        self.assertLess(scripts.index("confort.js"), scripts.index("app.js"))

    def test_chaque_bouton_de_la_barre_d_outils_a_un_nom_pour_les_lecteurs_d_ecran(self):
        boutons = [b for b in self.balises if b["tag"] == "button" and b["dans_outils"]]
        self.assertEqual(len(boutons), 13)   # 8 outils, annuler, refaire, les 3 du zoom
        for b in boutons:
            with self.subTest(b["attrs"]):
                self.assertTrue((b["attrs"].get("aria-label") or "").strip())

    def test_chaque_fenetre_est_un_dialogue_modal_qui_peut_recevoir_le_focus(self):
        cartes = [b["attrs"] for b in self.balises if "modale-carte" in (b["attrs"].get("class") or "").split()]
        self.assertEqual(len(cartes), 3)   # Enregistrer, la revue d'une prise, Réglages
        for a in cartes:
            with self.subTest(a.get("aria-labelledby")):
                self.assertEqual((a.get("role"), a.get("aria-modal"), a.get("tabindex")), ("dialog", "true", "-1"))

    def test_les_boutons_pour_fermer_une_fenetre_ont_un_nom(self):
        for ident in ("enr-fermer", "rev-fermer", "reg-fermer"):
            self.assertTrue(self.par_id(ident).get("aria-label"), ident)

    def test_l_aide_des_raccourcis_a_son_bouton_et_sa_bulle(self):
        bouton = self.par_id("bouton-aide")
        self.assertEqual(bouton.get("aria-controls"), "aide-raccourcis")
        self.assertTrue(bouton.get("aria-label"))
        self.assertIn("hidden", self.par_id("aide-raccourcis"))

    def test_l_aide_liste_exactement_les_touches_que_le_clavier_gere(self):
        """Les lettres des outils sont lues dans RACCOURCIS (app.js) : une touche ajoutée au code sans l'aide, ou l'inverse,
        fait échouer ce test."""
        table = re.search(r"const RACCOURCIS = \{([^}]*)\}", APP).group(1)
        lettres = re.findall(r"\b([a-z]):\s*\"", table)
        self.assertEqual(sorted(lettres), sorted("vhntpmfe"))
        bulle = re.search(r'<div id="aide-raccourcis".*?</dl>', INDEX, re.S).group(0)
        touches = re.findall(r"<kbd>(.*?)</kbd>", bulle)
        attendues = {"Espace", "←", "→", "C", "Échap", "Suppr", "⌘Z", "⇧⌘Z", "?"} | {l.upper() for l in lettres}
        self.assertEqual(set(touches), attendues)
        self.assertEqual(len(touches), len(attendues), "une touche listée deux fois")

    def test_la_bibliotheque_a_sa_recherche_son_tri_et_son_compteur(self):
        self.assertEqual(self.par_id("recherche").get("type"), "search")
        self.assertTrue(self.par_id("recherche").get("aria-label"))
        self.assertTrue(self.par_id("tri").get("aria-label"))
        valeurs = re.findall(r'<option value="(\w+)"[^>]*>', re.search(r'<select id="tri".*?</select>', INDEX, re.S).group(0))
        self.assertEqual(valeurs, ["recentes", "titre", "duree"])
        self.par_id("compteur-liste")


class TestCablage(unittest.TestCase):
    """app.js n'a que du câblage : les décisions sont dans confort.js. Ces contrôles voient ce qu'un oubli de câblage casserait."""

    def test_les_fenetres_sont_branchees_une_seule_fois_et_reglages_n_a_plus_son_propre_echap(self):
        self.assertEqual(APP.count("Confort.brancherFenetres(document)"), 1)
        self.assertNotIn('$("#panneau-reglages").addEventListener("keydown"', APP)

    def test_le_clavier_laisse_espace_et_les_fleches_a_la_video_et_le_point_d_interrogation_ouvre_l_aide(self):
        self.assertIn("Confort.laVideoGardeSaTouche(e.key, cible.tagName)", APP)
        self.assertIn('if (e.key === "?")', APP)

    def test_le_selecteur_de_vitesse_rend_le_focus(self):
        self.assertRegex(APP, r'\$\("#vitesse"\)\.onchange = \(e\) => \{[^}]*e\.target\.blur\(\)')

    def test_chaque_saut_passe_par_sauterA_qui_fait_suivre_le_texte_et_la_liste(self):
        corps = re.search(r"function sauterA\(.*?\n  }\n", APP, re.S).group(0)
        self.assertIn("suivreTexte(true", corps)
        self.assertIn("suivreCommentaire(", corps)


def regle(css, selecteur):
    """Les déclarations de la règle dont le sélecteur est exactement `selecteur` (la dernière si elle revient)."""
    trouvees = re.findall(r"(?m)^\s*" + re.escape(selecteur) + r"\s*\{([^}]*)\}", css)
    assert trouvees, f"aucune règle « {selecteur} »"
    declarations = {}
    for bloc in trouvees:
        for nom, valeur in re.findall(r"([\w-]+)\s*:\s*([^;]+);?", bloc):
            declarations[nom] = valeur.strip()
    return declarations


JETONS = dict(re.findall(r"(--[\w-]+):\s*(#[0-9a-fA-F]{3,6})\s*;", re.search(r":root\s*\{([^}]*)\}", STYLE).group(1)))


def couleur(valeur):
    """`#abc`, `#aabbcc` ou `var(--jeton)` (lu dans :root de style.css) → (r, g, b)."""
    valeur = valeur.strip()
    m = re.fullmatch(r"var\((--[\w-]+)\)", valeur)
    if m:
        valeur = JETONS[m.group(1)]
    h = valeur.lstrip("#")
    h = "".join(c * 2 for c in h) if len(h) == 3 else h
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def luminance(rgb):
    def canal(c):
        c /= 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (canal(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contraste(a, b):
    """Le rapport de contraste WCAG de deux couleurs."""
    la, lb = sorted((luminance(couleur(a)), luminance(couleur(b))), reverse=True)
    return (la + 0.05) / (lb + 0.05)


SEUIL = 4.5


class TestContrastes(unittest.TestCase):
    """Les couleurs sont lues dans style.css et page.css : un changement de CSS qui casse un contraste fait échouer ici."""

    def verifier(self, nom, texte, fond):
        rapport = contraste(texte, fond)
        self.assertGreaterEqual(rapport, SEUIL, f"{nom} : {texte} sur {fond} = {rapport:.2f}:1 (il faut {SEUIL}:1)")

    def test_le_gris_le_plus_doux_se_lit_sur_chacun_de_ses_fonds(self):
        tres_doux = "var(--tres-doux)"
        carte = regle(STYLE, ".carte")["background"]                      # le panneau blanc où vivent presque tous les textes
        self.verifier("--tres-doux sur une carte", tres_doux, carte)
        self.verifier("--tres-doux sur une ligne survolée", tres_doux, regle(STYLE, ".item:hover")["background"])

    def test_le_titre_de_la_liste_se_lit_sur_le_fond_de_la_page(self):
        self.verifier(".biblio-sous", regle(STYLE, ".biblio-sous")["color"], "var(--fond)")

    def test_le_timecode_du_transcript_se_lit_au_repos_au_survol_et_en_cours(self):
        page = regle(PAGE, ".page")["background"]
        self.verifier(".tc", regle(PAGE, ".tc")["color"], page)
        self.verifier(".tc:hover", regle(PAGE, ".tc:hover")["color"], regle(PAGE, ".tc:hover")["background"])
        self.verifier(".ligne.en-cours .tc", regle(PAGE, ".ligne.en-cours .tc")["color"], regle(PAGE, ".ligne.en-cours .tc")["background"])

    def test_les_en_tetes_du_transcript_se_lisent_sur_la_page(self):
        page = regle(PAGE, ".page")["background"]
        for selecteur in (".page-tete", ".entetes-col", ".page-infos"):
            with self.subTest(selecteur):
                self.verifier(selecteur, regle(PAGE, selecteur)["color"], page)

    def test_les_etiquettes_de_la_bibliotheque_dont_prete_se_lisent_sur_leur_fond(self):
        for selecteur in (".etiquette", ".etiquette.ok", ".etiquette.encours", ".etiquette.ko"):
            with self.subTest(selecteur):
                base = regle(STYLE, ".etiquette")
                r = regle(STYLE, selecteur)
                self.verifier(selecteur, r.get("color", base["color"]), r.get("background", base["background"]))

    @staticmethod
    def textes_gris():
        """Chaque règle (style.css et page.css) dont le texte est un des deux gris (`--doux`, `--tres-doux`) : `(sélecteur,
        gris, fonds possibles)`. Les fonds possibles sont le fond de la page, le panneau blanc et, quand la règle en pose un,
        le sien : une règle n'est pas toujours posée sur un seul fond, alors on les essaie tous."""
        trouves = []
        for css in (STYLE, PAGE):
            for selecteur, corps in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
                m = re.search(r"(?<![\w-])color\s*:\s*(var\(--(?:tres-)?doux\))\s*[;}]?", corps)
                if not m:
                    continue
                fonds = ["var(--fond)", "var(--panneau)"]
                propre = re.search(r"(?<![\w-])background(?:-color)?\s*:\s*(#[0-9a-fA-F]{3,6}|var\(--[\w-]+\))\s*[;}]?", corps)
                if propre:
                    fonds.append(propre.group(1))
                trouves.append((" ".join(selecteur.split()), m.group(1), fonds))
        return trouves

    def test_chaque_gris_de_texte_se_lit_sur_tous_les_fonds_ou_il_peut_se_trouver(self):
        """Ce que dit A-LIRE : « les gris du texte ont un contraste d'au moins 4,5:1 sur leur fond ». Calculé pour chaque règle,
        sur chacun de ses fonds possibles, et pas seulement sur une carte blanche."""
        gris = self.textes_gris()
        selecteurs = {s for s, _, _ in gris}
        # le contrôle voit bien ce qu'il doit voir : les deux règles de la revue finale, et de quoi en voir d'autres
        self.assertIn(".biblio-intro", selecteurs)
        self.assertIn(".landing-vide", selecteurs)
        self.assertGreater(len(gris), 15)
        for selecteur, texte, fonds in gris:
            for fond in fonds:
                with self.subTest(selecteur=selecteur, fond=fond):
                    self.verifier(selecteur, texte, fond)

    def test_le_gris_doux_sur_le_fond_de_la_page_etait_a_4_4_avant_la_correction(self):
        """Le témoin : l'ancien --doux (#6b7280) sur --fond (#f3f4f6) fait 4,39:1, sous le seuil. Le contrôle ci-dessus le voit."""
        self.assertLess(contraste("#6b7280", "#f3f4f6"), SEUIL)

    def test_le_test_voit_un_contraste_qui_casse(self):
        """Le gris d'origine (#9ca3af) échouait sur blanc : le contrôle doit le voir."""
        self.assertLess(contraste("#9ca3af", "#ffffff"), SEUIL)
        self.assertGreaterEqual(contraste("#6b7280", "#ffffff"), SEUIL)


class TestFocusVisible(unittest.TestCase):
    def test_le_focus_au_clavier_se_voit_sur_tout_ce_qui_se_clique(self):
        generale = regle(STYLE, ":focus-visible")
        self.assertRegex(generale["outline"], r"^\d+px solid ")
        self.assertRegex(regle(PAGE, ".tc:focus-visible")["outline"], r"^\d+px solid ")   # `.tc` fait `all: unset` : sans règle à lui, rien ne se voit

    def test_la_bascule_suivre_peut_recevoir_le_focus_et_le_montre(self):
        """Un `display: none` sur la case la sortirait de l'ordre de Tab : elle est cachée à l'œil, pas au clavier."""
        self.assertNotEqual(regle(STYLE, ".bascule input").get("display"), "none")
        self.assertRegex(regle(STYLE, ".bascule input:focus-visible + span")["outline"], r"^\d+px solid ")

    def test_les_actions_d_une_ligne_se_montrent_au_clavier_comme_au_survol(self):
        self.assertEqual(regle(STYLE, ".item:hover .item-actions, .item:focus-within .item-actions")["opacity"], "1")


class TestMiseEnPage(unittest.TestCase):
    def test_la_video_prend_au_plus_36vh_sous_800_px_de_haut(self):
        m = re.search(r"@media \(max-height: 800px\) \{(.*?)\n\}", STYLE, re.S)
        self.assertIsNotNone(m)
        self.assertEqual(regle(m.group(1), ".video-cadre video")["max-height"], "36vh")

    def test_un_commentaire_long_se_replie_sur_huit_lignes(self):
        r = regle(STYLE, ".item-texte.replie")
        self.assertEqual(r["-webkit-line-clamp"], "8")
        self.assertEqual(r["overflow"], "hidden")


if __name__ == "__main__":
    unittest.main()
