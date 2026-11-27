"""La landing d'une analyse : la page de vente entière, photographiée pour être annotée comme le transcript.

`capturer_landing.mjs` (Chrome sans fenêtre) écrit data/<analyse>/landing/ : 1.jpg, 2.jpg… et landing.json (la place
de chaque ligne de texte, pour la surligner). L'état de la capture est dans meta.json, clé `landing` :
{etape: capture | pret | erreur, detail, url, pages, tronquee}.

Les annotations vivent dans notes.json avec les autres : une cellule « lt12:o » est la ligne de texte 12 de la landing,
une ancre « lp3 » est le haut de sa page 3 (voir static/document.js). Refaire la capture changerait ces numéros : elle est
refusée dès qu'une annotation existe.
"""
import os
import re
import shutil
import signal
import subprocess
import threading
from pathlib import Path
from urllib.parse import urlparse

import pipeline as P

DELAI = 180              # le script s'arrête seul à 150 s ; au-delà, lui et son Chrome sont tués
VERROU = threading.Semaphore(1)   # un seul Chrome de capture à la fois
_EN_COURS, _VERROU_LISTE = set(), threading.Lock()

# Sur ces sites, le lien est celui d'une vidéo, pas d'une page de vente.
PLATEFORMES = ("youtube.com", "youtu.be", "x.com", "twitter.com", "vimeo.com", "facebook.com", "fb.watch", "instagram.com",
               "tiktok.com", "linkedin.com", "loom.com", "dailymotion.com", "drive.google.com", "wistia.com", "vidalytics.com")
DEJA_ANNOTEE = "Tu as déjà annoté cette landing : refaire la capture décalerait tes annotations. Efface-les d'abord."
MOTS_MAX = 6000          # ce que le résumé lit du texte de la page ; au-delà, il est coupé
ECART_DE_PARAGRAPHE = 1.5   # un bloc nouveau commence quand deux lignes sont plus loin que 1,5 fois leur hauteur


class Refus(Exception):
    """Une capture qui ne peut pas partir ; le message est montré tel quel."""


def est_une_page(url):
    u = urlparse(url)
    hote = (u.hostname or "").lower()
    if re.search(r"\.(mp4|mov|webm|m3u8|mp3)$", u.path, re.I):
        return False
    return not any(hote == p or hote.endswith("." + p) for p in PLATEFORMES)


def lire(ident):
    return P.lire_json(P.dossier(ident) / "landing" / "landing.json")


def annotee(ident):
    notes = P.lire_notes(ident)
    return any(str(s.get("cellule", "")).startswith("lt") for s in notes.get("surlignages", [])) \
        or any(str(o.get("ancre", "")).startswith(("lp", "lt")) for o in notes.get("objets", []))


# ---------------------------------------------------------------- le texte de la page et les annotations

def _nombre(v, defaut=0):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else defaut


def _position(v):
    """Une position dans un texte (début ou fin d'un surlignage, en unités UTF-16) : un entier, jamais négatif. Ce qui n'est
    pas un nombre fini (un texte, du vide, NaN, l'infini) vaut 0 : une annotation abîmée ne fait pas échouer le reste."""
    try:
        return max(int(_nombre(v)), 0)
    except (ValueError, OverflowError):
        return 0


def _nombre_de_pages(donnees):
    pages = donnees.get("pages")
    return len(pages) if isinstance(pages, list) else 0


