"""De quoi essayer lancer.sh et installer.sh sans rien toucher du Mac : une copie jetable de l'app, de faux outils en tête
du PATH, un port libre choisi par le système (jamais 8777).

Règles de ces essais :
- le seul serveur que l'on arrête est un serveur de la copie jetable : on vérifie son dossier de travail (`ps` et `lsof`)
  avant de lui envoyer un signal, jamais un pid pris sur parole ;
- le navigateur, Homebrew, claude, node, sysctl… sont de faux scripts qui écrivent dans un journal ;
- `ANALYSE_VSL_DOSSIERS_OUTILS` vide : les dossiers de Homebrew du Mac qui lance l'essai ne s'ajoutent pas au PATH.
"""
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ICI = Path(__file__).resolve().parent.parent
PATH_SYSTEME = "/usr/bin:/bin:/usr/sbin:/sbin"   # curl, sed, ps, lsof, kill… (rien de Homebrew)
ATTENTE = 15   # secondes : au-delà, un serveur qui ne vient pas est un échec


def port_libre():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    assert port != 8777
    return port


def executable(chemin, texte):
    chemin = Path(chemin)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_text(texte, encoding="utf-8")
    chemin.chmod(0o755)
    return chemin


def sortie(commande, **kw):
    return subprocess.run(commande, capture_output=True, text=True, timeout=30, **kw).stdout


def ecoute(port):
    """Les pids qui écoutent sur ce port."""
    return [int(p) for p in sortie(["lsof", "-nP", f"-iTCP:{port}", "-sTCP:LISTEN", "-t"]).split()]


def dossier_de_travail(pid):
    for ligne in sortie(["lsof", "-a", "-p", str(pid), "-d", "cwd", "-Fn"]).splitlines():
        if ligne.startswith("n"):
            return Path(ligne[1:]).resolve()
    return None


