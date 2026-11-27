"""La fiche d'une VSL analysée : ce qu'on écrit dans `<ton OS Copywriting>/a-moi/swipe-vsl/<slug>/` (la fiche, le
transcript minuté, le texte de la landing s'il y en a une, le PDF annoté) et la ligne qui l'annonce dans
`a-moi/swipe-vsl/INDEX.md`. Le dossier `a-moi/` est le tien : les mises à jour de l'OS Copywriting n'y touchent jamais.

Les fonctions `rendre_*` et `ligne_index` ne font que fabriquer du texte. Seules `maj_index` et
`ranger_os` écrivent sur le disque, toujours d'un coup (fichier `.tmp` puis remplacement), et
`chercher_meme_lien` lit : rien d'autre n'est jamais modifié dans ton OS. La zone « Mes ajouts » d'une
fiche déjà rangée est à toi : l'app ne la réécrit jamais. Les vidéos des prises ne sont jamais copiées dans ton OS
(trop lourdes) : la fiche ne fait que les lister, avec leur chemin sur le Mac. Leur transcription, qui est
du texte, y va : `prise-<n>.md` à côté de la fiche, liée depuis sa ligne de « Mes vidéos ».
"""
import datetime
import re
import shutil
import threading
import time
import unicodedata
import uuid
from pathlib import Path
from urllib.parse import quote, urlsplit

import mesures as M
import pipeline as P
import reglages as R
from swipe_resume import NON_DIT, remarques, secteurs_du_resume, tc  # noqa: F401  (réexportés : les autres modules lisent swipe_os.tc)

DOSSIER_FICHES = Path("a-moi") / "swipe-vsl"   # dans ton OS Copywriting ; les mises à jour de l'OS n'y touchent jamais
MARQUEUR = "## Mes ajouts"
AVERTISSEMENT_SANS_MARQUEUR = ("La fiche n'a plus son titre « Mes ajouts » : elle n'a pas été mise à jour. "
                               "Remets le titre ## Mes ajouts à la fin de fiche.md pour que l'app la mette à jour.")

FAITS = (("marque", "Marque"), ("offre", "Offre"), ("prix", "Prix"), ("garantie", "Garantie"),
         ("duree_offre", "Durée de l'offre"), ("appel_action", "Appel à l'action"))
ANALYSE = (("thematique", "Thématique"), ("secteur", "Secteur"), ("mecanisme", "Mécanisme"),
           ("angle", "Angle"), ("cible", "Cible"))
LIBELLES_REMARQUES = {"commentaire": "Commentaire vidéo", "note": "Note posée", "texte": "Texte sur la page"}
# Les trois listes de remarques recopiées, dans l'ordre où la fiche les montre (au-dessus des formules).
SECTIONS_REMARQUES = (("a_reprendre", "À reprendre"), ("a_eviter", "À éviter"), ("decisions", "Mes décisions"))
# Dans « Fiche technique », ce que la landing dit du même sujet que la VSL ; les deux autres champs ont leur propre ligne.
FAITS_DE_LA_PAGE = {"prix": "prix", "garantie": "garantie"}
LIGNES_DE_LA_PAGE = (("promesse", "Promesse de la page"), ("preuves", "Preuves sur la page"))

# Une ligne de la table de l'INDEX : « | `fiche` | type | … » (les lignes en lien [x](x) n'en sont pas).
_LIGNE_TABLE = re.compile(r"^\| `([^`]+)` \| ([^|]*?) \|")


# ---------------------------------------------------------------- petits outils de mise en forme

def _ligne(texte):
    """Le texte sur une seule ligne : les retours à la ligne deviennent des espaces."""
    return re.sub(r"\s*[\r\n]+\s*", " ", str(texte if texte is not None else "")).strip()


def _cellule(texte):
    """Le texte d'une cellule de tableau : une seule ligne, et les « | » deviennent « / »."""
    return _ligne(texte).replace("|", "/")


def _champ(nom, valeur):
    """Un champ du frontmatter ; les valeurs longues vont en bloc replié `>-`, comme dans les fiches du swipe."""
    valeur = _ligne(valeur)
    return f"{nom}: >-\n  {valeur}" if valeur else f'{nom}: ""'


