"""lancer.sh : démarrer l'app, la remplacer quand son code a changé, ne jamais toucher à un autre programme, garder le PATH du
membre. De vrais serveurs, dans une copie jetable de l'app, sur un port libre (jamais 8777) ; le navigateur est un faux
(voir tests/outils_shell.py).
"""
import json
import os
import signal
import subprocess
import sys
import unittest
from pathlib import Path

from tests.outils_shell import AtelierJetable, ecoute, executable, vivant

EN_COURS = {"id": "x", "etape": "transcription", "titre": "", "cree": "2026-11-26T10:00:00"}


class TestDemarrage(AtelierJetable):
    def test_demarre_l_app_puis_l_ouvre(self):
        r = self.lancer()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.ouvertures(), [f"-a Google Chrome {self.adresse}"])
        v = self.version()
        self.assertEqual((v["app"], v["demarree"] == v["disque"], v["occupe"]), ("analyse-vsl", True, []))
        pid = self.pid_serveur()
        self.assertEqual(self.pid_ecrit(), pid)    # data/serveur.pid : le pid du serveur, pas celui de lancer.sh

    def test_meme_version_ne_redemarre_rien(self):
        self.lancer()
        pid = self.pid_serveur()
        r = self.lancer()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.pid_serveur(), pid)
        self.assertEqual(len(self.ouvertures()), 2)

    def test_arret_propre_retire_serveur_pid(self):
        self.lancer()
        pid = self.pid_serveur()
        os.kill(pid, signal.SIGTERM)
        self.assertTrue(self.attendre_arret(pid))
        self.assertIsNone(self.pid_ecrit())


class TestMiseAJour(AtelierJetable):
    def changer_le_code(self):
        with open(self.app / "swipe.py", "a", encoding="utf-8") as f:
            f.write("\n# une ligne de plus : l'empreinte change\n")

    def test_code_change_et_rien_ne_tourne_l_app_est_remplacee(self):
        self.lancer()
        ancien = self.pid_serveur()
        demarree = self.version()["demarree"]
        self.changer_le_code()
        self.assertNotEqual(self.version()["disque"], demarree)
        r = self.lancer()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(self.attendre_arret(ancien))
        neuf = self.pid_serveur()
        self.assertNotEqual(neuf, ancien)
        self.assertEqual(self.pid_ecrit(), neuf)
        v = self.version()
        self.assertEqual(v["demarree"], v["disque"])
        self.assertNotEqual(v["demarree"], demarree)
        self.assertEqual(len(self.ouvertures()), 2)

    def test_une_analyse_en_cours_l_app_est_ouverte_sans_redemarrer_et_le_dit(self):
        self.lancer()
        pid = self.pid_serveur()
        (self.app / "data" / "x").mkdir()
        (self.app / "data" / "x" / "meta.json").write_text(json.dumps(EN_COURS), encoding="utf-8")
        self.changer_le_code()
        self.assertEqual(self.version()["occupe"], ["analyse"])
        r = self.lancer()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.pid_serveur(), pid)
        self.assertTrue(vivant(pid))
        self.assertIn("analyse", r.stdout)
        self.assertIn("mise à jour", r.stdout)
        self.assertIn("double-clique à nouveau sur l'icône Analyse VSL : elle passera à la nouvelle version", r.stdout)
        self.assertNotIn("ferme-la", r.stdout)   # un membre ne peut pas « fermer » une app qui n'a pas de fenêtre
        self.assertEqual(len(self.ouvertures()), 2)
        # l'analyse finit : le lancement suivant remplace l'app
        (self.app / "data" / "x" / "meta.json").write_text(json.dumps({**EN_COURS, "etape": "pret"}), encoding="utf-8")
        self.lancer()
        self.assertTrue(self.attendre_arret(pid))
        self.assertNotEqual(self.pid_serveur(), pid)

    def test_un_serveur_sans_api_version_est_remplace_quand_rien_ne_tourne(self):
        vieux, _ = self.lancer_serveur_vieux()
        r = self.lancer()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(self.attendre_arret(vieux.pid))
        pid = self.pid_serveur()
        self.assertNotEqual(pid, vieux.pid)
        self.assertEqual(self.version()["app"], "analyse-vsl")
        self.assertEqual(len(self.ouvertures()), 1)

    def test_un_serveur_sans_api_version_qui_travaille_n_est_pas_touche(self):
        etats = (EN_COURS, {**EN_COURS, "etape": "attente"}, {**EN_COURS, "etape": "pret", "landing": {"etape": "capture"}},
                 {**EN_COURS, "etape": "pret", "swipe": {"etape": "fiche"}})
        for i, etat in enumerate(etats):
            with self.subTest(etat):
                vieux, liste = self.lancer_serveur_vieux([etat], nom=f"vieux{i}")
                r = self.lancer()
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertTrue(vivant(vieux.pid))
                self.assertIn("mise à jour", r.stdout)
                self.assertEqual(self.ouvertures()[-1], f"-a Google Chrome {self.adresse}")
                vieux.terminate()
                vieux.wait(5)
                self.assertTrue(self.attendre(lambda: not self.repond()))

    def test_un_serveur_sans_api_version_dont_la_liste_est_illisible_n_est_pas_touche(self):
        vieux, liste = self.lancer_serveur_vieux()
        liste.write_text("pas du json", encoding="utf-8")
        r = self.lancer()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(vivant(vieux.pid))
        self.assertEqual(len(self.ouvertures()), 1)

    def test_un_serveur_sans_api_version_au_repos_avec_des_analyses_finies_est_remplace(self):
        vieux, _ = self.lancer_serveur_vieux([{**EN_COURS, "etape": "pret"}, {**EN_COURS, "etape": "erreur"}])
        self.lancer()
        self.assertTrue(self.attendre_arret(vieux.pid))