def vivant(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    # un zombie (sorti, pas encore récolté par son parent) n'est plus un serveur
    return sortie(["ps", "-o", "stat=", "-p", str(pid)]).strip() not in ("", "Z")


class AtelierJetable(unittest.TestCase):
    """Une copie de l'app dans un dossier jetable (`self.app`), son port, de faux outils (`self.faux`) et l'environnement
    qui va avec (`self.env`)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.racine = Path(self.tmp.name).resolve()
        self.app = self.racine / "analyse-vsl"
        self.faux = self.racine / "faux"
        self.maison = self.racine / "maison"
        self.maison.mkdir()
        self.faux.mkdir()
        self.port = port_libre()
        self.processus = []     # les Popen lancés par l'essai
        self.pids = set()       # les pids de serveurs de la copie jetable
        self.addCleanup(self.tout_arreter)
        self.copier_l_app()
        self.env = {
            "PATH": f"{self.faux}:{PATH_SYSTEME}", "HOME": str(self.maison), "ANALYSE_VSL_PORT": str(self.port),
            "ANALYSE_VSL_DOSSIERS_OUTILS": "", "ANALYSE_VSL_ICONE": str(self.racine / "bureau"),
            "TMPDIR": str(self.racine) + "/",
        }
        # Le navigateur : il écrit ce qu'on lui demande d'ouvrir.
        executable(self.faux / "open", f'#!/bin/bash\necho "$*" >> "{self.racine}/open.log"\n')

    # ---------------------------------------------------------------- la copie jetable
    def copier_l_app(self):
        self.app.mkdir()
        for p in ICI.glob("*.py"):
            shutil.copy2(p, self.app / p.name)
        shutil.copytree(ICI / "static", self.app / "static")
        shutil.copy2(ICI / "lancer.sh", self.app / "lancer.sh")
        self.poser_python(self.app)

    def poser_python(self, app, extra=""):
        """`.venv/bin/python3` : le Python de l'essai, qui note le PATH qu'il reçoit (ce que verrait le vrai serveur)."""
        executable(app / ".venv/bin/python3",
                   f'#!/bin/bash\necho "$PATH" > "{app.parent}/path-du-serveur-{app.name}.txt"\n'
                   f'echo "${{ANALYSE_VSL_NODE-<absent>}}" > "{app.parent}/node-du-serveur-{app.name}.txt"\n{extra}'
                   f'exec "{sys.executable}" "$@"\n')

    def path_du_serveur(self, app=None):
        app = app or self.app
        return (app.parent / f"path-du-serveur-{app.name}.txt").read_text(encoding="utf-8").strip().split(":")

    def node_du_serveur(self, app=None):
        """La valeur d'ANALYSE_VSL_NODE que le serveur a reçue, ou « <absent> »."""
        app = app or self.app
        return (app.parent / f"node-du-serveur-{app.name}.txt").read_text(encoding="utf-8").strip()

    # ---------------------------------------------------------------- lancer
    def lancer(self, *arguments, env=None):
        return subprocess.run(["bash", str(self.app / "lancer.sh"), *arguments], capture_output=True, text=True,
                              timeout=60, env={**self.env, **(env or {})}, cwd=str(self.racine))

    def ouvertures(self):
        journal = self.racine / "open.log"
        return journal.read_text(encoding="utf-8").splitlines() if journal.exists() else []

    @property
    def adresse(self):
        return f"http://127.0.0.1:{self.port}/"

    # ---------------------------------------------------------------- ce que dit le serveur
    def requete(self, chemin, port=None):
        ouvreur = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            with ouvreur.open(f"http://127.0.0.1:{port or self.port}{chemin}", timeout=5) as r:
                return r.status, r.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            with e:
                return e.code, e.read().decode("utf-8")

    def version(self):
        code, corps = self.requete("/api/version")
        self.assertEqual(code, 200, corps)
        return json.loads(corps)

    def pid_serveur(self, app=None):
        """Le pid qui écoute sur le port, à condition d'être un serveur de la copie jetable ; il est noté pour le nettoyage."""
        pids = ecoute(self.port)
        self.assertEqual(len(pids), 1, f"écoutent sur {self.port} : {pids}")
        pid = pids[0]
        self.assertEqual(dossier_de_travail(pid), (app or self.app).resolve())
        self.pids.add(pid)
        return pid

    def pid_ecrit(self, app=None):
        fichier = (app or self.app) / "data" / "serveur.pid"
        return int(fichier.read_text(encoding="utf-8").strip()) if fichier.exists() else None

    def attendre(self, condition, delai=ATTENTE):
        fin = time.time() + delai
        while time.time() < fin:
            if condition():
                return True
            time.sleep(0.1)
        return condition()

    def attendre_arret(self, pid):
        return self.attendre(lambda: not vivant(pid))

    # ---------------------------------------------------------------- de quoi occuper le port
    def lancer_serveur_vieux(self, analyses=(), nom="vieux"):
        """Une app d'avant `/api/version` : sa page porte le titre, `/api/version` rend 404, `/api/analyses` rend la liste
        que le test écrit dans `vieux/analyses.json`. Son nom est app.py et son dossier de travail celui de l'app."""
        dossier = self.racine / nom
        dossier.mkdir()
        (dossier / "analyses.json").write_text(json.dumps(list(analyses)), encoding="utf-8")
        (dossier / "app.py").write_text('''
import http.server, pathlib, sys
port = int(sys.argv[sys.argv.index("--port") + 1])
liste = pathlib.Path(__file__).with_name("analyses.json")
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/":
            corps, code = b"<!doctype html><title>Analyse VSL</title>", 200
        elif self.path == "/api/analyses":
            corps, code = liste.read_bytes(), 200
        else:
            corps, code = b'{"erreur": "page introuvable"}', 404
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
        self.assertTrue(self.attendre(lambda: self.repond()), "le faux ancien serveur ne répond pas")
        return p, dossier / "analyses.json"

    def lancer_autre_programme(self):
        """Un programme qui n'est pas l'app : un serveur de fichiers, sur le port."""
        dossier = self.racine / "autre"
        dossier.mkdir()
        p = subprocess.Popen([sys.executable, "-m", "http.server", str(self.port), "--bind", "127.0.0.1"], cwd=dossier,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
        self.processus.append(p)
        self.pids.add(p.pid)
        self.assertTrue(self.attendre(lambda: self.repond()), "l'autre programme ne répond pas")
        return p

    def repond(self):
        try:
            self.requete("/")
            return True
        except (OSError, urllib.error.URLError):
            return False

    # ---------------------------------------------------------------- nettoyage
    def a_nous(self, pid):
        """Vrai quand le processus travaille dans le dossier jetable de cet essai : le seul que l'on se permet d'arrêter."""
        cwd = dossier_de_travail(pid)
        return cwd is not None and (cwd == self.racine or self.racine in cwd.parents)

    def tout_arreter(self):
        """Arrête ce que l'essai a lancé et ce qui écoute encore sur son port, s'il travaille dans le dossier jetable :
        jamais un autre processus, jamais le port 8777."""
        candidats = {pid for pid in {*self.pids, *(p.pid for p in self.processus), *ecoute(self.port)}
                     if vivant(pid) and self.a_nous(pid)}
        for pid in candidats:
            os.kill(pid, signal.SIGTERM)
        for pid in candidats:
            if not self.attendre(lambda pid=pid: not vivant(pid), 5) and vivant(pid) and self.a_nous(pid):
                os.kill(pid, signal.SIGKILL)
        for p in self.processus:
            try:
                p.wait(5)
            except subprocess.TimeoutExpired:
                pass
        assert not ecoute(self.port), f"un processus écoute encore sur {self.port}"   # un serveur oublié
