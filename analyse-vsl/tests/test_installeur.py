"""membres/installer.sh sur un Mac qui n'est pas réglé comme celui de l'auteur : Rosetta, pas de Homebrew, un node trop
ancien, un claude de nvm, Chrome dans ~/Applications, une panne en route. Tous les outils sont de faux scripts qui écrivent dans
un journal : rien n'est installé, rien n'est téléchargé, aucun navigateur ne s'ouvre (voir tests/outils_shell.py).
"""
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

from tests.outils_shell import ICI, PATH_SYSTEME, AtelierJetable, executable, vivant

PHRASE_DE_PANNE = "L'installation s'est arrêtée. Relance la même commande : elle reprend où elle en était."
LIGNE_1 = '/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"'


def ligne_2(prefixe):
    return f"""echo 'eval "$({prefixe}/bin/brew shellenv)"' >> ~/.zprofile && eval "$({prefixe}/bin/brew shellenv)\""""


class Installation(AtelierJetable):
    def setUp(self):
        super().setUp()
        shutil.copy2(ICI / "installer.sh", self.app / "installer.sh")
        shutil.copy2(ICI / "requirements.txt", self.app / "requirements.txt")
        (self.app / "raccourci").mkdir()
        (self.app / "raccourci" / "creer_raccourci.py").write_text("# stub\n", encoding="utf-8")
        shutil.rmtree(self.app / ".venv")      # une installation neuve : le Python de l'app n'existe pas encore
        self.journal = self.racine / "journal.log"
        self.prefixe = self.racine / "brew"
        self.etat = self.racine / "etat"
        self.etat.mkdir()
        (self.etat / "node").write_text("22\n", encoding="utf-8")
        self.env.update({"JOURNAL": str(self.journal), "RACINE": str(self.racine), "ETAT": str(self.etat),
                         "FAUX_PREFIX": str(self.prefixe), "FAUX_MODELE_VENV": str(self.racine / "modele-venv"),
                         "FAUX_PYTHON_REEL": sys.executable,
                         "ANALYSE_VSL_APPLICATIONS": str(self.maison / "Applications")})
        # Le Mac de l'essai : une puce Apple, macOS 15, de la place, Chrome dans ~/Applications.
        (self.maison / "Applications" / "Google Chrome.app").mkdir(parents=True)
        executable(self.faux / "uname", '#!/bin/bash\ncase "$1" in -s) echo Darwin;; -m) echo "${FAUX_ARCH:-arm64}";; *) /usr/bin/uname "$@";; esac\n')
        executable(self.faux / "sysctl", '#!/bin/bash\necho "${FAUX_ROSETTA:-0}"\n')
        executable(self.faux / "sw_vers", "#!/bin/bash\necho 15.1\n")
        executable(self.faux / "df", '#!/bin/bash\necho "Filesystem 1G-blocks Used Available Capacity iused ifree %iused Mounted"\n'
                                     'echo "/dev/x 500 100 400 20% 1 1 1% /"\n')
        executable(self.faux / "ffmpeg", "#!/bin/bash\nexit 0\n")
        executable(self.faux / "yt-dlp", "#!/bin/bash\nexit 0\n")
        self.poser_node(self.faux / "node", "node")
        self.poser_brew()
        self.poser_modeles()
        self.poser_claude(self.maison / ".local" / "bin")

    # ---------------------------------------------------------------- les faux outils
    def poser_node(self, chemin, nom):
        """Un node qui annonce la version écrite dans etat/<nom>, ou 22."""
        executable(chemin, f'#!/bin/bash\n[ "$1" = -p ] && {{ cat "$ETAT/{nom}" 2>/dev/null || echo 22; exit 0; }}\nexit 0\n')

    def poser_claude(self, dossier):
        return executable(Path(dossier) / "claude", "#!/bin/bash\nexit 0\n")

    def poser_brew(self):
        """`brew install node` pose le node de Homebrew (version 22) ; `brew install python@3.14` pose son python."""
        executable(self.faux / "brew", f"""#!/bin/bash
echo "brew $* PATH=$PATH" >> "$JOURNAL"
case "$1" in
  --prefix) echo "$FAUX_PREFIX" ;;
  install)
    [ "${{FAUX_ECHEC:-}}" = "brew-$2" ] && exit 1
    case "$2" in
      node) mkdir -p "$FAUX_PREFIX/bin"; printf '#!/bin/bash\\n[ "$1" = -p ] && echo 22\\nexit 0\\n' > "$FAUX_PREFIX/bin/node"; chmod +x "$FAUX_PREFIX/bin/node" ;;
      python@3.14) mkdir -p "$FAUX_PREFIX/opt/python@3.14/bin"; cp "$FAUX_MODELE_VENV-python" "$FAUX_PREFIX/opt/python@3.14/bin/python3.14" ;;
    esac ;;
esac
exit 0
""")

    def poser_modeles(self):
        """python3.14 (qui sait `-m venv`) et le python du .venv : tous deux écrivent dans le journal ; seul `app.py` part pour
        de bon, avec le vrai Python de l'essai (le serveur est un vrai serveur). `FAUX_ECHEC=pip` fait échouer `-m pip`."""
        executable(self.racine / "modele-venv", """#!/bin/bash
echo "venv-python $*" >> "$JOURNAL"
case "$1" in
  app.py) echo "$PATH" > "$RACINE/path-du-serveur-analyse-vsl.txt"; exec "$FAUX_PYTHON_REEL" "$@" ;;
  -m) [ "${FAUX_ECHEC:-}" = pip ] && exit 1; exit 0 ;;
esac
exit 0
""")
        executable(self.racine / "modele-venv-python", """#!/bin/bash
echo "python3.14 $*" >> "$JOURNAL"
if [ "$1" = -m ] && [ "$2" = venv ]; then
  mkdir -p "$3/bin"
  cp "$FAUX_MODELE_VENV" "$3/bin/python3"
  chmod +x "$3/bin/python3"
fi
exit 0
""")

    def poser_python_de_brew(self):
        dossier = self.prefixe / "opt" / "python@3.14" / "bin"
        dossier.mkdir(parents=True)
        shutil.copy2(self.racine / "modele-venv-python", dossier / "python3.14")

    # ---------------------------------------------------------------- lancer
    def installer(self, env=None):
        return subprocess.run(["bash", str(self.app / "installer.sh")], capture_output=True, text=True, timeout=60,
                              env={**self.env, **(env or {})}, cwd=str(self.racine))

    def commandes(self):
        """Ce que les faux outils ont reçu, une ligne par appel (sans le PATH de brew)."""
        if not self.journal.exists():
            return []
        return [ligne.split(" PATH=")[0] for ligne in self.journal.read_text(encoding="utf-8").splitlines()]

    def installes(self):
        return [c for c in self.commandes() if c.startswith("brew install")]

    def outils_env(self):
        fichier = self.app / "data" / "outils.env"
        return fichier.read_text(encoding="utf-8").splitlines() if fichier.exists() else None


