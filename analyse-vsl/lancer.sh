#!/bin/bash
# Lance l'app Analyse VSL si elle ne tourne pas déjà, puis l'ouvre dans Chrome.
# C'est ce que fait l'icône « Analyse VSL » du Bureau (fabriquée par raccourci/creer_raccourci.py).
# Depuis un terminal : bash lancer.sh
#
# Si l'app tourne avec un code plus ancien que celui du dossier (tu viens de la mettre à jour), elle est arrêtée puis
# relancée, à condition qu'elle ne soit pas en plein travail (analyse, rangement, capture, enregistrement, transcription) : sinon elle est
# ouverte telle quelle et le message le dit.
#
#   bash lancer.sh               lance l'app (ou la remplace) puis l'ouvre dans Chrome
#   bash lancer.sh --redemarrer  ne démarre rien et n'ouvre rien : remplace seulement une app qui tourne avec un ancien
#                                code (c'est la dernière étape de installer.sh)
set -u
DOSSIER="$(cd "$(dirname "$0")" && pwd)"
DOSSIER_REEL="$(cd "$DOSSIER" && pwd -P)"   # lsof donne le chemin réel, sans lien symbolique
PORT="${ANALYSE_VSL_PORT:-8777}"
ADRESSE="http://127.0.0.1:$PORT/"
SEULEMENT_REDEMARRER=0
[ "${1:-}" = "--redemarrer" ] && SEULEMENT_REDEMARRER=1
# Le Python installé par installer.sh, sinon celui de Homebrew.
PYTHON="$DOSSIER/.venv/bin/python3"
[ -x "$PYTHON" ] || PYTHON=/opt/homebrew/bin/python3

