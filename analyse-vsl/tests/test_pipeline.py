"""Tests de l'appel à `claude -p` de pipeline.py (claude_json) et de la traduction qui passe par lui.

`subprocess.run` est remplacé : aucun vrai appel au modèle ici. `trouver_claude` l'est aussi : ces tests ne dépendent pas
du claude du Mac qui les lance (la recherche elle-même est dans tests/test_outils.py).
"""
import contextlib
import io
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import pipeline as P

SCHEMA = {"type": "object", "properties": {"a": {"type": "number"}}, "required": ["a"]}


def reponse(sortie=None, erreur=None, code=0, brut=None):
    """Ce que `claude -p --output-format json` écrit sur sa sortie standard."""
    if brut is None:
        enveloppe = {"is_error": bool(erreur), "result": erreur or "", "structured_output": sortie}
        brut = json.dumps(enveloppe)
    return SimpleNamespace(stdout=brut, stderr="", returncode=code)


def valeur_de(commande, option):
    return commande[commande.index(option) + 1]


def claude_trouve(test):
    patch = mock.patch("pipeline.trouver_claude", return_value="claude")
    patch.start()
    test.addCleanup(patch.stop)
    journal = contextlib.redirect_stderr(io.StringIO())   # le journal des échecs ne pollue pas la sortie des tests
    journal.__enter__()
    test.addCleanup(journal.__exit__, None, None, None)


