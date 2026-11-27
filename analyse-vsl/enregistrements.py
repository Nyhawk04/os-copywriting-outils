"""Les prises vidéo d'une analyse : stockage sur le disque, par morceaux, sans jamais perdre le début.

Le navigateur enregistre (onglet, écran entier ou caméra) et envoie sa vidéo au serveur par morceaux, environ un
par seconde. Chaque morceau est ajouté à la fin d'un fichier `<piste>.part`, sans relire ce qui est déjà écrit :
si l'app s'arrête en plein enregistrement, le début de la vidéo est sur le disque. À la fin, `finir` remet chaque
`.part` en forme avec ffmpeg (un MP4 lisible partout, QuickTime compris) et prépare une vignette.

Rangement :

    data/<analyse>/videos.json                 {"version": 1, "videos": [...les prises...], "suivant": n}
                                               `suivant` : le numéro de la prochaine prise, jamais redonné
    data/<analyse>/videos/<n>/ecran.mp4        la piste principale (ou camera-seule.mp4 en mode caméra)
    data/<analyse>/videos/<n>/camera.mp4       la caméra, quand elle est enregistrée à part (mode onglet, écran)
    data/<analyse>/videos/<n>/vignette.jpg     une image pour la liste

Une prise passe par quatre états : `enregistrement` (le navigateur envoie), puis `a_decider` (finie, l'utilisateur
choisit) puis `gardee`, ou `interrompue` (l'app s'est arrêtée, ou la vidéo n'a pas pu être réparée : voir `erreur`).
Une prise `enregistrement` dont le dernier signe de vie (`vu`, un horodatage `time.time()`) date de plus de
`PERIME` secondes est considérée arrêtée : `lister` et `creer` la terminent en `interrompue` (`creer` avant d'ouvrir la
suivante, pour que le navigateur qui se réveille reçoive `Arrete` au lieu de la faire revivre à côté de la nouvelle).

Un seul verrou de module (`VERROU`) protège tout : chaque lecture-écriture de videos.json, chaque ajout de morceau,
et la remise en forme de ffmpeg (quelques secondes). Les fonctions publiques le prennent ; celles qui commencent par
un tiret bas supposent qu'il est déjà tenu (un `threading.Lock` n'est pas réentrant).

Les erreurs : `Occupe` (une prise tourne déjà), `Arrete` (la prise n'est plus en cours), `Desordre` (un morceau
manque ou le fichier ne correspond plus au compte), `ListeIllisible` (videos.json est là mais cassé), `ValueError`
(une demande invalide), `FileNotFoundError` (la prise ou l'analyse n'existe pas). Leurs messages sont en français
et disent quoi faire.

Une prise peut porter une `transcription` : {"etat": "en_cours" | "pret" | "erreur", "detail", "debut", "duree_estimee"}
(voir « transcrire une prise » plus bas). Absente, la prise n'a jamais été transcrite : un ancien videos.json n'en a pas.

Un videos.json absent est une liste vide (la première prise le crée). Un videos.json présent mais illisible n'est
jamais une liste vide : le `creer` suivant l'écraserait, et les prises disparaîtraient de « Mes vidéos » et de ta fiche
sans un mot. Toute lecture lève `ListeIllisible` et rien n'est écrit.
"""
import json
import os
import re
import shutil
import sys
import threading
import time

import pipeline as P

PISTES = {"onglet": ("ecran", "camera"), "ecran": ("ecran", "camera"), "camera": ("camera-seule",)}
PRINCIPALE = {"onglet": "ecran", "ecran": "ecran", "camera": "camera-seule"}
PERIME = 60                  # secondes sans signe de vie, et la prise est considérée arrêtée
TITRE_MAX = 120
MORCEAU_MAX = 50_000_000     # octets : un morceau d'une seconde pèse environ 1 Mo, la limite est très large
TRANSCRIRE = P.ICI / "transcrire.py"     # Whisper (mlx), lancé dans un processus à part ; les essais mettent un faux script ici
TRANSCRIPTION = "transcription.md"

OCCUPE = "Un enregistrement tourne déjà sur cette analyse. Si tu viens de recharger la page, attends une minute."
AUCUNE_IMAGE = "Aucune image reçue : supprime-la."
IRREPARABLE = ("La vidéo n'a pas pu être réparée : ne la supprime pas, le fichier brut est dans le dossier "
               "(bouton « Ouvrir le dossier »).")