class TestInstallationComplete(Installation):
    def test_tout_est_la_rien_ne_s_installe_et_chaque_etape_dit_ou_elle_en_est(self):
        r = self.installer()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.installes(), ["brew install python@3.14"])
        for etape in ("1/6", "2/6", "3/6", "4/6", "5/6", "6/6"):
            self.assertIn(etape, r.stdout)
        self.assertIn("1,6 Go", r.stdout)
        self.assertIn("quelques minutes", r.stdout)
        self.assertNotIn(PHRASE_DE_PANNE, r.stderr)
        self.assertIn("C'est prêt", r.stdout)
        commandes = self.commandes()
        self.assertIn(f"python3.14 -m venv .venv", commandes)
        self.assertTrue(any(c.startswith("venv-python -m pip install") and "requirements.txt" in c for c in commandes))
        self.assertTrue(any(c.startswith("venv-python -c") for c in commandes))     # Whisper
        self.assertTrue(any("raccourci/creer_raccourci.py --sortie" in c for c in commandes))
        self.assertEqual(self.ouvertures(), [])

    def test_outils_env_dit_ou_sont_node_et_claude_la_version_nvm_la_plus_recente(self):
        (self.maison / ".local" / "bin" / "claude").unlink()
        base = self.maison / ".nvm" / "versions" / "node"
        for version in ("v18.20.4", "v22.10.0", "v22.9.0"):
            self.poser_claude(base / version / "bin")
        r = self.installer()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.outils_env(), [f"CLAUDE_DIR={base / 'v22.10.0' / 'bin'}", f"NODE_DIR={self.faux}"])

    def test_claude_du_path_est_pris_avant_les_dossiers_connus(self):
        self.poser_claude(self.faux)
        self.installer()
        self.assertEqual(self.outils_env()[0], f"CLAUDE_DIR={self.faux}")

    def test_l_ordre_de_recherche_de_claude_est_celui_de_pipeline(self):
        (self.maison / ".local" / "bin" / "claude").unlink()
        self.poser_claude(self.maison / ".claude" / "local")
        self.installer()
        self.assertEqual(self.outils_env()[0], f"CLAUDE_DIR={self.maison / '.claude' / 'local'}")

    def test_le_path_du_terminal_reste_en_tete(self):
        self.installer(env={"ANALYSE_VSL_DOSSIERS_OUTILS": "/nos/a:/nos/b"})
        lignes = [l for l in self.journal.read_text(encoding="utf-8").splitlines() if l.startswith("brew --prefix")]
        self.assertTrue(lignes)
        self.assertEqual(lignes[0].split(" PATH=")[1], f"{self.faux}:{PATH_SYSTEME}:/nos/a:/nos/b")

    def test_chrome_dans_applications_du_membre_est_accepte(self):
        r = self.installer()
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_chrome_dans_applications_est_accepte(self):
        shutil.rmtree(self.maison / "Applications" / "Google Chrome.app")
        (self.racine / "Applications" / "Google Chrome.app").mkdir(parents=True)
        r = self.installer(env={"ANALYSE_VSL_APPLICATIONS": f"{self.racine / 'Applications'}:{self.maison / 'Applications'}"})
        self.assertEqual(r.returncode, 0, r.stderr)


