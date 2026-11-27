"""Données d'essai faites main pour les tests (rien n'est lu dans data/).

Les textes des trois paragraphes sont des textes d'essai ; les débuts et
fins sont arrondis pour que les tests restent lisibles (p1 à 0.0, p2 à 12.0, p3 à 30.0).
Les notes, les faits et l'analyse du résumé sont inventés pour les essais.
"""
import copy


def transcript_essai():
    return copy.deepcopy({
        "langue": "en",
        "langue_traduction": "fr",
        "paragraphes": [
            {
                "id": "p1", "debut": 0.0, "fin": 11.42,
                "texte": "Do you know what are the odds of you dying? One in one. That's guaranteed. "
                         "But what are the odds of there being someone else just like you? Zero. "
                         "The proof is on your finger.",
                "traduction": "Tu sais quelles sont tes chances de mourir ? Une sur une. C'est garanti. "
                              "Mais quelles sont les chances qu'il existe quelqu'un d'autre exactement comme toi ? "
                              "Zéro. La preuve est sur ton doigt.",
                "segments": [
                    {"debut": 0.0, "fin": 1.8, "texte": "Do you know what are the odds of you dying?"},
                    {"debut": 2.4, "fin": 4.78, "texte": "One in one. That's guaranteed."},
                    {"debut": 5.22, "fin": 8.04, "texte": "But what are the odds of there being someone else just like you?"},
                    {"debut": 8.72, "fin": 11.42, "texte": "Zero. The proof is on your finger."},
                ],
            },
            {
                "id": "p2", "debut": 12.0, "fin": 25.82,
                "texte": "Out of the 117 million people born on this planet, no one had the same fingerprint as you. "
                         "It's one of a kind. But it's not just your fingerprint. "
                         "There's something else inside you, just as unique.",
                "traduction": "Sur les 117 millions de personnes nées sur cette planète, personne n'a eu la même "
                              "empreinte digitale que toi. Elle est unique. Mais il n'y a pas que ton empreinte "
                              "digitale. Il y a autre chose en toi, tout aussi unique.",
                "segments": [
                    {"debut": 12.0, "fin": 15.74, "texte": "Out of the 117 million people born on this planet,"},
                    {"debut": 16.14, "fin": 18.36, "texte": "no one had the same fingerprint as you."},
                    {"debut": 18.72, "fin": 19.9, "texte": "It's one of a kind."},
                    {"debut": 20.36, "fin": 22.28, "texte": "But it's not just your fingerprint."},
                    {"debut": 22.64, "fin": 25.82, "texte": "There's something else inside you, just as unique."},
                ],
            },
            {
                "id": "p3", "debut": 30.0, "fin": 33.36,
                "texte": "The problem is, you just can't see it. "
                         "But just because you can't see something, doesn't mean it's not there.",
                "traduction": "Le problème, c'est que tu ne peux tout simplement pas le voir. "
                              "Mais ce n'est pas parce que tu ne peux pas voir quelque chose que ça n'existe pas.",
                "segments": [
                    {"debut": 30.0, "fin": 31.6, "texte": "The problem is, you just can't see it."},
                    {"debut": 31.6, "fin": 33.36, "texte": "But just because you can't see something, doesn't mean it's not there."},
                ],
            },
        ],
    })


def _morceau(transcript, pid, extrait):
    """Début et fin (en caractères) d'un extrait dans le texte original du paragraphe `pid`."""
    texte = next(p for p in transcript["paragraphes"] if p["id"] == pid)["texte"]
    debut = texte.index(extrait)
    return debut, debut + len(extrait)