TRANSCRIPTION_EN_COURS = "Une transcription tourne déjà : attends qu'elle finisse."
APP_OCCUPEE = "L'app est occupée (une analyse ou un rangement tourne) : attends qu'elle ait fini."
PRISE_EN_TRANSCRIPTION = "Cette vidéo est en cours de transcription : attends qu'elle finisse."
PAS_DE_SON = "Cette prise n'a pas de son : rien à transcrire."
SANS_PAROLE = "Aucune parole détectée dans cette prise."
FICHIER_ABSENT = "Le fichier vidéo de cette prise est introuvable sur le disque : ouvre son dossier pour voir ce qu'il reste."
TRANSCRIPTION_INTERROMPUE = "Transcription interrompue : relance-la."
ILLISIBLE = ("La liste de tes vidéos est illisible. Tes vidéos sont toujours sur ce Mac : "
             "ne supprime rien et demande à Claude de la réparer.")

VERROU = threading.Lock()


class Occupe(RuntimeError):
    """Une prise fraîche tourne déjà sur cette analyse."""


class Arrete(RuntimeError):
    """La prise n'est plus en cours : le navigateur doit s'arrêter."""


class Desordre(RuntimeError):
    """Un morceau manque, ou le fichier ne correspond plus à ce que le serveur a compté."""


class ListeIllisible(RuntimeError):
    """videos.json existe mais ne se lit pas (JSON cassé, forme inattendue) : on ne le prend pas pour une liste vide."""


# ---------------------------------------------------------------- la liste, dans videos.json

def dossier_video(ident, n):
    return P.dossier(ident) / "videos" / str(int(n))


def _chemin_liste(ident):
    return P.dossier(ident) / "videos.json"


def _forme_valide(donnees):
    """Le fichier a la forme que l'app écrit : un objet avec `videos`, une liste de prises qui ont chacune un numéro
    entier, et un `suivant` entier s'il y en a un. Le reste d'une prise (état, titre…) n'est pas vérifié ici."""
    entier = lambda x: isinstance(x, int) and not isinstance(x, bool)    # noqa: E731
    return (isinstance(donnees, dict) and isinstance(donnees.get("videos"), list)
            and all(isinstance(v, dict) and entier(v.get("n")) for v in donnees["videos"])
            and ("suivant" not in donnees or entier(donnees["suivant"])))


def _charger(ident):
    """Le contenu de videos.json : {"version", "videos", "suivant"}. `suivant` est le numéro de la prochaine prise.
    Il ne redescend jamais, même quand la dernière prise est supprimée : le numéro est dans l'URL des fichiers
    (/media/<analyse>/videos/<n>/...), qui ne doit jamais désigner deux contenus. Un ancien fichier sans
    `suivant` part du plus grand numéro + 1.

    Un fichier absent est une liste vide. Un fichier présent mais illisible (JSON cassé, octets qui ne sont pas de
    l'UTF-8, forme inattendue) lève `ListeIllisible` : le lire comme une liste vide ferait écraser les prises au
    prochain `creer`."""
    try:
        donnees = json.loads(_chemin_liste(ident).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"version": 1, "videos": [], "suivant": 1}
    except (OSError, ValueError) as e:      # ValueError : JSON cassé (JSONDecodeError) ou UTF-8 invalide
        raise ListeIllisible(ILLISIBLE) from e
    if not _forme_valide(donnees):
        raise ListeIllisible(ILLISIBLE)
    videos = donnees["videos"]
    plancher = max((v["n"] for v in videos), default=0) + 1
    return {"version": 1, "videos": videos, "suivant": max(donnees.get("suivant", 1), plancher)}


def _lire(ident):
    return _charger(ident)["videos"]


def _ecrire(ident, donnees):
    P.ecrire_json(_chemin_liste(ident), donnees)


def _trouver(videos, n):
    for v in videos:
        if v["n"] == n:
            return v
    raise FileNotFoundError("Cette vidéo n'existe plus : recharge la liste.")


def _fraiche(v):
    return v["etat"] == "enregistrement" and time.time() - v["vu"] <= PERIME


def _perimee(v):
    return v["etat"] == "enregistrement" and time.time() - v["vu"] > PERIME