class TestNode(Installation):
    def test_node_trop_ancien_homebrew_installe_le_bon_et_outils_env_le_garde(self):
        """Un nvm en node 20 devant dans le PATH : on installe celui de Homebrew, et c'est son dossier que l'icône recevra."""
        (self.etat / "node").write_text("20\n", encoding="utf-8")
        r = self.installer()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("brew install node", self.installes())
        self.assertEqual(self.outils_env()[1], f"NODE_DIR={self.prefixe / 'bin'}")
        self.assertIn("trop ancien", r.stdout)

    def test_node_absent_homebrew_l_installe(self):
        (self.faux / "node").unlink()
        r = self.installer()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("brew install node", self.installes())
        self.assertEqual(self.outils_env()[1], f"NODE_DIR={self.prefixe / 'bin'}")

    def test_node_22_ou_plus_n_installe_rien(self):
        for version in ("22\n", "25\n"):
            (self.etat / "node").write_text(version, encoding="utf-8")
            self.journal.unlink(missing_ok=True)
            r = self.installer()
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertNotIn("brew install node", self.installes())
            self.assertEqual(self.outils_env()[1], f"NODE_DIR={self.faux}")

    def test_un_node_qui_reste_trop_ancien_apres_l_installation_est_dit(self):
        (self.etat / "node").write_text("20\n", encoding="utf-8")
        executable(self.faux / "brew", """#!/bin/bash
echo "brew $*" >> "$JOURNAL"
[ "$1" = --prefix ] && echo "$FAUX_PREFIX"
exit 0
""")
        r = self.installer()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("node n'est toujours pas en version 22", r.stderr)
        self.assertIn(PHRASE_DE_PANNE, r.stderr)


class TestMacQuiNEstPasCommeLeNotre(Installation):
    def test_rosetta_message_clair_et_rien_n_est_installe(self):
        r = self.installer(env={"FAUX_ROSETTA": "1", "FAUX_ARCH": "x86_64"})
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("Rosetta", r.stderr)
        self.assertIn("Ouvrir avec Rosetta", r.stderr)
        self.assertNotIn("M1 ou plus récente", r.stderr)
        self.assertIn(PHRASE_DE_PANNE, r.stderr)
        self.assertEqual(self.installes(), [])

    def test_un_mac_intel_est_dit(self):
        r = self.installer(env={"FAUX_ARCH": "x86_64"})
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("puce Apple", r.stderr)
        self.assertNotIn("Rosetta", r.stderr)
        self.assertEqual(self.installes(), [])

    def test_macos_trop_ancien(self):
        executable(self.faux / "sw_vers", "#!/bin/bash\necho 13.6\n")
        r = self.installer()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("macOS 14", r.stderr)

    def test_chrome_introuvable(self):
        shutil.rmtree(self.maison / "Applications" / "Google Chrome.app")
        r = self.installer()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("Il manque : Google Chrome", r.stderr)
        self.assertEqual(self.installes(), [])

    def test_claude_introuvable(self):
        (self.maison / ".local" / "bin" / "claude").unlink()
        r = self.installer()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("Il manque : Claude Code", r.stderr)
        self.assertIsNone(self.outils_env())

    def test_plusieurs_manques_sont_tous_listes_d_un_coup(self):
        shutil.rmtree(self.maison / "Applications" / "Google Chrome.app")
        (self.maison / ".local" / "bin" / "claude").unlink()
        r = self.installer()
        self.assertIn("Il manque : Google Chrome", r.stderr)
        self.assertIn("Il manque : Claude Code", r.stderr)

    def test_pas_assez_de_place(self):
        executable(self.faux / "df", '#!/bin/bash\necho header\necho "/dev/x 500 495 5 99% 1 1 1% /"\n')
        r = self.installer()
        self.assertIn("8 Go libres", r.stderr)