# Une app lancée depuis le Finder n'a pas le PATH du terminal. Le PATH reçu reste en tête (tes outils passent d'abord) ;
# on lui ajoute les dossiers que installer.sh a trouvés (data/outils.env : node, puis claude, qu'un nvm ou npm cache hors du
# Finder), puis ceux de Homebrew et de Claude Code. Le fichier est LU ligne à ligne, jamais exécuté : seules les clés
# NODE_DIR et CLAUDE_DIR comptent, et seulement avec le chemin absolu d'un dossier qui existe.
NODE_DIR=""
CLAUDE_DIR=""
if [ -f "$DOSSIER/data/outils.env" ]; then
  while IFS='=' read -r cle valeur || [ -n "$cle" ]; do
    valeur="${valeur%$'\r'}"
    case "$valeur" in /*) ;; *) continue ;; esac
    case "$valeur" in *:*) continue ;; esac
    [ -d "$valeur" ] || continue
    case "$cle" in
      NODE_DIR) NODE_DIR="$valeur" ;;
      CLAUDE_DIR) CLAUDE_DIR="$valeur" ;;
    esac
  done < "$DOSSIER/data/outils.env"
fi
# Un vieux node de nvm devant dans TON PATH cacherait celui de l'installeur (la capture des pages de vente veut node 22 ou
# plus) : on dit au serveur quel node prendre, seulement quand outils.env en désigne un qui existe.
[ -n "$NODE_DIR" ] && [ -f "$NODE_DIR/node" ] && [ -x "$NODE_DIR/node" ] && export ANALYSE_VSL_NODE="$NODE_DIR/node"
# (ANALYSE_VSL_DOSSIERS_OUTILS ne sert qu'aux essais : elle remplace la liste des dossiers du Mac.)
NOS_DOSSIERS="${ANALYSE_VSL_DOSSIERS_OUTILS-$HOME/.local/bin:/opt/homebrew/bin:/opt/homebrew/sbin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin}"
[ -n "$NODE_DIR" ] && PATH="$PATH:$NODE_DIR"
[ -n "$CLAUDE_DIR" ] && PATH="$PATH:$CLAUDE_DIR"
[ -n "$NOS_DOSSIERS" ] && PATH="$PATH:$NOS_DOSSIERS"
export PATH

CORPS="$(mktemp)"
trap 'rm -f "$CORPS"' EXIT

# Tous les appels à l'app vont à 127.0.0.1 : jamais par un proxy, même si ton environnement en déclare un (sinon la page
# n'est plus reconnue et le script refuse d'ouvrir l'app).
sonder() { curl --noproxy '*' -s "$@"; }
repond() { sonder -o /dev/null --max-time 2 "$ADRESSE"; }
page_analyse_vsl() { sonder --max-time 2 "$ADRESSE" 2>/dev/null | grep -q '<title>Analyse VSL</title>'; }
# Les pids qui écoutent sur le port, qu'ils répondent ou non.
ecoute_sur_le_port() { lsof -nP -iTCP:"$PORT" -sTCP:LISTEN -t 2>/dev/null; }

# Ce qui répond sur le port : ETAT = rien | nouveau (notre app, qui sait dire sa version) | ancien (notre app d'avant
# /api/version) | occupee (notre app : sa page répond, mais pas /api/version à temps) | muet (quelque chose écoute et ne
# répond pas) | autre (un autre programme). Pour « nouveau » : DEMARREE, DISQUE et OCCUPE (les mots de ce qu'elle fait).
#
# Pas de réponse à /api/version ne veut JAMAIS dire « rien ne tourne » : une app qui remet en forme une prise qu'on vient
# d'arrêter peut mettre plus de 2 secondes à répondre. Démarrer un second serveur par-dessus elle toucherait à ses données.
# « rien » n'est dit que si la page ne répond pas ET que personne n'écoute sur le port.
lire_serveur() {
  ETAT=rien DEMARREE="" DISQUE="" OCCUPE=""
  local code
  if code="$(sonder -o "$CORPS" -w '%{http_code}' --max-time 2 "${ADRESSE}api/version")"; then
    if [ "$code" = 200 ] && grep -q '"app" *: *"analyse-vsl"' "$CORPS"; then
      ETAT=nouveau
      DEMARREE="$(sed -n 's/.*"demarree" *: *"\([^"]*\)".*/\1/p' "$CORPS")"
      DISQUE="$(sed -n 's/.*"disque" *: *"\([^"]*\)".*/\1/p' "$CORPS")"
      OCCUPE="$(sed -n 's/.*"occupe" *: *\[\([^]]*\)\].*/\1/p' "$CORPS" | tr -d '" ')"
    elif page_analyse_vsl; then
      ETAT=ancien
    else
      ETAT=autre
    fi
  elif page_analyse_vsl; then
    ETAT=occupee
  elif [ -n "$(ecoute_sur_le_port)" ]; then
    ETAT=muet
  fi
}

# L'app d'avant /api/version ne dit pas ce qu'elle fait : on le lit dans sa liste d'analyses. Rend 0 seulement quand rien ne
# tourne ; une liste illisible compte comme « on ne sait pas », donc comme « elle travaille ».
ancien_au_repos() {
  sonder --max-time 5 "${ADRESSE}api/analyses" > "$CORPS" || return 1
  "$PYTHON" -c '
import json, sys
try:
    liste = json.load(open(sys.argv[1], encoding="utf-8"))
    occupe = any(m.get("etape") in ("attente", "telechargement", "transcription", "traduction")
                 or (m.get("landing") or {}).get("etape") == "capture"
                 or (m.get("swipe") or {}).get("etape") in ("pdf", "resume", "fiche")
                 for m in liste)
except Exception:
    sys.exit(2)
sys.exit(1 if occupe else 0)
' "$CORPS"
}

# Vrai seulement pour un programme dont la commande contient app.py ET qui travaille dans CE dossier : rien d'autre n'est
# jamais arrêté, quel que soit le pid qu'on nous donne.
est_notre_serveur() {
  local pid="$1" commande dossier
  case "$pid" in ''|*[!0-9]*) return 1 ;; esac
  commande="$(ps -o command= -p "$pid" 2>/dev/null)" || return 1
  case "$commande" in *app.py*) ;; *) return 1 ;; esac
  dossier="$(lsof -a -p "$pid" -d cwd -Fn 2>/dev/null | sed -n 's/^n//p' | head -1)"
  [ "$dossier" = "$DOSSIER_REEL" ]
}