def _jour(texte):
    """« 20261026 » ou « 2026-10-26T10:11:39 » en « 26/10/2026 » ; None quand ce n'est pas une date."""
    m = re.match(r"(\d{4})-?(\d{2})-?(\d{2})", str(texte or ""))
    if not m:
        return None
    try:
        datetime.date(int(m[1]), int(m[2]), int(m[3]))
    except ValueError:
        return None
    return f"{m[3]}/{m[2]}/{m[1]}"


def _duree(secondes):
    """« 3 min 04 » pour 184,7 secondes ; vide quand la durée est inconnue."""
    try:
        total = int(secondes)
    except (TypeError, ValueError):
        return ""
    return f"{total // 60} min {total % 60:02d}" if total > 0 else ""


def _tableau(entetes, lignes):
    sortie = ["| " + " | ".join(entetes) + " |", "|" + "---|" * len(entetes)]
    sortie += ["| " + " | ".join(_cellule(c) for c in ligne) + " |" for ligne in lignes]
    return "\n".join(sortie)


def _moment(fait):
    """Le moment où un fait est dit ; « - » quand la VSL ne le dit pas."""
    t = fait.get("t")
    if fait.get("valeur") == NON_DIT or isinstance(t, bool) or not isinstance(t, (int, float)) or t < 0:
        return "-"
    return tc(t)


def _remarque(r):
    """Une remarque de l'utilisateur recopiée telle quelle, avec son timecode."""
    t = tc(r["t"])
    texte = (r.get("texte") or "").replace("\n", "\n  ")  # le retrait garde la suite dans la même puce
    if r["genre"] == "passage":
        return f"- **[{t}] Passage** « {_ligne(r.get('citation'))} »" + (f" : {texte}" if texte else "")
    return f"- **[{t}] {LIBELLES_REMARQUES[r['genre']]}** : {texte}"


def lignes_mesures(m):
    """Les lignes de la table « Mesures » (`(mesure, valeur)`), faites des chiffres de `mesures.mesurer` : la fiche
    les reprend telles quelles. Une valeur que la VSL ne permet pas de calculer reste « - »."""
    part = lambda v: f"{v} %" if isinstance(v, int) else str(v)
    return ([("Durée de la VSL", _duree(m["duree"]) or "-"), ("Mots", str(m["mots"])),
             ("Mots par minute", str(m["mots_par_minute"])),
             ("Part de la VSL avant le premier appel à l'action", part(m["avant_appel_action"])),
             ("Part de la VSL avant le prix", part(m["avant_prix"])),
             ("Part de la VSL avant la garantie", part(m["avant_garantie"]))]
            + [(f"Durée de l'étape « {_ligne(e['etape'])} »", part(e["part"])) for e in m["etapes"]])


def citations(resume, cle):
    """Les éléments `{t, texte}` d'une des listes tirées des remarques (`a_reprendre`, `a_eviter`, `decisions`), de quoi
    écrire chacun comme `[mm:ss] « texte »`. Un résumé sans la liste, ou abîmé, n'en donne aucune : jamais une erreur."""
    valeurs = resume.get(cle)
    sortie = []
    for e in valeurs if isinstance(valeurs, list) else []:
        texte = _ligne(e.get("texte")) if isinstance(e, dict) and isinstance(e.get("texte"), str) else ""
        if texte:
            t = e.get("t")
            sortie.append((tc(t if isinstance(t, (int, float)) and not isinstance(t, bool) else 0), texte))
    return sortie


def texte_annotation(a):
    """Une annotation de la landing (`landing.contenu`) : `(repère, suite)`. « [page 2] Passage » puis « « citation » :
    ce que l'utilisateur a écrit » ; une note posée en haut d'une page n'a pas de citation, elle le dit. Même forme
    que `_remarque`, à la page près : la fiche met le repère en gras."""
    libelle = "Passage" if a["genre"] == "passage" else LIBELLES_REMARQUES[a["genre"]]
    citation = _ligne(a.get("citation"))
    suite = f" « {citation} »" if citation else " (haut de la page)"
    if a.get("texte"):
        suite += f" : {a['texte']}"
    return f"[page {a['page']}] {libelle}", suite