class TestHomebrewAbsent(Installation):
    def test_deux_lignes_a_copier_dans_le_terminal(self):
        (self.faux / "brew").unlink()
        r = self.installer()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("Il manque : Homebrew", r.stderr)
        self.assertIn("pas Claude Code", r.stderr)
        self.assertIn("application Terminal", r.stderr)
        lignes = [l.strip() for l in r.stderr.splitlines()]
        self.assertIn(LIGNE_1, lignes)
        self.assertIn(ligne_2("/opt/homebrew"), lignes)     # la ligne de PATH, pour une puce Apple
        self.assertIn(PHRASE_DE_PANNE, r.stderr)
        self.assertEqual(self.commandes(), [])

    def test_la_ligne_de_path_suit_l_architecture_du_mac(self):
        (self.faux / "brew").unlink()
        r = self.installer(env={"FAUX_ARCH": "x86_64"})
        lignes = [l.strip() for l in r.stderr.splitlines()]
        self.assertIn(ligne_2("/usr/local"), lignes)
        self.assertNotIn(ligne_2("/opt/homebrew"), lignes)

    def test_sous_rosetta_c_est_le_prefixe_d_une_puce_apple(self):
        (self.faux / "brew").unlink()
        r = self.installer(env={"FAUX_ARCH": "x86_64", "FAUX_ROSETTA": "1"})
        self.assertIn(ligne_2("/opt/homebrew"), [l.strip() for l in r.stderr.splitlines()])
        self.assertIn("Rosetta", r.stderr)

    def test_homebrew_present_n_affiche_pas_les_lignes(self):
        shutil.rmtree(self.maison / "Applications" / "Google Chrome.app")   # une autre panne
        r = self.installer()
        self.assertNotIn("Homebrew", r.stderr)
        self.assertNotIn(LIGNE_1, r.stderr)


class TestPanneEtReprise(Installation):
    def test_pip_qui_echoue_dit_la_phrase_et_sort_en_erreur(self):
        r = self.installer(env={"FAUX_ECHEC": "pip"})
        self.assertNotEqual(r.returncode, 0)
        self.assertIn(PHRASE_DE_PANNE, r.stderr)
        self.assertNotIn("C'est prêt", r.stdout)

    def test_brew_qui_echoue_dit_la_phrase_et_sort_en_erreur(self):
        r = self.installer(env={"FAUX_ECHEC": "brew-python@3.14"})
        self.assertNotEqual(r.returncode, 0)
        self.assertIn(PHRASE_DE_PANNE, r.stderr)
        self.assertNotIn("C'est prêt", r.stdout)

    def test_la_phrase_est_dite_une_seule_fois_et_en_dernier(self):
        r = self.installer(env={"FAUX_ECHEC": "pip"})
        self.assertEqual(r.stderr.count(PHRASE_DE_PANNE), 1)
        self.assertEqual(r.stderr.strip().splitlines()[-1], PHRASE_DE_PANNE)

    def test_relancer_reprend_la_ou_elle_en_etait(self):
        premiere = self.installer(env={"FAUX_ECHEC": "pip"})
        self.assertNotEqual(premiere.returncode, 0)
        self.assertEqual(self.installes(), ["brew install python@3.14"])
        self.assertTrue((self.app / ".venv" / "bin" / "python3").exists())
        self.journal.write_text("", encoding="utf-8")
        seconde = self.installer()
        self.assertEqual(seconde.returncode, 0, seconde.stderr)
        self.assertEqual(self.installes(), [])                       # Python de Homebrew : déjà là
        self.assertNotIn("python3.14 -m venv .venv", self.commandes())   # le .venv de la première fois est gardé
        self.assertIn("déjà prêt", seconde.stdout)
        self.assertIn("C'est prêt", seconde.stdout)

    def test_un_venv_abime_est_refait(self):
        self.installer()
        executable(self.app / ".venv" / "bin" / "python3", "#!/bin/bash\nexit 1\n")   # un Python qui ne démarre plus
        self.journal.write_text("", encoding="utf-8")
        r = self.installer()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("python3.14 -m venv .venv", self.commandes())

    def test_un_ctrl_c_dit_la_phrase_aussi(self):
        """Une interruption en route (ici, une commande qui reçoit le signal INT) passe par la même phrase."""
        executable(self.faux / "ffmpeg-absent", "")
        (self.faux / "ffmpeg").unlink()
        executable(self.faux / "brew", """#!/bin/bash
[ "$1" = --prefix ] && { echo "$FAUX_PREFIX"; exit 0; }
kill -INT $PPID
sleep 5
""")
        r = self.installer()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn(PHRASE_DE_PANNE, r.stderr)