def _taille(ident, n):
    return sum(f.stat().st_size for f in dossier_video(ident, n).glob("*.mp4"))


def _terminer_perimees(ident, donnees):
    """Termine en `interrompue` les prises sans signe de vie depuis plus de `PERIME` secondes, et écrit videos.json
    si elles étaient là (verrou tenu). `lister` et `creer` passent par ici : une prise périmée doit être terminée
    avant qu'une autre démarre, sinon son navigateur, en se réveillant, la ferait revivre à côté de la nouvelle."""
    perimees = [v for v in donnees["videos"] if _perimee(v)]
    for v in perimees:
        _finaliser(ident, v, "interrompue")
    if perimees:
        _ecrire(ident, donnees)


# ---------------------------------------------------------------- une prise : de la création à la fin

def creer(ident, mode, pistes):
    """Ouvre une prise `enregistrement` et rend son entrée. Une seule prise fraîche à la fois par analyse. Les prises
    périmées sont terminées d'abord, sous le même verrou : leur navigateur recevra `Arrete`, jamais une 2e prise
    « en cours » à côté de la nouvelle."""
    pistes = list(pistes)
    if mode not in PISTES:
        raise ValueError("Mode d'enregistrement inconnu : choisis l'onglet, l'écran entier ou la caméra.")
    if not all(isinstance(p, str) for p in pistes) or len(set(pistes)) != len(pistes) \
            or not set(pistes) <= set(PISTES[mode]) or PRINCIPALE[mode] not in pistes:
        raise ValueError(f"Pistes invalides pour le mode « {mode} » : il faut au moins « {PRINCIPALE[mode]} ».")
    if not P.dossier(ident).is_dir():
        raise FileNotFoundError("Cette analyse n'existe plus.")
    with VERROU:
        donnees = _charger(ident)
        videos = donnees["videos"]
        _terminer_perimees(ident, donnees)     # même si la création est refusée ensuite : elles sont finies, de toute façon
        if any(_fraiche(v) for v in videos):
            raise Occupe(OCCUPE)
        n = donnees["suivant"]
        donnees["suivant"] = n + 1
        maintenant = time.localtime()
        v = {"n": n, "mode": mode, "etat": "enregistrement",
             "titre": time.strftime("Vidéo du %d/%m à %H:%M", maintenant),
             "dans_swipe": True, "cree": time.strftime("%Y-%m-%dT%H:%M:%S", maintenant), "vu": time.time(),
             "duree": 0, "principale": PRINCIPALE[mode],
             "pistes": {p: {"morceaux": 0, "octets": 0} for p in PISTES[mode] if p in pistes},
             "erreur": ""}
        dossier_video(ident, n).mkdir(parents=True, exist_ok=True)
        videos.append(v)
        _ecrire(ident, donnees)
    return v


def ajouter_morceau(ident, n, piste, i, octets):
    """Ajoute le morceau numéro `i` (à partir de 0) à la fin du fichier de la piste, et rend l'indice attendu
    ensuite. Un morceau déjà reçu (le navigateur le renvoie après une coupure) est ignoré ; un morceau en avance
    est refusé. Chaque morceau reçu est un signe de vie."""
    if not isinstance(i, int) or i < 0:
        raise ValueError("Numéro de morceau invalide.")
    if len(octets) > MORCEAU_MAX:
        raise ValueError("Ce morceau est trop gros : il n'a pas été enregistré.")
    with VERROU:
        donnees = _charger(ident)
        videos = donnees["videos"]
        v = _trouver(videos, n)
        if v["etat"] != "enregistrement":
            raise Arrete("Cet enregistrement est arrêté : lance-en un nouveau.")
        if piste not in v["pistes"]:
            raise ValueError("Piste inconnue pour cet enregistrement.")
        infos = v["pistes"][piste]
        if i < infos["morceaux"]:
            return infos["morceaux"]
        if i > infos["morceaux"]:
            raise Desordre("Un morceau manque : renvoie les morceaux dans l'ordre.")
        part = dossier_video(ident, n) / f"{piste}.part"
        part.parent.mkdir(parents=True, exist_ok=True)
        # La taille du fichier est comparée à ce que videos.json a compté (un stat, pas une relecture). Plus grand :
        # le serveur s'est arrêté après avoir écrit un morceau et avant de le compter, on coupe ce reste, sinon le
        # renvoi du morceau ferait un doublon. Plus petit : il manque des octets, rien de propre ne peut suivre.
        ecrit = part.stat().st_size if part.exists() else 0
        if ecrit < infos["octets"]:
            raise Desordre("Le fichier de cet enregistrement est incomplet : arrête-le.")
        with open(part, "ab") as f:
            if ecrit > infos["octets"]:
                f.truncate(infos["octets"])
            f.write(octets)
        infos["morceaux"] += 1
        infos["octets"] += len(octets)
        v["vu"] = time.time()
        _ecrire(ident, donnees)
        return infos["morceaux"]