def _dossier_data():
    """Le dossier des analyses, tel que la fiche l'écrit : depuis « ~ » quand il est dans ton dossier personnel."""
    data = P.ICI / "data"
    if data.is_relative_to(Path.home()):
        return "~/" + data.relative_to(Path.home()).as_posix()
    return str(data)


def nom_prise(n):
    """Le fichier de la transcription d'une prise, à côté de la fiche."""
    return f"prise-{n}.md"


def _ligne_video(v, ident):
    """Une prise gardée : son titre (sur une seule ligne), sa durée quand elle est connue, le chemin de son fichier
    sur le Mac, le lien de sa transcription quand elle en a une (`v["transcription"]` : le texte, écrit par
    `ranger_os` dans `prise-<n>.md`). Le chemin est celui de `_dossier_data`, comme la ligne « copie locale » de l'encart."""
    chemin = f"{_dossier_data()}/{ident}/videos/{v['n']}/{Path(v['chemin']).name}"
    morceaux = [f"**{_ligne(v['titre'])}**", _duree(v.get("duree")), f"`{chemin}`"]
    if v.get("transcription"):
        morceaux.append(f"[transcription]({nom_prise(v['n'])})")
    return "- " + " · ".join(m for m in morceaux if m)


# ---------------------------------------------------------------- les textes