class TestFinParLeRedemarrage(Installation):
    def test_une_app_qui_tourne_avec_l_ancien_code_est_remplacee_sans_navigateur(self):
        self.lancer()                                   # une app d'avant la mise à jour (.venv posé par l'essai, sans pip réel)
        ancien = self.pid_serveur()
        executable(self.app / ".venv/bin/python3", (self.racine / "modele-venv").read_text(encoding="utf-8"))
        with open(self.app / "swipe.py", "a", encoding="utf-8") as f:
            f.write("\n# la mise à jour\n")
        ouvertures = len(self.ouvertures())
        r = self.installer()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(self.attendre_arret(ancien))
        neuf = self.pid_serveur()
        self.assertNotEqual(neuf, ancien)
        self.assertEqual(self.version()["demarree"], self.version()["disque"])
        self.assertEqual(len(self.ouvertures()), ouvertures)     # rien ne s'est ouvert
        self.assertIn("redémarre", r.stdout)

    def test_une_app_qui_travaille_est_laissee_et_l_installation_finit_quand_meme(self):
        self.lancer()
        ancien = self.pid_serveur()
        executable(self.app / ".venv/bin/python3", (self.racine / "modele-venv").read_text(encoding="utf-8"))
        (self.app / "data" / "x").mkdir()
        (self.app / "data" / "x" / "meta.json").write_text(
            '{"id": "x", "etape": "transcription", "cree": "2026-11-26T10:00:00"}', encoding="utf-8")
        with open(self.app / "swipe.py", "a", encoding="utf-8") as f:
            f.write("\n# la mise à jour\n")
        r = self.installer()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(vivant(ancien))
        self.assertIn("analyse", r.stdout)
        self.assertIn("C'est prêt", r.stdout)

    def test_rien_ne_tourne_rien_ne_part(self):
        r = self.installer()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(self.repond())
        self.assertEqual(self.ouvertures(), [])

    def test_un_autre_programme_sur_le_port_ne_fait_pas_echouer_l_installation(self):
        autre = self.lancer_autre_programme()
        r = self.installer()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("un autre programme", r.stderr)
        self.assertIn("C'est prêt", r.stdout)
        self.assertTrue(vivant(autre.pid))
        self.assertNotIn(PHRASE_DE_PANNE, r.stderr)


class TestLeFichierLivre(unittest.TestCase):
    def test_syntaxe_valide_et_aucun_chemin_personnel(self):
        for nom in ("installer.sh", "lancer.sh"):
            fini = subprocess.run(["bash", "-n", str(ICI / nom)], capture_output=True, text=True, timeout=30)
            self.assertEqual(fini.returncode, 0, fini.stderr)
            self.assertNotRegex((ICI / nom).read_text(encoding="utf-8"), r"/Users/[A-Za-z]", nom)

    def test_aucun_texte_ne_demande_de_fermer_l_app(self):
        """Une app lancée par l'icône n'a pas de fenêtre à fermer : tout texte qui parle d'une mise à jour qui attend dit de
        double-cliquer à nouveau sur l'icône (lancer.sh redémarre alors l'app, si elle ne travaille plus)."""
        for chemin in (ICI / "lancer.sh", ICI / "installer.sh", ICI / "static" / "app.js"):
            texte = chemin.read_text(encoding="utf-8")
            for interdit in ("ferme-la", "rouvre-la", "relance-la avec l'icône"):
                self.assertNotIn(interdit, texte, f"{chemin.name} dit « {interdit} »")
            self.assertIn("double-clique à nouveau sur l'icône Analyse VSL", texte, chemin.name)


if __name__ == "__main__":
    unittest.main()