def _lignes(textes):
    """Les morceaux de texte de la capture regroupés en lignes visuelles, dans l'ordre de lecture (page, hauteur, puis
    position). Deux morceaux sont sur la même ligne quand ils se recouvrent verticalement d'au moins la moitié du plus
    bas : un mot en gras ou un lien peut être à un pixel d'écart de ses voisins. Une ligne est
    `{"page", "haut", "bas", "texte", "indices"}` (`indices` : les numéros des morceaux dans `textes`, ceux des « lt12 »)."""
    morceaux = []
    for i, t in enumerate(textes if isinstance(textes, list) else []):
        if isinstance(t, dict) and isinstance(t.get("texte"), str) and t["texte"].strip():
            morceaux.append((i, int(_nombre(t.get("page"))), _nombre(t.get("x")), _nombre(t.get("y")),
                             max(_nombre(t.get("h")), 1), t["texte"].strip()))
    morceaux.sort(key=lambda m: (m[1], m[3], m[2]))
    lignes, courante = [], None
    for i, page, x, y, h, texte in morceaux:
        if courante and courante["page"] == page:
            recouvrement = min(y + h, courante["bas"]) - max(y, courante["haut"])
            if recouvrement >= 0.5 * min(h, courante["bas"] - courante["haut"]):
                courante["morceaux"].append((x, i, texte))
                courante["haut"], courante["bas"] = min(y, courante["haut"]), max(y + h, courante["bas"])
                continue
        courante = {"page": page, "haut": y, "bas": y + h, "morceaux": [(x, i, texte)]}
        lignes.append(courante)
    for ligne in lignes:
        ligne["morceaux"].sort()
        ligne["texte"] = " ".join(texte for _, _, texte in ligne["morceaux"])
        ligne["indices"] = [i for _, i, _ in ligne["morceaux"]]
        del ligne["morceaux"]
    return lignes


def _blocs(lignes):
    """Les lignes en blocs de texte : les lignes d'un bloc sont séparées par un retour à la ligne, et un bloc finit
    quand la ligne suivante est sur une autre page ou plus loin que `ECART_DE_PARAGRAPHE` fois la hauteur de la plus
    basse des deux lignes (distance entre leurs débuts : une interligne normale en reste en deçà)."""
    blocs, courant, avant = [], [], None
    for ligne in lignes:
        if avant is not None:
            hauteur = min(avant["bas"] - avant["haut"], ligne["bas"] - ligne["haut"])
            if ligne["page"] != avant["page"] or ligne["haut"] - avant["haut"] > ECART_DE_PARAGRAPHE * hauteur:
                blocs.append("\n".join(courant))
                courant = []
        courant.append(ligne["texte"])
        avant = ligne
    return blocs + ["\n".join(courant)] if courant else []


def _tranche(texte, debut, fin):
    """`texte[debut:fin]` avec des positions en unités UTF-16, comme le navigateur les écrit : un emoji hors du plan de base
    en vaut 2, et un découpage par caractères Python décalerait tout ce qui le suit."""
    octets = texte.encode("utf-16-le")
    return octets[2 * _position(debut):2 * _position(fin)].decode("utf-16-le", errors="ignore")


def _annotations(donnees, notes, lignes):
    """Les annotations de l'utilisateur sur la landing, dans l'ordre de lecture : `{"page", "genre", "texte", "citation"}`.

    Un passage surligné (un groupe de morceaux = un passage) a pour `citation` le texte surligné et pour `texte` sa
    note ; une note ou un texte posé a pour `texte` ce qui est écrit et pour `citation` la ligne de la page où il est
    accroché (vide quand il est accroché en haut d'une page, « lp2 »). `page` compte depuis 1. Les dessins, les textes
    vides et ce qui n'est pas accroché à la landing ne sont pas des annotations."""
    textes = donnees["textes"]
    rang = {i: r for r, ligne in enumerate(lignes) for i in ligne["indices"]}
    pages = _nombre_de_pages(donnees)
    trouvees = []   # (page, rang de la ligne, genre, dy, annotation)

    groupes = {}
    for s in notes.get("surlignages") or []:
        cible = str(s.get("cellule", "")).split(":")[0]
        if re.fullmatch(r"lt\d+", cible) and int(cible[2:]) in rang:
            groupes.setdefault(s.get("groupe") or s.get("id"), []).append((int(cible[2:]), s))
    for membres in groupes.values():
        membres.sort(key=lambda m: (rang[m[0]], _nombre(m[1].get("debut"))))
        citations = [_tranche(textes[i]["texte"], s.get("debut"), s.get("fin")) for i, s in membres]
        notes_du_groupe = [(s.get("note") or "").strip() for _, s in membres]
        premier = membres[0][0]
        trouvees.append((int(_nombre(textes[premier].get("page"))), rang[premier], 0, 0,
                         {"genre": "passage", "texte": next((n for n in notes_du_groupe if n), ""),
                          "citation": " … ".join(citations)}))

    for o in notes.get("objets") or []:
        texte = (o.get("texte") or "").strip()
        if o.get("type") not in ("note", "texte") or not texte:
            continue
        ancre = str(o.get("ancre", ""))
        if re.fullmatch(r"lt\d+", ancre) and int(ancre[2:]) in rang:
            i = int(ancre[2:])
            page, place, citation = int(_nombre(textes[i].get("page"))), rang[i], textes[i]["texte"].strip()
        elif re.fullmatch(r"lp\d+", ancre) and 1 <= int(ancre[2:]) <= pages:
            page, place, citation = int(ancre[2:]) - 1, -1, ""
        else:
            continue
        trouvees.append((page, place, 1 if o["type"] == "note" else 2, _nombre(o.get("dy")),
                         {"genre": o["type"], "texte": texte, "citation": citation}))

    trouvees.sort(key=lambda t: t[:4])
    return [{"page": page + 1, **annotation} for page, _, _, _, annotation in trouvees]