def vivant(ident, n):
    """Un signe de vie du navigateur (il n'a pas de morceau à envoyer) : la prise ne devient pas périmée."""
    with VERROU:
        donnees = _charger(ident)
        videos = donnees["videos"]
        v = _trouver(videos, n)
        if v["etat"] != "enregistrement":
            raise Arrete("Cet enregistrement est arrêté : lance-en un nouveau.")
        v["vu"] = time.time()
        _ecrire(ident, donnees)


def _remettre_en_forme(dossier, piste, morceaux):
    """`<piste>.part` (le MP4 fragmenté de Chrome) devient `<piste>.mp4`, lisible partout ; le `.part` disparaît.
    Le délai suit la durée : environ un morceau par seconde, deux fois cette durée, 120 s au minimum."""
    part, mp4 = dossier / f"{piste}.part", dossier / f"{piste}.mp4"
    if not part.exists():
        return      # une piste qui n'a rien reçu, ou déjà remise en forme
    try:
        P.executer(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-i", str(part),
                    "-c", "copy", "-movflags", "+faststart", str(mp4)], max(120, 2 * morceaux))
    except Exception:
        mp4.unlink(missing_ok=True)     # le .part reste : un fichier à moitié écrit ne passe pas pour une vidéo
        raise
    part.unlink()


def _vignette(dossier, principale, secondes):
    """Une image de la piste principale, pour la liste. Un raté ne gâche pas la prise : elle s'affiche sans image."""
    image = dossier / "vignette.jpg"
    try:
        P.executer(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-ss", f"{min(1, secondes / 2):.3f}",
                    "-i", str(dossier / f"{principale}.mp4"), "-frames:v", "1", "-vf", "scale=320:-2",
                    str(image)], 60)
    except (RuntimeError, OSError):
        image.unlink(missing_ok=True)


def _finaliser(ident, v, etat):
    """Termine la prise `v` (verrou tenu, `v` est modifiée sur place ; l'appelant écrit videos.json)."""
    dossier = dossier_video(ident, v["n"])
    principale = v["principale"]
    if not v["pistes"][principale]["morceaux"]:
        v.update(etat="interrompue", erreur=AUCUNE_IMAGE)
        return
    try:
        _remettre_en_forme(dossier, principale, v["pistes"][principale]["morceaux"])
        secondes = P.duree(dossier / f"{principale}.mp4")
    except (RuntimeError, OSError, ValueError):
        v.update(etat="interrompue", erreur=IRREPARABLE)
        return
    # Seule la piste principale est fatale. Une piste secondaire (la caméra enregistrée à part) qui ne se répare pas
    # garde son `.part` dans le dossier, sort de la liste des pistes de la prise, et la prise reste lisible et gardable.
    for piste in [p for p in v["pistes"] if p != principale]:
        try:
            _remettre_en_forme(dossier, piste, v["pistes"][piste]["morceaux"])
        except (RuntimeError, OSError, ValueError):
            del v["pistes"][piste]
    _vignette(dossier, principale, secondes)
    v.update(etat=etat, duree=round(secondes, 2), erreur="")


def finir(ident, n, etat="a_decider"):
    """Remet la prise en forme (un MP4 par piste, une vignette) et la fait passer à `etat` : `a_decider` quand
    l'utilisateur a arrêté, `interrompue` quand l'app s'est arrêtée seule. Une prise qui n'a reçu aucune image devient
    `interrompue` sans lancer ffmpeg ; une remise en forme ratée de la piste principale aussi, et garde son `.part`.
    Une piste secondaire ratée ne condamne pas la prise (voir `_finaliser`). Une prise déjà terminée est rendue
    telle quelle."""
    if etat not in ("a_decider", "interrompue"):
        raise ValueError("Une prise se termine « à décider » ou « interrompue ».")
    with VERROU:
        donnees = _charger(ident)
        videos = donnees["videos"]
        v = _trouver(videos, n)
        if v["etat"] == "enregistrement":
            _finaliser(ident, v, etat)
            _ecrire(ident, donnees)
        return v