class TestAutreProgramme(AtelierJetable):
    def test_un_autre_programme_sur_le_port_pas_de_navigateur_et_rien_n_est_tue(self):
        autre = self.lancer_autre_programme()
        r = self.lancer()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn(f"port {self.port}", r.stderr)
        self.assertIn("un autre programme", r.stderr)
        self.assertEqual(self.ouvertures(), [])
        self.assertTrue(vivant(autre.pid))
        self.assertEqual(autre.poll(), None)

    def test_un_pid_qui_n_est_pas_l_app_n_est_jamais_tue(self):
        """serveur.pid pointe sur un autre processus : il reste en vie. Le serveur est quand même remplacé, par le pid
        que l'on retrouve sur le port, vérifié à son tour."""
        self.lancer()
        reel = self.pid_serveur()
        dormeur = subprocess.Popen(["sleep", "120"], cwd=self.racine)
        self.processus.append(dormeur)
        (self.app / "data" / "serveur.pid").write_text(f"{dormeur.pid}\n", encoding="utf-8")
        with open(self.app / "swipe.py", "a", encoding="utf-8") as f:
            f.write("\n# changé\n")
        r = self.lancer()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(self.attendre_arret(reel))
        self.assertTrue(vivant(dormeur.pid), "le processus de serveur.pid a été tué alors que ce n'était pas l'app")

    def test_un_serveur_d_un_autre_dossier_n_est_pas_tue(self):
        """Une app qui tourne depuis un autre dossier et dont le code a changé : on refuse de l'arrêter, on le dit."""
        autre = self.racine / "app-b"
        autre.mkdir()
        for p in self.app.glob("*.py"):
            (autre / p.name).write_bytes(p.read_bytes())
        (autre / "static").symlink_to(self.app / "static")
        self.poser_python(autre)
        b = subprocess.Popen([str(autre / ".venv/bin/python3"), "app.py", "--port", str(self.port)], cwd=autre,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, env=self.env)
        self.processus.append(b)
        self.assertTrue(self.attendre(self.repond))
        with open(autre / "swipe.py", "a", encoding="utf-8") as f:
            f.write("\n# changé après le démarrage\n")
        self.assertNotEqual(self.version()["demarree"], self.version()["disque"])
        r = self.lancer()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("Analyse VSL de ce dossier", r.stderr)
        self.assertTrue(vivant(b.pid))
        self.assertEqual(self.ouvertures(), [])