def notes_essai():
    """Un commentaire à 50 s ; un passage de deux morceaux sur p2:o dont seul le 2e a une note ;
    une note posée sur p1 ; un trait (dessin) et un texte vide, qui ne sont pas des remarques."""
    t = transcript_essai()
    d1, f1 = _morceau(t, "p2", "no one had the same fingerprint as you.")
    d2, f2 = _morceau(t, "p2", "It's one of a kind.")
    return {
        "commentaires": [
            {"id": "c1", "t": 50, "texte": "Le prix arrive ici, après toute la preuve."},
        ],
        "surlignages": [
            {"id": "s1", "groupe": "g1", "cellule": "p2:o", "debut": d1, "fin": f1,
             "couleur": "jaune", "style": "surligne", "note": ""},
            {"id": "s2", "groupe": "g1", "cellule": "p2:o", "debut": d2, "fin": f2,
             "couleur": "jaune", "style": "surligne", "note": "Preuve concrète : l'empreinte digitale."},
        ],
        "objets": [
            {"id": "o1", "type": "note", "ancre": "p1", "dy": 12, "texte": "Ouverture par la mort : choc immédiat."},
            {"id": "o2", "type": "trait", "ancre": "p2", "dy": 30, "texte": ""},
            {"id": "o3", "type": "texte", "ancre": "p3", "dy": 5, "texte": "   "},
        ],
    }


def meta_essai():
    return {
        "id": "essai",
        "url": "https://x.com/marqueessai/status/2114764112895037679?s=20",
        "titre": "Marque Essai is officially live",
        "auteur": "Marque Essai",
        "description": "",
        "publiee": "20261026",
        "duree": 184.7,
        "langue": "en",
        "etape": "pret",
        "cree": "2026-11-19T10:11:39",
    }


def resume_essai():
    """Un résumé tel que le rendra le modèle : une formule réelle, une inventée (absente du
    transcript) et une dont le timecode sort de la durée de la vidéo."""
    return copy.deepcopy({
        "titre_court": "Marque Essai : zone of genius",
        "faits": {
            "marque": {"valeur": "Marque Essai", "t": 35.0},
            "offre": {"valeur": "Programme e-commerce en ligne", "t": 40.0},
            "prix": {"valeur": "non dit dans la VSL", "t": -1},
            "garantie": {"valeur": "non dit dans la VSL", "t": -1},
            "duree_offre": {"valeur": "non dit dans la VSL", "t": -1},
            "appel_action": {"valeur": "Rejoins le programme", "t": 180.0},
        },
        "analyse": {
            "thematique": "Unicité personnelle comme point d'entrée vers l'e-commerce.",
            "secteur": "Formation e-commerce",
            "mecanisme": "Le talent invisible : une qualité unique que la personne ne voit pas encore.",
            "angle": "Tu as quelque chose d'unique en toi, et on t'aide à le révéler.",
            "cible": "Débutants qui doutent de leur valeur.",
        },
        "tags": ["e-commerce", "unicité", "formation"],
        "secteurs": ["E-commerce", "Formation"],
        "structure": [
            {"debut": 0.0, "fin": 11.42, "etape": "Accroche", "resume": "Question sur la mort, puis l'unicité des empreintes."},
            {"debut": 12.0, "fin": 25.82, "etape": "Preuve", "resume": "Chiffre mondial et empreinte unique, puis 'quelque chose d'autre'."},
            {"debut": 30.0, "fin": 33.36, "etape": "Tension", "resume": "Tu ne le vois pas, mais ça existe."},
        ],
        "formules": [
            {"t": 2.4, "original": "One in one. That's guaranteed.",
             "traduction": "Une sur une. C'est garanti.",
             "pourquoi": "Une évidence énoncée avec calme, qui installe le ton."},
            {"t": 20.0, "original": "Join thousands of students already making six figures.",
             "traduction": "Rejoins des milliers d'élèves qui gagnent déjà six chiffres.",
             "pourquoi": "Formule inventée : elle n'est pas dans le transcript."},
            {"t": 999, "original": "Zero. The proof is on your finger.",
             "traduction": "Zéro. La preuve est sur ton doigt.",
             "pourquoi": "Phrase réelle, mais son timecode sort de la durée de la vidéo."},
        ],
        "pourquoi_ca_marche": "L'ouverture par la mort crée un choc, puis l'empreinte rend l'unicité tangible.",
        "a_imiter_quand": "Quand la cible doute de sa valeur et qu'il faut la rendre tangible.",
        # recopiés mot pour mot (ou presque : le contrôle ne regarde ni la casse ni la ponctuation) des remarques de notes_essai()
        "a_reprendre": [
            {"t": 0.0, "texte": "Ouverture par la mort : choc immédiat."},
            {"t": 12.0, "texte": "Preuve concrète : l'empreinte digitale."},
        ],
        "a_eviter": [],
        "decisions": [{"t": 50, "texte": "Le prix arrive ici"}],
    })


