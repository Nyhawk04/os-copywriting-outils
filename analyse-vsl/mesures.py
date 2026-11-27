"""Les mesures d'une VSL : des chiffres calculés sur le transcript et sur les instants du résumé, sans aucune IA.

Un fait (prix, garantie, appel à l'action) ne compte que s'il est daté (t >= 0 : t = -1 veut dire « non dit dans la
VSL »). Quand un instant ou la durée manque, la mesure vaut « - » : rien n'est inventé ni estimé.
"""
from swipe_resume import NON_DIT

MANQUE = "-"


def _nombre(v):
    """`v` quand c'est un vrai nombre, sinon None (un booléen n'en est pas un)."""
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v else None


def _pourcent(x):
    """Un nombre arrondi à l'unité, la moitié vers le haut (`round` arrondit 12,5 à 12)."""
    return int(x + 0.5)


def _part(debut, fin, duree):
    """La part de la VSL entre `debut` et `fin`, en % entier ; « - » quand l'un des trois manque ou sort de la VSL."""
    debut, fin = _nombre(debut), _nombre(fin)
    if duree is None or debut is None or fin is None or debut < 0 or fin < debut or fin > duree:
        return MANQUE
    return _pourcent((fin - debut) / duree * 100)


def _instant(fait):
    """L'instant où la VSL dit ce fait ; None quand elle ne le dit pas."""
    if not isinstance(fait, dict) or fait.get("valeur") == NON_DIT:
        return None
    t = _nombre(fait.get("t"))
    return t if t is not None and t >= 0 else None


def _avant(fait, duree):
    """La part de la VSL qui précède l'instant du fait ; « - » quand le fait n'est pas daté."""
    t = _instant(fait)
    return _part(0, t, duree) if t is not None else MANQUE


def mesurer(transcript, resume, duree):
    """Les mesures de la VSL, dans un dictionnaire :

        mots                 les mots de l'original, tous paragraphes ensemble
        duree                la durée en secondes
        mots_par_minute      le rythme de parole
        avant_appel_action   part de la VSL (en %) avant le premier appel à l'action
        avant_prix           id., avant le prix
        avant_garantie       id., avant la garantie
        etapes               [{"etape": nom, "part": % de la VSL}] dans l'ordre de la structure

    Chaque mesure qu'il manque de quoi calculer vaut « - » (`MANQUE`). Une `duree` absente, nulle ou négative
    rend tous les pourcentages et le rythme impossibles."""
    duree = _nombre(duree)
    duree = duree if duree is not None and duree > 0 else None
    mots = sum(len((p.get("texte") or "").split()) for p in (transcript or {}).get("paragraphes") or [])
    faits = (resume or {}).get("faits")
    faits = faits if isinstance(faits, dict) else {}
    structure = (resume or {}).get("structure")
    return {
        "mots": mots,
        "duree": duree if duree is not None else MANQUE,
        "mots_par_minute": _pourcent(mots / (duree / 60)) if duree is not None else MANQUE,
        "avant_appel_action": _avant(faits.get("appel_action"), duree),
        "avant_prix": _avant(faits.get("prix"), duree),
        "avant_garantie": _avant(faits.get("garantie"), duree),
        "etapes": [{"etape": e.get("etape"), "part": _part(e.get("debut"), e.get("fin"), duree)}
                   for e in structure if isinstance(e, dict)] if isinstance(structure, list) else [],
    }