# ---------------------------------------------------------------- la liste et les choix de l'utilisateur

def lister(ident):
    """Les prises de l'analyse, chacune avec sa `taille` (octets de ses MP4). Les prises périmées sont terminées
    ici : c'est ce qui rend lisible une vidéo dont l'app s'est arrêtée en plein enregistrement. Une transcription
    restée `en_cours` sans fil qui la fasse tourner (l'app a été coupée) devient une erreur : « relance-la »."""
    with VERROU:
        donnees = _charger(ident)
        videos = donnees["videos"]
        _terminer_perimees(ident, donnees)
        _terminer_transcriptions_oubliees(ident, donnees)
        return [{**v, "taille": _taille(ident, v["n"])} for v in videos]


def modifier(ident, n, titre=None, dans_swipe=None, garder=False):
    """Change le titre (sans espaces autour, coupé à `TITRE_MAX`, un titre vide garde l'ancien), la case « Dans le
    swipe », et passe la prise à `gardee` si `garder`. Seule une prise finie se garde, et une prise dont la vidéo
    n'a pas pu être réparée ne se garde pas : il n'y aurait pas de fichier à envoyer au swipe."""
    with VERROU:
        donnees = _charger(ident)
        videos = donnees["videos"]
        v = _trouver(videos, n)
        if garder:
            if v["etat"] == "enregistrement":
                raise ValueError("Cet enregistrement est en cours : arrête-le avant de le garder.")
            if v["erreur"]:
                raise ValueError(v["erreur"])
        if titre is not None:
            nouveau = str(titre).strip()[:TITRE_MAX]
            if nouveau:
                v["titre"] = nouveau
        if dans_swipe is not None:
            v["dans_swipe"] = bool(dans_swipe)
        if garder:
            v["etat"] = "gardee"
        _ecrire(ident, donnees)
        return v


def _a_des_fichiers(dossier):
    """Le dossier de la prise garde-t-il au moins un fichier qui contient quelque chose ?"""
    for racine, _, fichiers in os.walk(dossier):
        for f in fichiers:
            try:
                if os.lstat(os.path.join(racine, f)).st_size > 0:
                    return True
            except OSError:
                pass
    return False


def supprimer(ident, n):
    """Retire la prise de la liste et met son dossier (vidéos, vignette, transcription) à la corbeille, avec sa fiche
    (`entree.json`) : `restaurer` la remet. Refusée (`Occupe`) tant que sa transcription tourne. Rend le nom du dossier
    dans la corbeille. Une prise qui n'a reçu aucune image n'a rien à garder : son dossier est effacé et le nom rendu
    est None. Si la liste ne peut pas être écrite, la prise reste où elle était."""
    with VERROU:
        donnees = _charger(ident)
        videos = donnees["videos"]
        v = _trouver(videos, n)
        if (ident, n) in _EN_COURS:      # Whisper lit ses fichiers : on ne les déplace pas sous lui
            raise Occupe(PRISE_EN_TRANSCRIPTION)
        dossier = dossier_video(ident, n)
        if not dossier.is_dir() or not _a_des_fichiers(dossier):
            videos.remove(v)
            _ecrire(ident, donnees)
            if dossier.exists():
                shutil.rmtree(dossier)
            return None
        P.ecrire_json(dossier / "entree.json", v)
        try:
            nom = P.mettre_en_corbeille(dossier, f"prise-{ident}-{int(n)}")
        except BaseException:
            (dossier / "entree.json").unlink(missing_ok=True)
            raise
        videos.remove(v)
        try:
            _ecrire(ident, donnees)
        except BaseException:
            os.rename(P.dossier_corbeille() / nom, dossier)   # la liste n'a pas changé : la prise reste où elle était
            (dossier / "entree.json").unlink(missing_ok=True)
            raise
        return nom


PRISE_CORBEILLE = re.compile(r"prise-(?P<ident>[A-Za-z0-9_-]+)-(?P<n>[0-9]{1,9})-(?P<date>[0-9]{8}-[0-9]{6})")