class TestClaudeJson(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.travail = Path(self.tmp.name)
        claude_trouve(self)

    def test_rend_la_sortie_structuree_avec_les_bonnes_options(self):
        with mock.patch("pipeline.subprocess.run", return_value=reponse({"a": 1})) as run:
            sortie = P.claude_json("Règles du système.", "Données.", SCHEMA, self.travail,
                                   effort="medium", delai=600)
        self.assertEqual(sortie, {"a": 1})
        run.assert_called_once()
        commande, kw = run.call_args.args[0], run.call_args.kwargs
        self.assertEqual(commande[:2], ["claude", "-p"])
        self.assertEqual(valeur_de(commande, "--model"), P.MODELE_TRADUCTION)
        self.assertEqual(valeur_de(commande, "--effort"), "medium")
        self.assertEqual(valeur_de(commande, "--json-schema"), json.dumps(SCHEMA))
        self.assertEqual(valeur_de(commande, "--output-format"), "json")
        self.assertEqual(valeur_de(commande, "--max-turns"), "3")
        self.assertEqual(valeur_de(commande, "--setting-sources"), "")
        self.assertEqual(valeur_de(commande, "--tools"), "")
        self.assertEqual(valeur_de(commande, "--permission-mode"), "dontAsk")
        self.assertIn("--strict-mcp-config", commande)
        self.assertIn("--no-session-persistence", commande)
        self.assertEqual(Path(valeur_de(commande, "--system-prompt-file")).read_text(encoding="utf-8"),
                         "Règles du système.")
        self.assertEqual((kw["input"], kw["timeout"], kw["cwd"]), ("Données.", 600, self.travail))

    def test_valeurs_par_defaut_comme_la_traduction(self):
        with mock.patch("pipeline.subprocess.run", return_value=reponse({"a": 1})) as run:
            P.claude_json("s", "e", SCHEMA, self.travail)
        self.assertEqual(valeur_de(run.call_args.args[0], "--effort"), "low")
        self.assertEqual(run.call_args.kwargs["timeout"], 420)

    def test_deuxieme_essai_apres_un_delai_depasse(self):
        suite = [subprocess.TimeoutExpired("claude", 420), reponse({"a": 2})]
        with mock.patch("pipeline.subprocess.run", side_effect=suite) as run:
            self.assertEqual(P.claude_json("s", "e", SCHEMA, self.travail), {"a": 2})
        self.assertEqual(run.call_count, 2)

    def test_delai_depasse_deux_fois_message_francais(self):
        with mock.patch("pipeline.subprocess.run", side_effect=subprocess.TimeoutExpired("claude", 420)) as run:
            with self.assertRaises(RuntimeError) as c:
                P.claude_json("s", "e", SCHEMA, self.travail)
        self.assertEqual(run.call_count, 2)
        self.assertIn("a dépassé 420 s", str(c.exception))

    def test_erreur_du_modele_et_sortie_illisible(self):
        # Une erreur que l'app ne connaît pas : deux essais, une phrase générique (le texte brut est au journal).
        with mock.patch("pipeline.subprocess.run", return_value=reponse(erreur="boom")) as run:
            with self.assertRaises(RuntimeError) as c:
                P.claude_json("s", "e", SCHEMA, self.travail)
        self.assertEqual(run.call_count, 2)
        self.assertIn("journal", str(c.exception))
        with mock.patch("pipeline.subprocess.run", return_value=reponse(brut="pas du json")):
            with self.assertRaises(RuntimeError) as c:
                P.claude_json("s", "e", SCHEMA, self.travail)
        self.assertIn("illisible", str(c.exception))

    def test_un_seul_essai_si_demande(self):
        with mock.patch("pipeline.subprocess.run", side_effect=subprocess.TimeoutExpired("claude", 420)) as run:
            with self.assertRaises(RuntimeError):
                P.claude_json("s", "e", SCHEMA, self.travail, essais=1)
        self.assertEqual(run.call_count, 1)


class TestTraduireLot(unittest.TestCase):
    """La traduction garde son comportement : mêmes options, 2 essais, contrôle « incomplète »."""

    LOT = [{"id": "p1", "texte": "One in one."}, {"id": "p2", "texte": "Zero."}]

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.travail = Path(self.tmp.name)
        claude_trouve(self)

    def test_traduit_avec_les_options_d_origine(self):
        sortie = {"traductions": [{"id": "p1", "texte": " Une sur une. "}, {"id": "p2", "texte": "Zéro."}]}
        with mock.patch("pipeline.subprocess.run", return_value=reponse(sortie)) as run:
            trad = P.traduire_lot(self.LOT, "français", self.travail)
        self.assertEqual(trad, {"p1": "Une sur une.", "p2": "Zéro."})
        commande, kw = run.call_args.args[0], run.call_args.kwargs
        self.assertEqual(valeur_de(commande, "--effort"), "low")
        self.assertEqual(valeur_de(commande, "--json-schema"), json.dumps(P.SCHEMA_TRADUCTION))
        self.assertEqual(Path(valeur_de(commande, "--system-prompt-file")).read_text(encoding="utf-8"),
                         P.SYSTEME_TRADUCTION.format(cible="français"))
        self.assertEqual(kw["input"],
                         "Paragraphes à traduire :\n" + json.dumps(self.LOT, ensure_ascii=False))
        self.assertEqual((kw["timeout"], kw["cwd"]), (420, self.travail))

    def test_traduction_incomplete_deux_essais_puis_echec(self):
        incomplete = reponse({"traductions": [{"id": "p1", "texte": "Une sur une."}]})
        with mock.patch("pipeline.subprocess.run", return_value=incomplete) as run:
            with self.assertRaises(RuntimeError) as c:
                P.traduire_lot(self.LOT, "français", self.travail)
        self.assertEqual(run.call_count, 2)
        self.assertEqual(str(c.exception),
                         "la traduction a échoué : traduction incomplète (1 paragraphes manquants)")

    def test_traduction_complete_au_deuxieme_essai(self):
        bonne = reponse({"traductions": [{"id": "p1", "texte": "Une."}, {"id": "p2", "texte": "Zéro."}]})
        suite = [subprocess.TimeoutExpired("claude", 420), bonne]
        with mock.patch("pipeline.subprocess.run", side_effect=suite) as run:
            self.assertEqual(P.traduire_lot(self.LOT, "français", self.travail), {"p1": "Une.", "p2": "Zéro."})
        self.assertEqual(run.call_count, 2)

    def test_echec_du_modele_garde_le_prefixe(self):
        with mock.patch("pipeline.subprocess.run", return_value=reponse(erreur="boom")) as run:
            with self.assertRaises(RuntimeError) as c:
                P.traduire_lot(self.LOT, "français", self.travail)
        self.assertEqual(run.call_count, 2)  # 2 essais en tout, pas 2 x 2
        self.assertTrue(str(c.exception).startswith("la traduction a échoué : "))
        self.assertIn("journal", str(c.exception))

    def test_limite_atteinte_un_seul_essai_et_pas_de_prefixe(self):
        with mock.patch("pipeline.subprocess.run", return_value=reponse(erreur="Claude AI usage limit reached|1")) as run:
            with self.assertRaises(P.ErreurClaude) as c:
                P.traduire_lot(self.LOT, "français", self.travail)
        self.assertEqual(run.call_count, 1)
        self.assertTrue(str(c.exception).startswith("Ta limite d'utilisation de Claude"))


if __name__ == "__main__":
    unittest.main()