class TestSeulementRedemarrer(AtelierJetable):
    """`lancer.sh --redemarrer` : la fin de installer.sh. Ne démarre rien et n'ouvre rien ; remplace seulement l'app qui
    tourne avec un ancien code."""

    def test_rien_ne_tourne_rien_ne_part(self):
        r = self.lancer("--redemarrer")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(self.repond())
        self.assertEqual(self.ouvertures(), [])

    def test_une_app_a_jour_est_laissee_et_rien_n_est_ouvert(self):
        self.lancer()
        pid = self.pid_serveur()
        r = self.lancer("--redemarrer")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.pid_serveur(), pid)
        self.assertEqual(len(self.ouvertures()), 1)

    def test_une_app_perimee_est_remplacee_sans_navigateur(self):
        self.lancer()
        ancien = self.pid_serveur()
        with open(self.app / "swipe.py", "a", encoding="utf-8") as f:
            f.write("\n# changé\n")
        r = self.lancer("--redemarrer")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(self.attendre_arret(ancien))
        self.assertNotEqual(self.pid_serveur(), ancien)
        self.assertEqual(len(self.ouvertures()), 1)

    def test_une_app_perimee_qui_travaille_est_laissee_et_le_dit(self):
        self.lancer()
        pid = self.pid_serveur()
        (self.app / "data" / "x").mkdir()
        (self.app / "data" / "x" / "meta.json").write_text(json.dumps(EN_COURS), encoding="utf-8")
        with open(self.app / "swipe.py", "a", encoding="utf-8") as f:
            f.write("\n# changé\n")
        r = self.lancer("--redemarrer")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.pid_serveur(), pid)
        self.assertIn("analyse", r.stdout)

    def test_un_autre_programme_sur_le_port_est_dit_aussi(self):
        self.lancer_autre_programme()
        r = self.lancer("--redemarrer")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("un autre programme", r.stderr)