def restaurer(nom):
    """Remet une prise de la corbeille : son dossier et son entrée dans la liste de l'analyse, au bon rang. Refusé
    (`P.CorbeilleRefus`, 409) quand l'analyse n'existe plus, quand ce numéro est déjà pris, ou quand la fiche de la
    prise manque : rien n'est déplacé."""
    m = PRISE_CORBEILLE.fullmatch(nom) if isinstance(nom, str) else None
    if not m or not P.IDENT_ANALYSE.fullmatch(m["ident"]):
        raise P.CorbeilleRefus(400, "Ce nom n'est pas celui d'une vidéo de la corbeille.")
    chemin = P.chemin_corbeille(nom)
    ident, n = m["ident"], int(m["n"])
    entree = P.lire_json(chemin / "entree.json")
    if not isinstance(entree, dict) or entree.get("n") != n:
        raise P.CorbeilleRefus(409, "La fiche de cette vidéo manque : elle reste dans la corbeille, "
                                    "son dossier est intact.")
    if not P.dossier(ident).is_dir():
        raise P.CorbeilleRefus(409, "L'analyse de cette vidéo n'est plus là : remets d'abord l'analyse.")
    with VERROU:
        donnees = _charger(ident)
        cible = dossier_video(ident, n)
        if any(v["n"] == n for v in donnees["videos"]) or os.path.lexists(cible):
            raise P.CorbeilleRefus(409, "Ce numéro de vidéo est déjà pris : rien n'est remis.")
        cible.parent.mkdir(parents=True, exist_ok=True)
        os.rename(chemin, cible)
        donnees["videos"].append(entree)
        donnees["videos"].sort(key=lambda v: v["n"])
        try:
            _ecrire(ident, donnees)
        except BaseException:
            os.rename(cible, chemin)
            raise
        (cible / "entree.json").unlink(missing_ok=True)   # la fiche vivait dans la corbeille, plus dans la prise


def _texte_transcription(ident, v):
    """Le texte de `transcription.md` quand la transcription de la prise est prête et que le fichier se lit ; sinon None
    (jamais transcrite, en cours, en erreur, ou fichier disparu : le rangement n'en dit alors rien)."""
    t = v.get("transcription")
    if not isinstance(t, dict) or t.get("etat") != "pret":
        return None
    try:
        return (dossier_video(ident, v["n"]) / TRANSCRIPTION).read_text(encoding="utf-8") or None
    except (OSError, ValueError):
        return None


def gardees(ident):
    """Les prises gardées, avec le chemin de leur MP4 principal et le texte de leur transcription (None quand elle
    n'est pas prête) : ce que le rangement envoie au swipe."""
    with VERROU:
        return [{"n": v["n"], "titre": v["titre"], "duree": v["duree"], "dans_swipe": v["dans_swipe"],
                 "chemin": dossier_video(ident, v["n"]) / f"{v['principale']}.mp4",
                 "transcription": _texte_transcription(ident, v)}
                for v in sorted(_lire(ident), key=lambda v: v["n"]) if v["etat"] == "gardee"]


def resume(ident):
    """Le nombre de prises et leur durée totale, hors prise en cours : ce que dit la confirmation avant de
    supprimer une analyse."""
    with VERROU:
        finies = [v for v in _lire(ident) if v["etat"] != "enregistrement"]
    return {"nombre": len(finies), "duree": round(sum(v["duree"] for v in finies), 2)}


def enregistrement_en_cours(ident):
    """Vrai quand une prise fraîche (un signe de vie depuis moins de `PERIME` secondes) tourne sur l'analyse."""
    with VERROU:
        return any(_fraiche(v) for v in _lire(ident))


def occupations(idents, attente=0.5):
    """Ce que l'app fait côté vidéos sur ces analyses : l'ensemble des mots « enregistrement » (une prise fraîche) et
    « transcription » (un fil de transcription) qui sont vrais. Ne lit que ; n'attend le verrou que `attente` secondes.

    Pourquoi : `finir` tient `VERROU` pendant toute la remise en forme d'une prise (ffmpeg, des minutes), et `/api/version`,
    que lancer.sh interroge avec un délai de 2 s, ne doit pas attendre derrière lui : un délai dépassé ferait croire à
    lancer.sh que l'app ne tourne pas. Verrou pas obtenu à temps : une prise est en train d'être écrite, donc « enregistrement »
    (jamais « rien ne tourne »)."""
    if not VERROU.acquire(timeout=attente):
        return {"enregistrement"}
    try:
        mots = set()
        for ident in idents:
            try:
                if any(_fraiche(v) for v in _lire(ident)):
                    mots.add("enregistrement")
            except ListeIllisible:
                pass   # une liste abîmée n'est pas une prise en cours
            if any(i == ident for i, _ in _EN_COURS):
                mots.add("transcription")
        return mots
    finally:
        VERROU.release()