def rendre_fiche(meta, resume, rem, ident, voir_aussi, avec_pdf=True, videos=(), landing=None, transcript=None):
    """La fiche `fiche.md` : un frontmatter, l'analyse, tes remarques, puis ta zone « Mes ajouts ».

    `resume` est le résumé de `swipe_resume.generer_resume`, `rem` les remarques de l'utilisateur,
    `voir_aussi` le chemin (relatif à `a-moi/swipe-vsl/`) d'une autre fiche qui a le même lien source, ou None.
    `avec_pdf=False` retire de l'encart la mention du PDF quand il n'y en a pas. `videos` est le retour de
    `enregistrements.gardees` : s'il y a des prises gardées, une partie « ## Mes vidéos » les liste juste avant
    « ## Mes ajouts » (toutes).
    `landing` est le retour de `landing.contenu` : quand il y en a une, la fiche renvoie vers `landing.md`, ajoute à la
    « Fiche technique » la colonne « Ce que dit la page » et liste les annotations de l'utilisateur ; sans landing, rien de
    cela n'apparaît. `transcript` (celui de l'analyse) sert aux mesures : sans lui, la table « Mesures » n'est pas écrite.
    Une liste « À reprendre », « À éviter » ou « Mes décisions » vide, absente ou abîmée n'a pas de titre.
    """
    analyse = resume.get("analyse") or {}
    analysee = _jour(meta.get("cree")) or time.strftime("%d/%m/%Y")
    publiee = _jour(meta.get("publiee")) or analysee
    auteur_et_lien = ", ".join(x for x in (meta.get("auteur"), meta.get("url")) if x)
    source = " · ".join(x for x in (auteur_et_lien, f"analysée dans l'app Analyse VSL le {analysee}") if x)
    titre = _ligne(resume.get("titre_court") or meta.get("titre") or "VSL")

    frontmatter = "\n".join([
        "---", "type: video-vsl",
        _champ("thematique", analyse.get("thematique")),
        _champ("secteur", analyse.get("secteur")),
        _champ("mecanisme", analyse.get("mecanisme")),
        "statut: inspiration",
        _champ("source", source),
        f"date: {publiee}",
        "---"])

    pieces = ["Transcript minuté : [transcript.md](transcript.md)."]
    if landing:
        pieces.append("Texte de la landing : [landing.md](landing.md).")
    if avec_pdf:
        pieces.append("Fiche annotée : [fiche-annotee.pdf](fiche-annotee.pdf).")
    pieces.append(f"Source : {meta.get('url') or 'aucune adresse'}.")
    pieces.append(f"Vidéo : copie locale `{_dossier_data()}/{ident}/video.mp4` (hors de ton OS).")
    encart = ["> " + " ".join(pieces)]
    if voir_aussi:
        encart.append(f"> Voir aussi : [{voir_aussi}](../{quote(voir_aussi, safe='/')}) a le même lien source.")

    faits = resume.get("faits") or {}
    page = resume.get("landing") if isinstance(resume.get("landing"), dict) else {}
    de_la_page = lambda cle: page.get(cle) if isinstance(page.get(cle), str) and page[cle].strip() else "-"
    lignes_faits = []
    for cle, nom in FAITS:
        fait = faits.get(cle) or {}
        ligne = [nom, fait.get("valeur") or NON_DIT, _moment(fait)]
        if landing:   # la colonne de la page se glisse avant « Moment »
            ligne.insert(2, de_la_page(FAITS_DE_LA_PAGE[cle]) if cle in FAITS_DE_LA_PAGE else "-")
        lignes_faits.append(ligne)
    if landing:       # ce que la VSL n'a pas de champ pour dire
        lignes_faits += [(nom, "-", de_la_page(cle), "-") for cle, nom in LIGNES_DE_LA_PAGE]
    entetes_faits = ("Champ", "Ce que dit la VSL", "Ce que dit la page", "Moment") if landing \
        else ("Champ", "Ce que dit la VSL", "Moment")

    lignes_analyse = [(nom, analyse.get(cle)) for cle, nom in ANALYSE]
    tags = secteurs_du_resume(resume)
    if tags:  # les tags de secteur, en plus du texte du champ « Secteur »
        lignes_analyse.append(("Tags secteur", ", ".join(tags)))

    structure = [(tc(e.get("debut")), tc(e.get("fin")), e.get("etape"), e.get("resume"))
                 for e in resume.get("structure") or []]

    sections_remarques = []   # À reprendre, À éviter, Mes décisions : celles qui ont des éléments
    for cle, titre_section in SECTIONS_REMARQUES:
        elements = citations(resume, cle)
        if elements:
            sections_remarques += [f"### {titre_section}", "\n".join(f"- **[{t}]** « {texte} »" for t, texte in elements)]

    mesures = M.mesurer(transcript, resume, meta.get("duree")) if transcript is not None else None
    annotations = []
    for a in landing["annotations"] if landing else []:
        repere, suite = texte_annotation(a)
        annotations.append(f"- **{repere}**" + suite.replace("\n", "\n  "))   # le retrait garde la suite dans la même puce

    # un champ vidé par le contrôle des phrases (ou absent d'un vieux résumé) n'a pas de titre sans texte
    champ = lambda cle: resume[cle].strip() if isinstance(resume.get(cle), str) else ""
    pourquoi, a_imiter = champ("pourquoi_ca_marche"), champ("a_imiter_quand")

    formules = []
    for f in resume.get("formules") or []:
        formules.append(f"- **[{tc(f.get('t'))}]** « {_ligne(f.get('original'))} »")
        if _ligne(f.get("traduction")):
            formules.append(f"  - Traduction : {_ligne(f.get('traduction'))}")
        if _ligne(f.get("pourquoi")):
            formules.append(f"  - Pourquoi : {_ligne(f.get('pourquoi'))}")

    blocs = [
        frontmatter,
        f"<!-- analyse: {ident} -->",
        f"# Swipe : {titre}",
        "\n>\n".join(encart),  # une ligne `>` vide entre les deux : sinon l'encart se lit comme un seul paragraphe
        *(["## Pourquoi ça marche (2-3 lignes)", pourquoi] if pourquoi else []),
        *(["## À imiter quand", a_imiter] if a_imiter else []),
        "## Le contenu",
        "### Fiche technique",
        _tableau(entetes_faits, lignes_faits),
        _tableau(("Champ", "Analyse"), lignes_analyse),
        *(["### Mesures", _tableau(("Mesure", "Valeur"), lignes_mesures(mesures))] if mesures else []),
        "### Structure minutée",
        _tableau(("Début", "Fin", "Étape", "Ce qui s'y passe"), structure),
        *sections_remarques,
        "### Formules à reprendre",
        "\n".join(formules) or "Aucune formule retenue.",
        f"### {R.titre_remarques()}",
        "\n".join(_remarque(r) for r in rem) or "Aucune remarque dans l'analyse.",
        *(["### Mes annotations de la landing", "\n".join(annotations)] if annotations else []),
        *(["## Mes vidéos", "\n".join(_ligne_video(v, ident) for v in videos)] if videos else []),
        MARQUEUR,
        "<!-- Zone libre : l'app ne réécrit jamais cette section. -->",
    ]
    return "\n\n".join(blocs) + "\n"


