#!/bin/bash
# Installe la commande /swiper-tunnel dans Claude Code. À lancer une fois, puis après une mise à jour si le README le demande :
#     bash installer.sh
# Il vérifie ton Mac, installe les outils qui manquent (Homebrew) et branche la commande sur ce dossier : après un `git pull`,
# la commande est à jour toute seule. Il ne touche ni à ton OS Copywriting, ni à tes tunnels.
# Chaque étape saute ce qui est déjà fait : si l'une s'arrête, relance la même commande.
set -eu
DOSSIER="$(cd "$(dirname "$0")" && pwd)"
SKILL="$DOSSIER/skill"

# Le PATH de ton Terminal reste en tête ; on lui ajoute celui de Homebrew.
PATH="$PATH:/opt/homebrew/bin:/opt/homebrew/sbin:/usr/local/bin:/usr/bin:/bin"
export PATH
APPLICATIONS="${SWIPER_TUNNEL_APPLICATIONS:-/Applications:$HOME/Applications}"
# Claude Code lit ses commandes dans ~/.claude/skills, sauf si CLAUDE_CONFIG_DIR dit autre chose.
CIBLE="${CLAUDE_CONFIG_DIR:-$HOME/.claude}/skills/swiper-tunnel"

panne() {
  if [ "$?" -ne 0 ]; then
    echo "L'installation s'est arrêtée. Relance la même commande : elle reprend où elle en était." >&2
  fi
}
trap panne EXIT

echo "1/3 Je vérifie ton Mac."
MANQUE=0
manque() { echo "   Il manque : $1" >&2; MANQUE=1; }
[ "$(uname -s)" = "Darwin" ] || manque "un Mac (cette commande ne marche que sur macOS)"
CHROME=0
IFS=: read -ra DOSSIERS_APPLICATIONS <<< "$APPLICATIONS"
for dossier in "${DOSSIERS_APPLICATIONS[@]}"; do
  [ -d "$dossier/Google Chrome.app" ] && CHROME=1
done
[ "$CHROME" = 1 ] || manque "Google Chrome, dans Applications (ou dans le dossier Applications de ton compte) : https://www.google.com/chrome/"
command -v python3 >/dev/null || manque "python3 (le Terminal te propose de l'installer avec les outils de développement : accepte)"
[ -f "$SKILL/SKILL.md" ] || manque "le fichier skill/SKILL.md (ce dossier est incomplet : refais un git pull)"
if [ "$MANQUE" = 1 ]; then
  echo "Installe ce qui manque, puis relance : bash installer.sh" >&2
  exit 1
fi

echo "2/3 J'installe les outils qui manquent (chacun peut prendre quelques minutes)."
node_ok() { [ -x "$1" ] && [ "$("$1" -p 'Number(process.versions.node.split(".")[0])' 2>/dev/null || echo 0)" -ge 22 ]; }
installer() {   # installer <commande> <formule Homebrew>
  if command -v "$1" >/dev/null; then
    echo "   $1 : déjà là."
  else
    command -v brew >/dev/null || { echo "   Il manque $1, et Homebrew n'est pas installé : https://brew.sh (puis relance : bash installer.sh)" >&2; exit 1; }
    echo "   J'installe $1…"
    brew install "$2"
  fi
}
installer yt-dlp yt-dlp
if node_ok "$(command -v node || true)"; then
  echo "   node : déjà là (version 22 ou plus)."
else
  command -v brew >/dev/null || { echo "   Il me faut node en version 22 ou plus, et Homebrew n'est pas installé : https://brew.sh (puis relance : bash installer.sh)" >&2; exit 1; }
  echo "   node est absent ou trop ancien (il en faut la version 22 ou plus, pour photographier les pages) : j'installe celui de Homebrew…"
  brew install node
  node_ok "$(command -v node || true)" || { echo "   node n'est toujours pas en version 22 ou plus : ouvre un nouveau Terminal, puis relance : bash installer.sh" >&2; exit 1; }
fi

echo "3/3 Je branche la commande sur Claude Code."
mkdir -p "$(dirname "$CIBLE")"
if [ -L "$CIBLE" ]; then
  ln -sfn "$SKILL" "$CIBLE"
  echo "   La commande pointe vers $SKILL."
elif [ -e "$CIBLE" ]; then
  echo "   $CIBLE existe déjà et ne vient pas de ce dossier : je ne l'écrase pas." >&2
  echo "   Renomme-le ou supprime-le si tu n'en as plus besoin, puis relance : bash installer.sh" >&2
  exit 1
else
  ln -s "$SKILL" "$CIBLE"
  echo "   La commande pointe vers $SKILL."
fi
echo
echo "C'est prêt. Ouvre Claude Code dans le dossier de ton OS Copywriting (ou relance-le s'il est déjà ouvert), puis tape /swiper-tunnel."