# ---------------------------------------------------------------- transcrire une prise (Whisper, sur ce Mac)
#
# Même moteur que l'analyse (`transcrire.py`), lancé comme elle dans un processus à part : Whisper prend 2 à 3 Go de
# mémoire, et le processus qui les tient meurt avec la transcription. Une seule transcription à la fois dans toute l'app,
# et elle tient `P.VERROU_LOURD` : une analyse ou un rangement qui arrive attend, une analyse ou un rangement déjà en
# route la fait refuser. Le résultat est `videos/<n>/transcription.md` : un titre, puis une ligne `[mm:ss] texte` par
# segment. Aucune IA en ligne, aucune traduction.

_EN_COURS = set()    # les (analyse, prise) dont le fil de transcription tourne : en mémoire, donc vide à chaque démarrage
_fil = None          # le dernier fil lancé (les essais l'attendent)


class TranscriptionRatee(Exception):
    """Une transcription qui s'arrête avec un message déjà écrit pour l'utilisateur."""


def estimation(secondes):
    """Environ combien de secondes met la transcription d'une prise de `secondes` : le modèle se charge (une trentaine
    de secondes), puis lit bien plus vite que la parole. Un ordre de grandeur pour « environ N min », pas une mesure."""
    return round(30 + max(0, secondes or 0) / 8)


def transcription_en_cours(ident, n=None):
    """Une transcription tourne sur cette analyse (ou sur cette prise). Elle lit la mémoire du serveur, pas le disque :
    un `en_cours` resté dans videos.json après un arrêt n'est pas une transcription qui tourne."""
    with VERROU:
        return any(i == ident and (n is None or m == n) for i, m in _EN_COURS)


def _etat_transcription(v):
    t = v.get("transcription")
    return t.get("etat") if isinstance(t, dict) else None


def _terminer_transcriptions_oubliees(ident, donnees):
    """Passe en `erreur` les transcriptions `en_cours` que plus aucun fil ne fait tourner, et écrit videos.json si
    elles étaient là (verrou tenu). Sans cela, « Transcription… » resterait affiché pour toujours après un arrêt."""
    oubliees = [v for v in donnees["videos"]
                if _etat_transcription(v) == "en_cours" and (ident, v["n"]) not in _EN_COURS]
    for v in oubliees:
        v["transcription"] = {**v["transcription"], "etat": "erreur", "detail": TRANSCRIPTION_INTERROMPUE}
    if oubliees:
        _ecrire(ident, donnees)


def _poser_transcription(ident, n, **champs):
    """Change l'état de la transcription de la prise (sous le verrou, sans l'avoir tenu pendant Whisper)."""
    with VERROU:
        donnees = _charger(ident)
        v = _trouver(donnees["videos"], n)
        v["transcription"] = {**(v.get("transcription") or {}), **champs}
        _ecrire(ident, donnees)


def _a_du_son(chemin):
    """Le fichier a-t-il au moins un flux audio ?"""
    r = P.executer(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=codec_type",
                    "-of", "csv=p=0", str(chemin)], 60)
    return "audio" in r.stdout


def _instant(secondes):
    s = max(0, int(secondes))
    return f"{s // 60:02d}:{s % 60:02d}"


