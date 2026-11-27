#!/bin/bash
# Installe Analyse VSL sur ce Mac. À lancer une fois, puis après chaque mise à jour : bash installer.sh
# Il vérifie le Mac, installe les outils qui manquent (Homebrew), prépare un Python rien que pour l'app (.venv),
# télécharge Whisper (1,6 Go) et pose l'icône sur le Bureau. Il ne touche ni à tes analyses, ni à tes réglages.
# Chaque étape saute ce qui est déjà fait : si l'une s'arrête, relance la même commande.
set -eu
DOSSIER="$(cd "$(dirname "$0")" && pwd)"
cd "$DOSSIER"

# Le PATH de ton Terminal reste en tête (tes outils passent d'abord) ; on lui ajoute ceux de Homebrew et de Claude Code.
# (ANALYSE_VSL_DOSSIERS_OUTILS et ANALYSE_VSL_APPLICATIONS ne servent qu'aux essais : elles remplacent ces listes de dossiers.)
NOS_DOSSIERS="${ANALYSE_VSL_DOSSIERS_OUTILS-$HOME/.local/bin:/opt/homebrew/bin:/opt/homebrew/sbin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin}"
[ -n "$NOS_DOSSIERS" ] && PATH="$PATH:$NOS_DOSSIERS"
export PATH
APPLICATIONS="${ANALYSE_VSL_APPLICATIONS:-/Applications:$HOME/Applications}"

# Quoi qu'il arrive (une commande qui échoue, un Ctrl+C, un problème déjà expliqué plus haut), la dernière phrase est la même.
panne() {
  if [ "$?" -ne 0 ]; then
    echo "L'installation s'est arrêtée. Relance la même commande : elle reprend où elle en était." >&2
  fi
}
trap panne EXIT

# ---------------------------------------------------------------- les outils qu'on cherche