def _marqueur(texte):
    """L'emplacement de la ligne « ## Mes ajouts » dans un texte (un objet `re.Match`), ou None."""
    return re.search(rf"^{re.escape(MARQUEUR)}[ \t]*$", texte, re.M)


def _frontmatter(texte):
    return re.match(r"---\n(.*?)\n---", texte, re.S)


def fusionner_fiche(nouvelle, ancienne):
    """La fiche refaite, avec ce qui est à l'utilisateur dans l'ancienne : tout ce qui suit « ## Mes ajouts »,
    et son `statut:` quand il n'est plus « inspiration ». Le reste vient de la nouvelle.

    Une ancienne fiche qui n'a plus la ligne « ## Mes ajouts » est rendue telle quelle : on ne sait plus
    où finit ce que l'app a écrit et où commence ce que l'utilisateur a écrit, donc on ne touche à rien."""
    if ancienne is None:
        return nouvelle
    dans_nouvelle, dans_ancienne = _marqueur(nouvelle), _marqueur(ancienne)
    if not (dans_nouvelle and dans_ancienne):
        return ancienne
    resultat = nouvelle[:dans_nouvelle.end()] + ancienne[dans_ancienne.end():]

    entete_ancienne = _frontmatter(ancienne)
    statut = re.search(r"^statut:[ \t]*(.+?)[ \t]*$", entete_ancienne.group(1), re.M) if entete_ancienne else None
    entete = _frontmatter(resultat)
    if statut and statut.group(1) != "inspiration" and entete:
        corps = re.sub(r"^statut:.*$", lambda _: f"statut: {statut.group(1)}", entete.group(1),
                       count=1, flags=re.M)
        resultat = "---\n" + corps + resultat[entete.end(1):]
    return resultat


def rendre_transcript(meta, transcript):
    """Le transcript minuté `transcript.md` : un bloc `## [mm:ss → mm:ss]` par paragraphe, l'original
    (`**EN**`) puis sa traduction (`**FR**`, absente quand le paragraphe n'en a pas)."""
    langue = (transcript.get("langue") or meta.get("langue") or "en").upper()
    langue_traduction = (transcript.get("langue_traduction") or "fr").upper()
    infos = [x for x in (meta.get("auteur"), meta.get("url"), f"durée {tc(meta['duree'])}" if meta.get("duree") else "")
             if x]
    blocs = [f"# Transcript : {_ligne(meta.get('titre') or 'VSL')}"]
    if infos:
        blocs.append("> " + " · ".join(infos))
    for p in transcript.get("paragraphes", []):
        blocs.append(f"## [{tc(p.get('debut'))} → {tc(p.get('fin'))}]")
        blocs.append(f"**{langue}** {(p.get('texte') or '').strip()}")
        if (p.get("traduction") or "").strip():
            blocs.append(f"**{langue_traduction}** {p['traduction'].strip()}")
    return "\n\n".join(blocs) + "\n"


def rendre_landing(meta, landing):
    """Le texte de la landing, `landing.md` : le texte de la page de vente dans l'ordre de lecture, sans les images, un
    paragraphe par bloc. `landing` est le retour de `landing.contenu`. Ses annotations sont dans la fiche, pas ici."""
    titre = _ligne(landing.get("titre") or meta.get("titre") or "page de vente")
    infos = ["Texte de la page de vente, sans les images."]
    if landing.get("url"):
        infos.append(f"Source : {_ligne(landing['url'])}.")
    if landing.get("tronquee"):
        infos.append("La page était trop longue : la capture s'arrête avant sa fin.")
    infos.append("Fiche : [fiche.md](fiche.md).")
    return "\n\n".join([f"# Landing : {titre}", "> " + " ".join(infos), *landing["blocs"]]) + "\n"