def contenu(donnees, notes):
    """Ce que les fiches et le résumé savent de la landing : `donnees` est son `landing.json`, `notes` les notes de
    l'analyse. Rend None quand il n'y a pas de landing ou qu'elle n'a aucun texte, sinon :

        titre, url, pages, tronquee   ce que la capture a noté
        blocs                         le texte de la page dans l'ordre de lecture, un bloc par paragraphe
        texte                         les blocs séparés par une ligne vide
        annotations                   celles de l'utilisateur (voir `_annotations`)

    Aucune image : seuls les textes lus dans la page comptent."""
    textes = donnees.get("textes") if isinstance(donnees, dict) else None
    lignes = _lignes(textes)
    if not lignes:
        return None
    blocs = _blocs(lignes)
    return {"titre": str(donnees.get("titre") or ""), "url": str(donnees.get("url") or ""),
            "pages": _nombre_de_pages(donnees), "tronquee": bool(donnees.get("tronquee")),
            "blocs": blocs, "texte": "\n\n".join(blocs), "annotations": _annotations(donnees, notes or {}, lignes)}


def contenu_de(ident, notes):
    """`contenu(lire(ident), notes)` sans jamais lever : `(contenu, probleme)`. Une landing que l'app n'arrive pas à lire ne
    doit pas empêcher d'écrire la fiche : `contenu` vaut alors None (comme sans landing), `probleme` est l'exception
    (que l'appelant dit à l'utilisateur) et le détail va au journal. Sans landing : `(None, None)`."""
    try:
        return contenu(lire(ident), notes), None
    except Exception as e:  # noqa: BLE001 — la landing est secondaire : jamais une raison d'échouer
        P.journaliser("landing", f"landing illisible, laissée de côté ({type(e).__name__} : {e})")
        return None, e


def texte_tronque(landing, mots=MOTS_MAX):
    """Le texte de la page coupé après `mots` mots (au mot près, retours à la ligne gardés) : `(texte, coupe)`.
    `landing` est le retour de `contenu`."""
    if sum(len(b.split()) for b in landing["blocs"]) <= mots:
        return landing["texte"], False
    restants, blocs = mots, []
    for bloc in landing["blocs"]:
        lignes = []
        for ligne in bloc.split("\n"):
            morceaux = ligne.split()
            lignes.append(" ".join(morceaux[:restants]) if len(morceaux) > restants else ligne)
            restants = max(restants - len(morceaux), 0)
            if not restants:
                break
        blocs.append("\n".join(lignes))
        if not restants:
            break
    return "\n\n".join(blocs), True


def en_cours(ident):
    with _VERROU_LISTE:
        return ident in _EN_COURS