class TestPath(AtelierJetable):
    """Le PATH du membre reste en tête ; les dossiers de l'installeur et les nôtres s'ajoutent à la fin."""

    def dossiers(self, **lignes):
        (self.app / "data").mkdir(exist_ok=True)
        (self.app / "data" / "outils.env").write_text("\n".join(f"{c}={v}" for c, v in lignes.items()) + "\n",
                                                      encoding="utf-8")

    def test_le_path_du_membre_d_abord_puis_node_puis_claude_puis_les_notres(self):
        node, claude = self.racine / "node22" / "bin", self.racine / "nvm" / "bin"
        node.mkdir(parents=True)
        claude.mkdir(parents=True)
        self.dossiers(CLAUDE_DIR=claude, NODE_DIR=node)    # l'ordre du fichier ne compte pas
        r = self.lancer(env={"ANALYSE_VSL_DOSSIERS_OUTILS": "/nos/a:/nos/b"})
        self.assertEqual(r.returncode, 0, r.stderr)
        chemin = self.path_du_serveur()
        self.assertEqual(chemin[0], str(self.faux))   # le faux outil du membre passe avant tout
        attendu = [str(self.faux), *"/usr/bin:/bin:/usr/sbin:/sbin".split(":"), str(node), str(claude), "/nos/a", "/nos/b"]
        self.assertEqual(chemin, attendu)

    def test_sans_fichier_outils_env_le_path_est_celui_du_membre_et_les_notres(self):
        self.lancer(env={"ANALYSE_VSL_DOSSIERS_OUTILS": "/nos/a:/nos/b"})
        self.assertEqual(self.path_du_serveur(), [str(self.faux), "/usr/bin", "/bin", "/usr/sbin", "/sbin", "/nos/a", "/nos/b"])

    def test_les_dossiers_par_defaut_sont_ajoutes_a_la_fin(self):
        env = dict(self.env)
        env.pop("ANALYSE_VSL_DOSSIERS_OUTILS")
        r = subprocess.run(["bash", str(self.app / "lancer.sh")], capture_output=True, text=True, timeout=60, env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        chemin = self.path_du_serveur()
        self.assertEqual(chemin[0], str(self.faux))
        for dossier in (f"{self.maison}/.local/bin", "/opt/homebrew/bin", "/usr/local/bin"):
            self.assertIn(dossier, chemin)
        self.assertGreater(chemin.index("/opt/homebrew/bin"), chemin.index("/sbin"))

    def test_les_lignes_douteuses_sont_ignorees_et_le_fichier_n_est_jamais_execute(self):
        bon = self.racine / "bon" / "bin"
        bon.mkdir(parents=True)
        piege = self.racine / "piege.txt"
        (self.app / "data").mkdir()
        (self.app / "data" / "outils.env").write_text("\n".join([
            f"CLAUDE_DIR=$(touch {piege})",          # pas un chemin absolu
            f"NODE_DIR={self.racine}/bon/bin; touch {piege}",   # pas un dossier qui existe
            f"touch {piege}",
            "PATH=/pirate/bin",                      # une autre clé
            "NODE_DIR=relatif/bin",
            f"CLAUDE_DIR={bon}:/pirate/sbin",        # deux dossiers collés : refusé
            f"HOME={self.racine}/ailleurs",
            f"NODE_DIR={self.racine}/nexiste/pas",
            f"CLAUDE_DIR={bon}\r",                   # une fin de ligne Windows reste acceptée
        ]), encoding="utf-8")
        r = self.lancer()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(piege.exists(), "le fichier outils.env a été exécuté")
        chemin = self.path_du_serveur()
        self.assertNotIn("/pirate/bin", chemin)
        self.assertNotIn("/pirate/sbin", chemin)
        self.assertEqual(chemin, [str(self.faux), "/usr/bin", "/bin", "/usr/sbin", "/sbin", str(bon)])

    def test_la_derniere_ligne_sans_retour_a_la_ligne_est_lue(self):
        bon = self.racine / "bon" / "bin"
        bon.mkdir(parents=True)
        (self.app / "data").mkdir()
        (self.app / "data" / "outils.env").write_text(f"CLAUDE_DIR={bon}", encoding="utf-8")
        self.lancer()
        self.assertEqual(self.path_du_serveur()[-1], str(bon))


class TestNodeDuLanceur(AtelierJetable):
    """Un vieux node de nvm devant dans le PATH du Terminal cacherait le node que l'installeur a posé : lancer.sh dit au serveur
    lequel prendre (ANALYSE_VSL_NODE), seulement quand data/outils.env en désigne un qui existe."""

    def outils(self, texte):
        (self.app / "data").mkdir(exist_ok=True)
        (self.app / "data" / "outils.env").write_text(texte, encoding="utf-8")

    def faux_node(self, dossier, executable_=True):
        chemin = Path(dossier) / "node"
        chemin.parent.mkdir(parents=True, exist_ok=True)
        chemin.write_text("#!/bin/bash\nexit 0\n", encoding="utf-8")
        chemin.chmod(0o755 if executable_ else 0o644)
        return chemin

    def test_le_node_de_outils_env_est_donne_au_serveur(self):
        bon = self.faux_node(self.racine / "node22" / "bin")
        self.outils(f"CLAUDE_DIR={self.racine}\nNODE_DIR={bon.parent}\n")
        r = self.lancer()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.node_du_serveur(), str(bon))

    def test_elle_est_donnee_aussi_au_serveur_relance_par_redemarrer(self):
        self.lancer()
        bon = self.faux_node(self.racine / "node22" / "bin")
        self.outils(f"NODE_DIR={bon.parent}\n")
        with open(self.app / "swipe.py", "a", encoding="utf-8") as f:
            f.write("\n# changé\n")
        r = self.lancer("--redemarrer")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.node_du_serveur(), str(bon))

    def test_pas_de_fichier_outils_env_pas_de_variable(self):
        self.lancer()
        self.assertEqual(self.node_du_serveur(), "<absent>")

    def test_un_dossier_absent_un_dossier_sans_node_ou_un_node_non_executable_pas_de_variable(self):
        sans_node = self.racine / "sans-node"
        sans_node.mkdir()
        non_exec = self.faux_node(self.racine / "non-exec", executable_=False)
        for texte in (f"NODE_DIR={self.racine}/nexiste/pas\n", f"NODE_DIR={sans_node}\n", f"NODE_DIR={non_exec.parent}\n",
                      "NODE_DIR=relatif/bin\n", f"CLAUDE_DIR={sans_node}\n"):
            with self.subTest(texte):
                self.outils(texte)
                self.lancer()
                self.assertEqual(self.node_du_serveur(), "<absent>")
                os.kill(self.pid_serveur(), signal.SIGTERM)
                self.assertTrue(self.attendre(lambda: not self.repond()))

    def test_la_valeur_n_est_jamais_celle_d_une_ligne_douteuse(self):
        bon = self.faux_node(self.racine / "node22" / "bin")
        piege = self.racine / "piege.txt"
        self.outils(f"NODE_DIR=$(touch {piege})\nNODE_DIR={bon.parent}:/pirate\nNODE_DIR={bon.parent}\r\n")
        self.lancer()
        self.assertFalse(piege.exists())
        self.assertEqual(self.node_du_serveur(), str(bon))