def landing_essai():
    """Le landing.json d'une capture : 6 lignes de texte rangées volontairement dans le désordre (l'ordre de lecture
    n'est pas l'ordre du fichier), dont deux sur la même ligne visuelle (4 et 1, à 1 px d'écart), sur deux pages.
    Lecture : le titre ; « Le programme… change ta vie. » avec la ligne qui suit (même paragraphe) ; le prix, un
    paragraphe à part ; puis, sur la page 2, la garantie (avec un emoji hors du plan de base : 2 unités en JavaScript)."""
    return copy.deepcopy({
        "url": "https://exemple.com/zone-de-genie",
        "titre": "Zone de génie",
        "largeur": 1280,
        "tronquee": False,
        "pages": [{"h": 900}, {"h": 700}],
        "textes": [
            {"page": 0, "x": 40, "y": 160, "l": 400, "h": 16, "texte": "Seulement 97 € une fois."},                  # 0
            {"page": 0, "x": 345, "y": 81, "l": 200, "h": 16, "texte": "change ta vie."},                             # 1
            {"page": 0, "x": 40, "y": 20, "l": 600, "h": 40, "texte": "Retrouve ta zone de génie"},                   # 2
            {"page": 1, "x": 40, "y": 30, "l": 500, "h": 16, "texte": "Garantie 30 jours satisfait ou remboursé 🔥"},  # 3
            {"page": 0, "x": 40, "y": 80, "l": 300, "h": 16, "texte": "Le programme en ligne qui"},                   # 4
            {"page": 0, "x": 40, "y": 100, "l": 500, "h": 16, "texte": "Rejoins 5 000 élèves aujourd'hui."},          # 5
        ],
    })


def texte_landing_essai():
    """Le texte de la landing d'essai tel que `landing.contenu` doit le rendre : les blocs séparés par une ligne vide."""
    return ("Retrouve ta zone de génie\n\n"
            "Le programme en ligne qui change ta vie.\nRejoins 5 000 élèves aujourd'hui.\n\n"
            "Seulement 97 € une fois.\n\n"
            "Garantie 30 jours satisfait ou remboursé 🔥")


def notes_landing_essai():
    """Les notes d'essai plus des annotations de la landing : un passage (avec note) sur la ligne 4, un passage sans note
    sur la ligne 3 (positions en unités UTF-16, comme le navigateur les écrit : l'emoji en vaut 2), une note sur la ligne
    du prix (0) et un texte posé en haut de la page 2."""
    notes = notes_essai()
    garantie = "Garantie 30 jours satisfait ou remboursé 🔥"
    debut = garantie.index("remboursé")
    notes["surlignages"] += [
        {"id": "s3", "cellule": "lt4:o", "debut": 3, "fin": 12, "couleur": "jaune", "style": "surligne",
         "note": "Promesse floue"},
        {"id": "s4", "cellule": "lt3:o", "debut": debut, "fin": len(garantie) + 1, "couleur": "jaune",
         "style": "surligne", "note": ""},
    ]
    notes["objets"] += [
        {"id": "o7", "type": "note", "ancre": "lt0", "dy": 3, "texte": "Prix bas, à comparer à la VSL."},
        {"id": "o8", "type": "texte", "ancre": "lp2", "dy": 8, "texte": "La garantie est tout en bas."},
        {"id": "o9", "type": "trait", "ancre": "lt0", "dy": 9, "texte": ""},
    ]
    return notes


def resume_avec_landing():
    """Le résumé d'essai tel que le modèle le rend quand la landing est donnée : en plus, le champ `landing`."""
    resume = resume_essai()
    resume["landing"] = {"promesse": "Le programme en ligne qui change ta vie.",
                         "prix": "Seulement 97 € une fois.",
                         "garantie": "Garantie 30 jours satisfait ou remboursé",
                         "preuves": "Rejoins 5 000 élèves aujourd'hui."}
    return resume