def _transcrire(dossier, pistes, secondes, titre):
    """Écrit `transcription.md` dans le dossier de la prise. La première piste qui a du son sert : la caméra d'abord
    (elle n'a que le micro), la piste principale ensuite (elle mêle la voix et le son partagé, la VSL qui joue). Lève
    `TranscriptionRatee` quand il n'y a rien à transcrire."""
    fichiers = [dossier / f"{p}.mp4" for p in pistes if (dossier / f"{p}.mp4").exists()]
    if not fichiers:
        raise TranscriptionRatee(FICHIER_ABSENT)
    source = next((f for f in fichiers if _a_du_son(f)), None)
    if source is None:
        raise TranscriptionRatee(PAS_DE_SON)
    audio, brut = dossier / "audio-transcription.wav", dossier / "transcription-brut.json"
    try:
        P.executer(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-i", str(source),
                    "-vn", "-ac", "1", "-ar", "16000", str(audio)], 600)
        P.executer([sys.executable, str(TRANSCRIRE), str(audio), str(brut)], int(max(600, secondes * 1.5)))
        segments = (P.lire_json(brut) or {}).get("segments") or []
    finally:
        audio.unlink(missing_ok=True)       # 30 Mo par tranche de 15 min : inutile une fois transcrit
        brut.unlink(missing_ok=True)
    lignes = [f"[{_instant(s.get('debut') or 0)}] {' '.join(str(s['texte']).split())}"
              for s in segments if isinstance(s, dict) and str(s.get("texte") or "").strip()]
    if not lignes:
        raise TranscriptionRatee(SANS_PAROLE)
    cible = dossier / TRANSCRIPTION
    tmp = cible.with_name(cible.name + ".tmp")
    tmp.write_text("\n".join([f"# Transcription : {' '.join(titre.split())}", *lignes]) + "\n", encoding="utf-8")
    tmp.replace(cible)


def _travailler(ident, n, dossier, pistes, secondes, titre):
    """Le fil de la transcription. `lancer_transcription` a pris les deux verrous, ils sont rendus ici, après l'état
    final. Rien ne remonte : tout ce qui échoue finit dans l'état de la prise."""
    try:
        try:
            _transcrire(dossier, pistes, secondes, titre)
            fin = {"etat": "pret", "detail": ""}
        except TranscriptionRatee as e:
            fin = {"etat": "erreur", "detail": str(e)}
        except Exception as e:  # noqa: BLE001 — Whisper, ffmpeg ou le disque : l'utilisateur lit la raison dans la liste
            fin = {"etat": "erreur", "detail": f"La transcription n'a pas abouti ({str(e)[:200]}) : relance-la."}
        try:
            _poser_transcription(ident, n, **fin)
        except (OSError, RuntimeError, FileNotFoundError):
            pass        # la prise ou l'analyse a disparu pendant ce temps : il n'y a plus d'état à écrire
    finally:
        with VERROU:
            _EN_COURS.discard((ident, n))
        P.VERROU_LOURD.release()


def lancer_transcription(ident, n):
    """Lance la transcription de la prise `n` dans un fil et rend son entrée, dont `transcription.etat` vaut `en_cours`.
    Seule une prise finie et lisible se transcrit (`ValueError`). Refusée (`Occupe`) quand une transcription tourne
    déjà, ou quand une analyse ou un rangement tient `P.VERROU_LOURD` : rien n'est alors écrit."""
    global _fil
    with VERROU:
        donnees = _charger(ident)
        v = _trouver(donnees["videos"], n)
        if v["etat"] == "enregistrement":
            raise ValueError("Cet enregistrement est en cours : arrête-le avant de le transcrire.")
        if v["erreur"]:
            raise ValueError(v["erreur"])
        if _EN_COURS:
            raise Occupe(TRANSCRIPTION_EN_COURS)
        if not P.VERROU_LOURD.acquire(blocking=False):
            raise Occupe(APP_OCCUPEE)
        try:
            v["transcription"] = {"etat": "en_cours", "detail": "", "debut": time.strftime("%Y-%m-%dT%H:%M:%S"),
                                  "duree_estimee": estimation(v["duree"])}
            _ecrire(ident, donnees)
            _EN_COURS.add((ident, n))
            pistes = [p for p in ("camera", v["principale"]) if p in v["pistes"]]     # la caméra d'abord : que le micro
            _fil = threading.Thread(target=_travailler, daemon=True,
                                    args=(ident, n, dossier_video(ident, n), pistes, v["duree"], v["titre"]))
            _fil.start()
        except BaseException:
            _EN_COURS.discard((ident, n))
            P.VERROU_LOURD.release()
            raise
    return v


def espace_libre():
    """Les octets libres sur le disque qui porte `data/`."""
    dossier = P.DATA
    while not dossier.exists() and dossier != dossier.parent:
        dossier = dossier.parent
    return shutil.disk_usage(dossier).free