# ---------------------------------------------------------------- l'INDEX du swipefile

def ligne_index(chemin_rel, resume):
    """La ligne de la table de l'INDEX pour une fiche : `| `<slug>/fiche.md` | video-vsl | … |`.
    La colonne « Secteur » porte les tags du résumé joints par « , » ; sans tag, le texte du champ « secteur »."""
    analyse = resume.get("analyse") or {}
    secteur = ", ".join(secteurs_du_resume(resume)) or analyse.get("secteur")
    cellules = [f"`{chemin_rel}`", "video-vsl"] + [_cellule(c) for c in (analyse.get("thematique"), secteur, analyse.get("mecanisme"))]
    return "| " + " | ".join(cellules) + " |"


def _inserer_dans_la_table(lignes, ligne):
    """Insère `ligne` dans la table de « ## La table », à sa place dans l'ordre (Type, Fiche) ;
    à la fin de la table si aucune ligne n'est plus grande. Modifie `lignes`."""
    m = _LIGNE_TABLE.match(ligne)
    if not m:
        raise ValueError("la ligne d'INDEX doit commencer par « | `fiche` | type | »")
    cle = (m.group(2), m.group(1))
    titre = next((i for i, l in enumerate(lignes) if l.strip() == "## La table"), None)
    debut = None
    if titre is not None:
        debut = next((i for i in range(titre + 1, len(lignes)) if lignes[i].startswith("|")), None)
    if debut is None:
        raise ValueError("la table « ## La table » est introuvable dans l'INDEX")
    fin = debut
    while fin < len(lignes) and lignes[fin].startswith("|"):
        fin += 1
    place = fin
    for i in range(debut, fin):
        autre = _LIGNE_TABLE.match(lignes[i])
        if autre and (autre.group(2), autre.group(1)) > cle:
            place = i
            break
    lignes.insert(place, ligne)


def _ecrire(chemin, texte):
    """Écrit d'un coup : jamais un fichier à moitié écrit, même si le Mac s'arrête en route.
    Le fichier voisin a un nom à lui : deux écritures en même temps ne se mélangent pas."""
    tmp = chemin.with_name(f"{chemin.name}.{uuid.uuid4().hex[:8]}.tmp")
    try:
        tmp.write_text(texte, encoding="utf-8")
        tmp.replace(chemin)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


_VERROU_INDEX = threading.Lock()  # deux rangements en même temps (deux onglets) ne réécrivent pas l'INDEX ensemble


ENTETE_INDEX = """# Mes VSL swipées

Cette table est tenue par l'app Analyse VSL : une ligne par fiche, mise à jour à chaque rangement.

## La table

| Fiche | Type | Thématique | Secteur | Mécanisme |
|---|---|---|---|---|
"""


def maj_index(index, ligne, chemin_rel):
    """Met la ligne d'une fiche dans l'INDEX : remplace celle qui porte déjà ce chemin, sinon l'insère à
    sa place triée. Le fichier est relu juste avant d'être réécrit, pour ne pas écraser une ligne
    qu'une autre session vient d'ajouter ; un verrou garde la lecture et l'écriture d'un seul tenant."""
    index = Path(index)
    with _VERROU_INDEX:
        if not index.exists():   # la première VSL rangée : l'app crée l'INDEX
            index.parent.mkdir(parents=True, exist_ok=True)
            _ecrire(index, ENTETE_INDEX)
        lignes = index.read_text(encoding="utf-8").split("\n")
        debut_de_ligne = f"| `{chemin_rel}` "
        place = next((i for i, l in enumerate(lignes) if l.startswith(debut_de_ligne)), None)
        if place is None:
            _inserer_dans_la_table(lignes, ligne)
        else:
            lignes[place] = ligne
        _ecrire(index, "\n".join(lignes))


