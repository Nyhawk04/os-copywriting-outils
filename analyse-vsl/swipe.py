"""« Ranger dans mon swipe » : l'enchaînement qui range une analyse dans ton OS Copywriting.

Dans l'ordre : la fiche PDF, le résumé (Claude), puis la fiche dans `a-moi/swipe-vsl/` de ton OS Copywriting (avec
le transcript, le texte de la landing s'il y en a une, le PDF, et la liste des prises vidéo que tu as gardées). Il
tourne dans un fil à part, et sa progression s'écrit dans `meta["swipe"]` (data/<analyse>/meta.json), que la page relit :

    etape          pdf, resume, fiche (en cours), fini ou erreur
    detail         ce que l'app est en train de faire, ou ce qu'il faut faire après une erreur
    avertissements les petits ratés (PDF manquant...) : le rangement a réussi malgré eux
    range_le       la date du dernier rangement réussi
    fiche          {slug, chemin, erreur}

Seul le résumé est indispensable. Un nouveau clic réutilise le dossier de la fiche du clic précédent (le slug est
gardé) : il met à jour au lieu de recréer.
"""
import threading
import time
import traceback

import enregistrements as EN
import landing as LA
import pipeline as P
import reglages as R
import swipe_os as SO
import swipe_resume as SR

EN_COURS_SWIPE = {"pdf", "resume", "fiche"}
RIEN_A_FAIRE = "Rien à ranger pour l'instant : indique d'abord le dossier de ton OS Copywriting dans Réglages (page d'accueil de l'app)."
PLANTE = "Le rangement a planté : reclique sur le bouton du swipe."
RECLIQUER = "Reclique sur le bouton du swipe pour réessayer."
# La liste des vidéos (videos.json) est cassée : le message de `EN.ListeIllisible` (« ne supprime rien… ») ne suffit pas
# ici, il faut dire ce que le rangement fait sans elles. Reclique ne répare rien tant que la liste n'est pas réparée.
VIDEOS_ILLISIBLES = ("La liste de tes vidéos est illisible : le rangement continue sans elles, et la fiche "
                     "n'a pas « Mes vidéos » cette fois. Tes vidéos sont toujours sur ce Mac : demande à Claude "
                     "de réparer la liste, puis reclique sur le bouton du swipe.")

# Les rangements qui tournent, en mémoire : une analyse n'y figure qu'une fois (le verrou, par analyse).
_VERROU = threading.Lock()
_EN_COURS = set()


# ---------------------------------------------------------------- l'état, dans meta.json

def etat_swipe(ident, **champs):
    """Fusionne `champs` dans `meta["swipe"]` et rend l'état à jour. `fiche` est fusionné clé par clé
    (écrire `fiche={"erreur": ""}` garde le `slug`) ; les autres champs sont remplacés. Le verrou de meta.json est
    gardé du début à la fin : le pipeline d'analyse écrit le même fichier."""
    with P.VERROU_META:
        meta = P.lire_json(P.dossier(ident) / "meta.json", {})
        swipe = dict(meta.get("swipe") or {})
        for cle, valeur in champs.items():
            if cle == "fiche" and isinstance(valeur, dict):
                swipe[cle] = {**(swipe.get(cle) or {}), **valeur}
            else:
                swipe[cle] = valeur
        P.maj_meta(ident, swipe=swipe)
        return swipe


def _raison(e):
    """Le message d'une exception sur une seule ligne, sans traceback (les messages de l'app sont déjà en français)."""
    return (" ".join(str(e).split()) or type(e).__name__)[:400]


def _phrase(raison):
    return raison.rstrip(" .") + "."


# ---------------------------------------------------------------- les deux fichiers

def pdf_swipe(ident, port):
    """La fiche annotée en PDF (`data/<ident>/fiches/fiche-swipe.pdf`), imprimée par Chrome depuis la page de
    la fiche, que le serveur de l'app sert sur `port`. Les images des commentaires sont prêtes avant."""
    d = P.dossier(ident)
    notes = P.lire_notes(ident)
    for c in notes.get("commentaires", []):
        P.image_a(ident, float(c.get("t", 0)))
    (d / "fiches").mkdir(exist_ok=True)
    sortie = d / "fiches" / "fiche-swipe.pdf"
    sortie.unlink(missing_ok=True)  # sinon l'ancien PDF passerait pour le nouveau si Chrome échoue
    return P.imprimer_pdf(f"http://127.0.0.1:{port}/fiche/{ident}?impression=1", sortie)


# ---------------------------------------------------------------- l'enchaînement

def destination():
    """Le dossier de l'OS Copywriting que les réglages donnent, ou None."""
    return R.dossier_os()