def lancer(ident, url):
    """Lance la capture dans un fil. Lève `Refus` quand elle tourne déjà ou que la landing est annotée."""
    if not re.match(r"^https?://\S+$", url or ""):
        raise Refus("Colle un lien complet, qui commence par https://")
    if annotee(ident):
        raise Refus(DEJA_ANNOTEE)
    with _VERROU_LISTE:
        if ident in _EN_COURS:
            raise Refus("La capture tourne déjà.")
        _EN_COURS.add(ident)
    try:
        P.maj_meta(ident, landing={"etape": "capture", "detail": "Capture de la page", "url": url})
        threading.Thread(target=_tourner, args=(ident, url), daemon=True).start()
    except BaseException:
        with _VERROU_LISTE:
            _EN_COURS.discard(ident)
        raise


def lancer_auto(ident, url):
    """À la création d'une analyse : si le lien est une page (pas une plateforme vidéo), sa landing est capturée."""
    if est_une_page(url) and not lire(ident):
        try:
            lancer(ident, url)
        except Refus:
            pass


def _tourner(ident, url):
    try:
        with VERROU:
            etat = capturer(ident, url)
    except Exception as e:  # noqa: BLE001 — une landing ratée n'abîme jamais l'analyse de la vidéo
        etat = {"etape": "erreur", "detail": str(e)[:300], "url": url}
    finally:
        with _VERROU_LISTE:
            _EN_COURS.discard(ident)
    if (P.dossier(ident) / "meta.json").exists():
        P.maj_meta(ident, landing=etat)


def capturer(ident, url):
    """Photographie la page et remplace la landing de l'analyse ; rend son nouvel état."""
    d = P.dossier(ident)
    tmp, cible = d / "landing.tmp", d / "landing"
    shutil.rmtree(tmp, ignore_errors=True)
    try:
        _photographier(url, tmp)
        donnees = P.lire_json(tmp / "landing.json")
        if not donnees or not donnees.get("pages"):
            raise RuntimeError("la capture n'a rien donné")
        if annotee(ident):   # annotée pendant la capture, dans un autre onglet
            raise RuntimeError(DEJA_ANNOTEE)
        shutil.rmtree(cible, ignore_errors=True)
        tmp.replace(cible)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return {"etape": "pret", "detail": "", "url": url, "pages": len(donnees["pages"]), "tronquee": bool(donnees.get("tronquee"))}


def programme_node():
    """Le node que lancer.sh désigne (ANALYSE_VSL_NODE : celui que l'installeur a vérifié en version 22 ou plus), à défaut celui
    du PATH. Un vieux node de nvm placé devant dans le PATH du Terminal n'a pas de WebSocket global : la capture y échouerait."""
    choisi = os.environ.get("ANALYSE_VSL_NODE", "")
    return choisi if choisi and Path(choisi).is_file() and os.access(choisi, os.X_OK) else "node"


def _photographier(url, dossier):
    proc = subprocess.Popen([programme_node(), str(P.ICI / "capturer_landing.mjs"), url, str(dossier)], stdout=subprocess.DEVNULL,
                            stderr=subprocess.PIPE, text=True, start_new_session=True)
    try:
        _, erreurs = proc.communicate(timeout=DELAI)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, signal.SIGKILL)   # node et le Chrome qu'il a lancé
        except ProcessLookupError:
            pass
        proc.communicate()
        raise RuntimeError("la capture a dépassé 3 min et a été arrêtée")
    if proc.returncode != 0:
        raise RuntimeError((erreurs or "").strip().splitlines()[-1] if (erreurs or "").strip() else "la capture a échoué")


def image(ident, n):
    return P.dossier(ident) / "landing" / f"{int(n)}.jpg"


def imprimer(ident, port):
    """La landing annotée, toutes ses pages, en PDF."""
    d = P.dossier(ident) / "fiches"
    d.mkdir(exist_ok=True)
    return P.imprimer_pdf(f"http://127.0.0.1:{port}/fiche/{ident}?doc=landing&impression=1", Path(d) / "landing.pdf")