class TestLiensSymboliques(AtelierJetable):
    def test_un_dossier_atteint_par_un_lien_symbolique_est_reconnu(self):
        """lsof donne le chemin réel : la comparaison doit se faire sur le chemin réel (sur macOS, /tmp et /var sont des liens)."""
        lien = self.racine / "lien"
        lien.symlink_to(self.app)
        self.lancer()
        ancien = self.pid_serveur()
        with open(self.app / "swipe.py", "a", encoding="utf-8") as f:
            f.write("\n# changé\n")
        r = subprocess.run(["bash", str(lien / "lancer.sh")], capture_output=True, text=True, timeout=60, env=self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(self.attendre_arret(ancien))


class TestServeurQuiTarde(AtelierJetable):
    """Une app qui répond à la page mais met plus de 2 s à répondre à `/api/version` (par exemple pendant qu'elle remet en
    forme une prise qu'on vient d'arrêter) est une app qui TOURNE. Un second `app.py` par-dessus toucherait à ses données :
    lancer.sh ne doit jamais démarrer quoi que ce soit tant que quelque chose écoute sur le port."""

    def lancer_serveur_lent(self, delai=3):
        """Une app dont la page répond vite et dont `/api/version` répond (juste) après `delai` secondes."""
        dossier = self.racine / "lent"
        dossier.mkdir()
        (dossier / "app.py").write_text(f'''
import http.server, json, sys, time
port = int(sys.argv[sys.argv.index("--port") + 1])
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/api/version":
            time.sleep({delai})
            corps, code = json.dumps({{"app": "analyse-vsl", "demarree": "a", "disque": "a", "occupe": []}}).encode(), 200
        elif self.path == "/":
            corps, code = b"<!doctype html><title>Analyse VSL</title>", 200
        else:
            corps, code = b"{{}}", 404
        self.send_response(code)
        self.send_header("Content-Length", str(len(corps)))
        self.end_headers()
        self.wfile.write(corps)
    def log_message(self, *a):
        pass
http.server.ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()
''', encoding="utf-8")
        p = subprocess.Popen([sys.executable, str(dossier / "app.py"), "--port", str(self.port)], cwd=self.app,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
        self.processus.append(p)
        self.pids.add(p.pid)
        self.assertTrue(self.attendre(lambda: self.repond()), "le faux serveur lent ne répond pas")
        return p

    def lancer_serveur_muet(self):
        """Un programme qui écoute sur le port sans jamais répondre : une app qui finit de démarrer, ou bloquée."""
        p = subprocess.Popen([sys.executable, "-c", "import socket, sys, time; s = socket.socket(); "
                              "s.bind(('127.0.0.1', int(sys.argv[1]))); s.listen(); time.sleep(120)", str(self.port)],
                             cwd=self.app, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
        self.processus.append(p)
        self.pids.add(p.pid)
        self.assertTrue(self.attendre(lambda: ecoute(self.port)), "le faux serveur muet n'écoute pas")
        return p

    def second_serveur_lance(self):
        """Vrai quand lancer.sh a démarré un serveur : le Python de l'essai note le PATH qu'il reçoit, à chaque démarrage."""
        return (self.racine / "path-du-serveur-analyse-vsl.txt").exists() or (self.app / "data" / "serveur.log").exists()

    def test_une_route_version_qui_tarde_ne_fait_pas_lancer_un_second_serveur(self):
        lent = self.lancer_serveur_lent(3)
        r = self.lancer()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(self.second_serveur_lance(), "lancer.sh a démarré un second serveur par-dessus l'app qui tourne")
        self.assertEqual(ecoute(self.port), [lent.pid])
        self.assertTrue(vivant(lent.pid))
        self.assertEqual(self.ouvertures(), [f"-a Google Chrome {self.adresse}"])   # l'app est ouverte telle quelle
        self.assertIn("occupée", r.stdout)

    def test_pareil_pour_redemarrer_qui_ne_touche_a_rien(self):
        lent = self.lancer_serveur_lent(3)
        r = self.lancer("--redemarrer")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(self.second_serveur_lance())
        self.assertEqual(ecoute(self.port), [lent.pid])
        self.assertTrue(vivant(lent.pid))
        self.assertEqual(self.ouvertures(), [])
        self.assertIn("double-clique à nouveau sur l'icône Analyse VSL", r.stdout)

    def test_un_programme_qui_ecoute_sans_repondre_n_est_pas_remplace_par_un_second_serveur(self):
        muet = self.lancer_serveur_muet()
        r = self.lancer()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn(f"port {self.port}", r.stderr)
        self.assertFalse(self.second_serveur_lance())
        self.assertTrue(vivant(muet.pid))
        self.assertEqual(self.ouvertures(), [])

    def test_une_app_qui_ne_tourne_pas_est_toujours_demarree(self):
        """Le contraire : rien n'écoute, c'est bien « rien » (connexion refusée), et l'app démarre."""
        r = self.lancer()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(self.second_serveur_lance())
        self.assertEqual(self.version()["app"], "analyse-vsl")


class TestProxy(AtelierJetable):
    """Un proxy dans l'environnement du membre (réglage d'entreprise, VPN) ne doit pas détourner les appels à 127.0.0.1 : sinon la
    page n'est plus reconnue et lancer.sh refuse d'ouvrir l'app."""

    PROXY = {"http_proxy": "http://127.0.0.1:9", "HTTP_PROXY": "http://127.0.0.1:9", "all_proxy": "http://127.0.0.1:9"}

    def test_l_app_demarre_et_se_reconnait_avec_un_proxy_qui_ne_repond_pas(self):
        r = self.lancer(env=self.PROXY)
        self.assertEqual(r.returncode, 0, r.stderr)
        pid = self.pid_serveur()
        r = self.lancer(env=self.PROXY)    # la seconde fois, lire_serveur doit reconnaître NOTRE app
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.pid_serveur(), pid)
        self.assertEqual(len(self.ouvertures()), 2)

    def test_une_mise_a_jour_se_fait_aussi_avec_un_proxy(self):
        self.lancer(env=self.PROXY)
        ancien = self.pid_serveur()
        with open(self.app / "swipe.py", "a", encoding="utf-8") as f:
            f.write("\n# changé\n")
        r = self.lancer(env=self.PROXY)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(self.attendre_arret(ancien))
        self.assertNotEqual(self.pid_serveur(), ancien)

    def test_un_ancien_serveur_se_reconnait_avec_un_proxy(self):
        vieux, _ = self.lancer_serveur_vieux()
        r = self.lancer(env=self.PROXY)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(self.attendre_arret(vieux.pid))


if __name__ == "__main__":
    unittest.main()