# ---------------------------------------------------------------- une fiche qui a le même lien

def _cle_url(url):
    """L'adresse sans fragment, sans paramètres de requête et sans « / » final, pour comparer deux liens.
    Seul le paramètre `v` est gardé : sur YouTube (`watch?v=…`) il est la vidéo elle-même."""
    try:
        parties = urlsplit(url.strip())
    except ValueError:
        return None
    video = next((p for p in parties.query.split("&") if p.startswith("v=")), "")
    base = f"{parties.scheme}://{parties.netloc}{parties.path}".rstrip("/")
    return base + (f"?{video}" if video else "")


def _source(chemin):
    """La valeur de `source:` dans le frontmatter d'une fiche : sur la ligne, ou dans le bloc replié
    (`>-`) qui la suit. Lu ligne à ligne, et jamais plus loin que le frontmatter."""
    try:
        with open(chemin, encoding="utf-8", errors="replace") as f:
            if f.readline().strip() != "---":
                return ""
            valeur, dans_le_bloc = [], False
            for numero, ligne in enumerate(f):
                if numero > 200 or ligne.strip() == "---":
                    break
                if dans_le_bloc:
                    if ligne[:1] not in (" ", "\t"):
                        break
                    valeur.append(ligne.strip())
                elif ligne.startswith("source:"):
                    reste = ligne[len("source:"):].strip()
                    if reste not in (">", ">-", ">+", "|", "|-", "|+"):
                        return reste
                    dans_le_bloc = True
            return " ".join(valeur)
    except OSError:
        return ""


def chercher_meme_lien(racine, url, sauf=None):
    """Le chemin (relatif à `a-moi/swipe-vsl/`) d'une fiche déjà rangée dont le `source:` porte le même lien, ou None.

    La recherche ne regarde que les `.md` de `a-moi/swipe-vsl/` (sans suivre de lien
    symbolique) et ne lit que le frontmatter. `sauf` est le chemin d'une fiche à passer : celle qu'on
    est en train de réécrire."""
    cle = _cle_url(url) if url else None
    if not cle:
        return None
    base = Path(racine) / DOSSIER_FICHES
    if not base.is_dir():
        return None
    for chemin in sorted(base.rglob("*.md")):
        rel = chemin.relative_to(base)
        if chemin.is_symlink() or not chemin.is_file() or rel.as_posix() == sauf:
            continue
        for lien in re.findall(r"https?://[^\s\"'<>)\]]+", _source(chemin)):
            if _cle_url(lien.rstrip(".,;:·")) == cle:
                return rel.as_posix()
    return None


# ---------------------------------------------------------------- le rangement

def _analyse_de(fiche):
    """L'identifiant d'analyse porté par le premier commentaire d'une fiche (`<!-- analyse: … -->`), ou None."""
    try:
        with open(fiche, encoding="utf-8", errors="replace") as f:
            debut = f.read(16384)
    except OSError:
        return None
    commentaire = re.search(r"<!--(.*?)-->", debut, re.S)
    m = re.fullmatch(r"\s*analyse:\s*(\S+)\s*", commentaire.group(1)) if commentaire else None
    return m.group(1) if m else None


def _slug_ou_vide(texte):
    """Le slug d'un texte (60 caractères), ou une chaîne vide quand il n'en reste rien (`P.slug` rend alors « vsl »)."""
    lettres = unicodedata.normalize("NFKD", texte or "").encode("ascii", "ignore").decode()
    return P.slug(texte, 60) if re.search(r"[A-Za-z0-9]", lettres) else ""


def _slug_de_la_fiche(meta, resume):
    """Le slug de départ : celui du titre court (« Marque : sujet »), précédé de celui de l'auteur
    seulement quand il n'y est pas déjà ; sans titre court, le titre de la vidéo prend sa place."""
    auteur = _slug_ou_vide(meta.get("auteur"))
    titre = _slug_ou_vide(resume.get("titre_court")) or _slug_ou_vide(meta.get("titre"))
    if not titre:
        return auteur or "vsl"
    if auteur and titre != auteur and not titre.startswith(auteur + "-"):
        return P.slug(f"{auteur}-{titre}", 60)
    return titre