# claude : le PATH, puis ~/.local/bin et ~/.claude/local (là où Claude Code s'installe), puis nvm (la version la plus récente).
trouver_claude() {
  CLAUDE_BIN="$(command -v claude || true)"
  [ -n "$CLAUDE_BIN" ] && return 0
  local d
  for CLAUDE_BIN in "$HOME/.local/bin/claude" "$HOME/.claude/local/claude"; do
    [ -x "$CLAUDE_BIN" ] && return 0
  done
  while IFS= read -r d; do
    if [ -x "$d/claude" ]; then CLAUDE_BIN="$d/claude"; return 0; fi
  done < <(printf '%s\n' "$HOME"/.nvm/versions/node/*/bin | sort -rV)
  CLAUDE_BIN=""
  return 1
}

# node 22 ou plus (la capture des pages de vente a besoin de WebSocket, que node 20 n'a pas d'office) : celui du PATH, sinon
# celui de Homebrew. Un vieux node de nvm placé devant dans ton PATH ne doit pas cacher le bon.
node_ok() { [ -x "$1" ] && [ "$("$1" -p 'Number(process.versions.node.split(".")[0])' 2>/dev/null || echo 0)" -ge 22 ]; }
trouver_node() {
  NODE_BIN=""
  local candidat
  for candidat in "$(command -v node || true)" "$(brew --prefix)/bin/node"; do
    if node_ok "$candidat"; then NODE_BIN="$candidat"; return 0; fi
  done
  return 1
}

# ---------------------------------------------------------------- 1. le Mac

echo "1/6 Je vérifie ton Mac."
MANQUE=0
SANS_BREW=0
manque() { echo "   Il manque : $1" >&2; MANQUE=1; }
PUCE_APPLE=0
TRADUIT="$(sysctl -n sysctl.proc_translated 2>/dev/null || echo 0)"
if [ "$(uname -s)" != "Darwin" ]; then
  manque "un Mac (cette app ne marche que sur macOS)"
elif [ "$TRADUIT" = 1 ]; then
  PUCE_APPLE=1
  echo "   Ton Terminal tourne sous Rosetta : il se fait passer pour un Mac Intel alors que ton Mac a une puce Apple, et tout s'installerait de travers." >&2
  echo "   Ferme le Terminal, ouvre le Finder, Applications, Utilitaires, clic droit sur Terminal, « Lire les informations », décoche « Ouvrir avec Rosetta », puis rouvre le Terminal et relance : bash installer.sh" >&2
  MANQUE=1
elif [ "$(uname -m)" = "arm64" ]; then
  PUCE_APPLE=1
else
  manque "un Mac avec une puce Apple (M1 ou plus récente) : celui-ci a une puce Intel"
fi
[ "$(sw_vers -productVersion 2>/dev/null | cut -d. -f1)" -ge 14 ] 2>/dev/null || manque "macOS 14 ou plus récent"
CHROME=0
IFS=: read -ra DOSSIERS_APPLICATIONS <<< "$APPLICATIONS"
for dossier in "${DOSSIERS_APPLICATIONS[@]}"; do
  [ -d "$dossier/Google Chrome.app" ] && CHROME=1
done
[ "$CHROME" = 1 ] || manque "Google Chrome, dans Applications (ou dans le dossier Applications de ton compte) : https://www.google.com/chrome/"
command -v brew >/dev/null || { manque "Homebrew"; SANS_BREW=1; }
trouver_claude || manque "Claude Code, connecté à ton compte : https://code.claude.com/docs/fr/setup"
[ "$(df -g "$DOSSIER" | awk 'NR==2 {print $4}')" -ge 8 ] || manque "8 Go libres sur le disque"
if [ "$MANQUE" = 1 ]; then
  if [ "$SANS_BREW" = 1 ]; then
    PREFIXE=/usr/local
    [ "$PUCE_APPLE" = 1 ] && PREFIXE=/opt/homebrew
    echo "   Pour installer Homebrew, copie ces deux lignes dans le Terminal (l'application Terminal, pas Claude Code), l'une après l'autre :" >&2
    printf '     %s\n' '/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"' >&2
    printf '     %s\n' "echo 'eval \"\$($PREFIXE/bin/brew shellenv)\"' >> ~/.zprofile && eval \"\$($PREFIXE/bin/brew shellenv)\"" >&2
  fi
  echo "Installe ce qui manque, puis relance : bash installer.sh" >&2
  exit 1
fi

# ---------------------------------------------------------------- 2. les outils

echo "2/6 J'installe les outils qui manquent (chacun peut prendre quelques minutes)."
installer() {   # installer <commande> <formule Homebrew>
  if command -v "$1" >/dev/null; then
    echo "   $1 : déjà là."
  else
    echo "   J'installe $1…"
    brew install "$2"
  fi
}
installer ffmpeg ffmpeg
installer yt-dlp yt-dlp
if trouver_node; then
  echo "   node : déjà là (version 22 ou plus)."
else
  echo "   node est absent ou trop ancien (il en faut la version 22 ou plus, pour photographier les pages de vente) : j'installe celui de Homebrew…"
  brew install node
  trouver_node || { echo "   node n'est toujours pas en version 22 ou plus après l'installation : ouvre un nouveau Terminal, puis relance : bash installer.sh" >&2; exit 1; }
fi
PYTHON="$(brew --prefix)/opt/python@3.14/bin/python3.14"
if [ -x "$PYTHON" ]; then
  echo "   python 3.14 : déjà là."
else
  echo "   J'installe python 3.14…"
  brew install python@3.14
fi
# Où sont claude et node : l'icône du Bureau n'a pas le PATH de ton Terminal (un claude installé par nvm ou npm lui échappe),
# alors on le lui écrit ici. lancer.sh lit ce fichier, il ne l'exécute pas.
mkdir -p data
{ echo "CLAUDE_DIR=$(dirname "$CLAUDE_BIN")"; echo "NODE_DIR=$(dirname "$NODE_BIN")"; } > data/outils.env.tmp
mv data/outils.env.tmp data/outils.env

# ---------------------------------------------------------------- 3 à 5. Python, Whisper, l'icône

echo "3/6 Je prépare Python pour l'app (de 2 à 5 minutes la première fois)."
if [ -x .venv/bin/python3 ] && .venv/bin/python3 -c "" 2>/dev/null; then
  echo "   Le Python de l'app est déjà prêt."
else
  rm -rf .venv
  "$PYTHON" -m venv .venv
fi
echo "   J'installe ses paquets…"
.venv/bin/python3 -m pip install --quiet --disable-pip-version-check -r requirements.txt
echo "   Fait."

echo "4/6 Je télécharge Whisper, qui transcrit les vidéos sur ton Mac (1,6 Go la première fois : une barre avance ; si ça coupe, relance, le téléchargement reprend)."
.venv/bin/python3 -c "
import transcrire
from huggingface_hub import snapshot_download
snapshot_download(transcrire.MODELE)"

echo "5/6 Je pose l'icône."
.venv/bin/python3 raccourci/creer_raccourci.py --sortie "${ANALYSE_VSL_ICONE:-$HOME/Desktop}"

# ---------------------------------------------------------------- 6. l'app qui tourne déjà

echo "6/6 Je vérifie l'app, si elle tourne déjà."
# Même redémarrage que l'icône : une app qui tourne avec l'ancien code est remplacée si elle ne travaille pas ; rien ne
# démarre et aucune page ne s'ouvre. Si ça coince, l'installation, elle, est faite.
bash "$DOSSIER/lancer.sh" --redemarrer || echo "   L'app n'a pas pu être redémarrée (le message ci-dessus dit pourquoi). Quand elle ne travaille plus, double-clique à nouveau sur l'icône Analyse VSL : elle passera à la nouvelle version."
echo
echo "C'est prêt : double-clique sur l'icône « Analyse VSL » du Bureau."