# Le pid du serveur de CE dossier : celui de data/serveur.pid, sinon celui qui écoute sur le port, chacun vérifié.
pid_de_ce_dossier() {
  local pid
  while read -r pid; do
    est_notre_serveur "$pid" && { echo "$pid"; return 0; }
  done < <(cat "$DOSSIER/data/serveur.pid" 2>/dev/null; echo; ecoute_sur_le_port)
  return 1
}

# Arrête le serveur (TERM) et attend jusqu'à 5 secondes que le port se libère.
arreter_serveur() {
  kill -TERM "$1" 2>/dev/null
  for _ in $(seq 1 25); do
    repond || return 0
    sleep 0.2
  done
  return 1
}

lire_serveur
if [ "$ETAT" = autre ]; then
  echo "Le port $PORT est pris par un autre programme, pas par Analyse VSL. Ferme ce programme, ou lance l'app sur un autre port : ANALYSE_VSL_PORT=8778 bash lancer.sh" >&2
  exit 1
fi
if [ "$ETAT" = muet ]; then
  echo "Quelque chose écoute sur le port $PORT mais ne répond pas pour l'instant (l'app finit peut-être un travail ou de démarrer). Je ne lance rien de plus. Attends quelques secondes, puis double-clique à nouveau sur l'icône Analyse VSL." >&2
  exit 1
fi
if [ "$ETAT" = occupee ]; then
  # Notre app répond, mais elle est occupée : on ne sait pas si son code est à jour, et on ne la touche pas.
  echo "L'app est occupée et met du temps à répondre : je ne la redémarre pas. Si tu viens de la mettre à jour, double-clique à nouveau sur l'icône Analyse VSL quand elle aura fini : elle passera à la nouvelle version."
fi

# L'app qui répond tourne-t-elle avec un code plus ancien que celui du dossier ?
PERIMEE=0
TRAVAILLE=""
if [ "$ETAT" = nouveau ] && [ -n "$DEMARREE" ] && [ "$DEMARREE" != "$DISQUE" ]; then
  PERIMEE=1
  TRAVAILLE="${OCCUPE//,/, }"
elif [ "$ETAT" = ancien ]; then
  PERIMEE=1
  ancien_au_repos || TRAVAILLE="une analyse, un rangement, une capture ou un enregistrement"
fi

if [ "$PERIMEE" = 1 ] && [ -n "$TRAVAILLE" ]; then
  echo "Une mise à jour est prête, mais l'app travaille encore ($TRAVAILLE) : je ne la redémarre pas. Quand elle aura fini, double-clique à nouveau sur l'icône Analyse VSL : elle passera à la nouvelle version."
elif [ "$PERIMEE" = 1 ]; then
  PID="$(pid_de_ce_dossier)" || {
    echo "Une mise à jour est prête, mais je n'ai pas pu vérifier que le programme du port $PORT est bien l'Analyse VSL de ce dossier : je ne l'arrête pas. Ferme-le à la main (Moniteur d'activité), puis relance." >&2
    exit 1
  }
  echo "L'app tournait avec une ancienne version : je la redémarre."
  arreter_serveur "$PID" || {
    echo "L'ancienne version ne s'arrête pas. Ferme-la à la main (Moniteur d'activité, processus « Python » de ce dossier), puis relance." >&2
    exit 1
  }
  ETAT=rien
  REMPLACEE=1
fi

if [ "$ETAT" = rien ]; then
  # --redemarrer ne démarre une app que pour remplacer celle qu'il vient d'arrêter.
  if [ "$SEULEMENT_REDEMARRER" = 1 ] && [ "${REMPLACEE:-0}" != 1 ]; then
    exit 0
  fi
  cd "$DOSSIER" || exit 1
  mkdir -p data
  nohup "$PYTHON" app.py --port "$PORT" >> data/serveur.log 2>&1 < /dev/null &
  for _ in $(seq 1 40); do
    repond && break
    sleep 0.25
  done
  if ! repond; then
    echo "L'app ne répond pas après 10 secondes. Le journal : $DOSSIER/data/serveur.log" >&2
    exit 1
  fi
fi

[ "$SEULEMENT_REDEMARRER" = 1 ] && exit 0
open -a "Google Chrome" "$ADRESSE"