def ranger(ident, port, racine=None, appel=None):
    """Range l'analyse `ident` dans l'OS Copywriting (`racine`, ou le dossier des réglages), en écrivant sa progression
    dans `meta["swipe"]`. `appel` remplace `claude -p` pour le résumé.

    Ne lève pas pour un échec d'étape : chaque échec s'écrit dans l'état. Seul un défaut inattendu remonte
    (c'est `lancer_rangement` qui le range en `erreur`)."""
    d = P.dossier(ident)
    meta = P.lire_json(d / "meta.json", {})
    transcript = P.lire_json(d / "transcript.json")
    notes = P.lire_notes(ident)
    rem = SR.remarques(transcript, notes)
    landing, erreur_landing = LA.contenu_de(ident, notes)   # None sans landing (ou illisible) : alors la fiche n'en dit rien
    avant = meta.get("swipe") or {}
    racine = racine or destination()
    slug = (avant.get("fiche") or {}).get("slug") or None
    try:
        prises, erreur_videos = EN.gardees(ident), None   # lues une seule fois : une prise gardée pendant le rangement part au suivant
    except Exception as e:  # noqa: BLE001 — un souci de vidéos ne doit pas casser le rangement de la fiche
        prises, erreur_videos = [], e

    avertissements = []

    def avertir(*messages):
        avertissements.extend(messages)
        etat_swipe(ident, avertissements=list(avertissements))

    # La fois précédente : ses avertissements et son erreur s'effacent, son slug reste.
    etat_swipe(ident, etape="pdf", detail="Fiche PDF", avertissements=[], fiche={"erreur": ""})
    if isinstance(erreur_videos, EN.ListeIllisible):  # après l'effacement des avertissements de la fois précédente
        avertir(VIDEOS_ILLISIBLES)
    elif erreur_videos is not None:
        avertir(f"Les vidéos gardées n'ont pas pu être lues ({_raison(erreur_videos)}) : le rangement continue sans "
                f"elles. {RECLIQUER}")
    if erreur_landing is not None:
        avertir("La landing n'a pas pu être lue : le rangement continue sans elle (le détail est dans le journal).")
    try:
        pdf = pdf_swipe(ident, port)
    except Exception as e:  # noqa: BLE001 — un PDF qui manque ne bloque pas le rangement
        pdf = None
        avertir(f"La fiche PDF n'a pas pu être faite ({_raison(e)}) : le rangement continue sans elle. {RECLIQUER}")

    etat_swipe(ident, etape="resume", detail="Résumé (Claude, environ 1 min)")
    try:
        resume = SR.generer_resume(ident, appel=appel, secteurs=list(SR.SECTEURS), marques=[])
    except Exception as e:  # noqa: BLE001 — sans résumé, il n'y a rien à ranger
        etat_swipe(ident, etape="erreur", detail=f"Le résumé n'a pas pu être fait ({_raison(e)}). {RECLIQUER}")
        return

    etat_swipe(ident, etape="fiche", detail="Fiche dans ton OS Copywriting")
    try:
        res = SO.ranger_os(ident, meta, resume, rem, transcript, pdf=pdf, racine=racine, slug=slug, videos=prises,
                           landing=landing)
    except Exception as e:  # noqa: BLE001
        etat_swipe(ident, etape="erreur", fiche={"erreur": f"Ton OS Copywriting n'a pas pu recevoir la fiche ({_raison(e)}). "
                                                           f"Vérifie que son dossier est accessible. {RECLIQUER}"},
                   detail=f"Rien n'a pu être rangé. {RECLIQUER}")
        return
    etat_swipe(ident, fiche={"slug": res["slug"], "chemin": res["chemin"], "erreur": ""})
    if res.get("avertissement"):
        avertir(res["avertissement"])
    etat_swipe(ident, etape="fini", detail="Rangé dans ton OS Copywriting.", range_le=time.strftime("%Y-%m-%dT%H:%M:%S"))


# ---------------------------------------------------------------- le lancement, un seul à la fois par analyse

def rangement_en_cours(ident):
    with _VERROU:
        return ident in _EN_COURS


def _tourner(ident, port):
    """Le fil du rangement : quoi qu'il arrive, le verrou de l'analyse est libéré à la fin, et un défaut
    inattendu finit en `erreur` (jamais un fil mort sans que la page le sache)."""
    try:
        ranger(ident, port)
    except Exception:  # noqa: BLE001
        traceback.print_exc()  # pour le journal du serveur ; l'état, lui, ne porte aucun détail technique
        try:
            etat_swipe(ident, etape="erreur", detail=PLANTE)
        except Exception:  # noqa: BLE001
            traceback.print_exc()
    finally:
        with _VERROU:
            _EN_COURS.discard(ident)


def lancer_rangement(ident, port):
    """Lance `ranger` dans un fil. Rend False, sans rien lancer, quand l'analyse a déjà un rangement en cours."""
    with _VERROU:
        if ident in _EN_COURS:
            return False
        _EN_COURS.add(ident)
    try:
        etat_swipe(ident, etape="pdf", detail="Fiche PDF")
        threading.Thread(target=_tourner, args=(ident, port), daemon=True).start()
    except BaseException:
        with _VERROU:
            _EN_COURS.discard(ident)
        raise
    return True