def _est_pris(dossier, ident):
    """Le dossier appartient à une autre analyse (ou n'est pas un dossier) ; un dossier sans fiche.md est libre."""
    if not dossier.exists():
        return False
    if dossier.is_dir() and not (dossier / "fiche.md").exists():
        return False
    return _analyse_de(dossier / "fiche.md") != ident


def _nouveau_slug(base, ident, meta, resume):
    """Le dossier de la fiche : le slug de départ (60 caractères au plus), suivi de -2, -3… quand le
    dossier est pris par une autre analyse. Une analyse déjà rangée retrouve le sien. Un dossier sans
    `fiche.md` (le reste d'un rangement raté) est libre : il n'est pas pris pour celui d'une autre analyse."""
    depart = _slug_de_la_fiche(meta, resume)
    candidat, n = depart, 1
    while _est_pris(base / candidat, ident):
        n += 1
        candidat = f"{depart}-{n}"
    return candidat


def ranger_os(ident, meta, resume, rem, transcript, pdf=None, racine=None, slug=None, videos=(), landing=None):
    """Range une analyse dans `<racine>/a-moi/swipe-vsl/<slug>/` : la fiche (fusionnée avec l'ancienne,
    dont « Mes ajouts » et le statut sont gardés), le transcript, le PDF s'il est fourni, puis la ligne
    d'INDEX. Rend `{"slug", "chemin"}`. Un `slug` reçu est réutilisé tel quel. `videos` (le retour de
    `enregistrements.gardees`) est listé dans la fiche : aucun fichier vidéo n'est copié dans ton OS, mais la transcription
    d'une prise qui en a une devient `prise-<n>.md`. `landing` (le retour
    de `landing.contenu`) donne en plus `landing.md`, à côté de la fiche, et ce que la fiche en dit.

    Quand l'ancienne fiche n'a plus son titre « ## Mes ajouts », elle reste intacte : le transcript, le PDF
    et l'INDEX sont mis à jour, et le résultat porte en plus la clé `"avertissement"` (un texte pour l'utilisateur)."""
    racine = Path(racine or R.dossier_os())
    base = racine / DOSSIER_FICHES
    if slug is None:
        slug = _nouveau_slug(base, ident, meta, resume)
    rel = f"{slug}/fiche.md"
    dossier = base / slug
    dossier.mkdir(parents=True, exist_ok=True)

    fiche = dossier / "fiche.md"
    ancienne = fiche.read_text(encoding="utf-8") if fiche.exists() else None
    avec_pdf = pdf is not None or (dossier / "fiche-annotee.pdf").exists()
    voir_aussi = chercher_meme_lien(racine, meta.get("url") or "", sauf=rel)
    avertissement = None
    if ancienne is not None and not _marqueur(ancienne):
        avertissement = AVERTISSEMENT_SANS_MARQUEUR  # la fiche reste telle que l'utilisateur l'a laissée
    else:
        # la fiche d'abord : elle porte le repère d'analyse, donc un rangement interrompu se reprend dans le même dossier
        _ecrire(fiche, fusionner_fiche(rendre_fiche(meta, resume, rem, ident, voir_aussi, avec_pdf, videos, landing, transcript),
                                       ancienne))
    _ecrire(dossier / "transcript.md", rendre_transcript(meta, transcript))
    if landing:
        _ecrire(dossier / "landing.md", rendre_landing(meta, landing))
    for v in videos:
        if v.get("transcription"):
            _ecrire(dossier / nom_prise(v["n"]), v["transcription"])
    if pdf is not None:
        tmp = dossier / "fiche-annotee.pdf.tmp"
        shutil.copyfile(pdf, tmp)
        tmp.replace(dossier / "fiche-annotee.pdf")
    maj_index(base / "INDEX.md", ligne_index(rel, resume), rel)
    resultat = {"slug": slug, "chemin": f"a-moi/swipe-vsl/{rel}"}
    if avertissement:
        resultat["avertissement"] = avertissement
    return resultat
