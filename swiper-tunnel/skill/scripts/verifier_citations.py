#!/usr/bin/env python3
"""Vérifie que chaque citation « … » d'une fiche existe mot pour mot dans un ou
plusieurs bruts. Une citation resserrée (un « uh » retiré) ou inventée ne passe pas.

    python3 verifier_citations.py <fiche.md> <brut1.md> [brut2.md ...]

Les bruts sont ceux de `bruts/` (pages `.txt`, notes de vidéo, emails). Passe-les TOUS : un brut oublié fait crier le
contrôle sur des citations exactes.

Sortie : les citations absentes, puis un compte. Code de sortie 1 s'il en manque.
Une citation qui porte un crochet [ ] remplace un mot : elle est signalée à part et
jamais comptée comme vérifiée. Une citation qui porte une ellipse « … » coupe un
passage : chacun de ses fragments est cherché dans le brut, dans l'ordre, et elle
compte comme vérifiée seulement si tous s'y trouvent."""
import re, sys, unicodedata

def normaliser(t):
    t = unicodedata.normalize("NFKC", t)
    # Les bruts minutés portent un marqueur **[MM:SS]** en tête de paragraphe : une
    # citation qui enjambe deux paragraphes le contient, donc on le retire avant de
    # comparer (sinon des citations exactes seraient refusées à cause de lui).
    t = re.sub(r"\*\*\[\d{2,3}:\d\d\]\*\*\s*", "", t)
    t = t.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    t = t.replace("…", "").replace("—", "-")
    t = re.sub(r"\s+", " ", t)
    return t.strip().lower()

fiche = open(sys.argv[1], encoding="utf-8").read()
# Le corps d'une citation peut s'étaler sur plusieurs lignes de blockquote « > ».
fiche_plat = re.sub(r"\n\s*>\s?", " ", fiche)
bruts = " ".join(normaliser(open(p, encoding="utf-8").read()) for p in sys.argv[2:])
citations = re.findall(r"«\s*(.+?)\s*»", fiche_plat, re.S)

absentes, editees, ok = [], [], 0
for c in citations:
    if "[" in c or "]" in c:
        # Un crochet remplace un mot par un autre : ce que la fiche affiche n'a
        # jamais été prononcé tel quel, donc aucune comparaison n'est possible.
        editees.append(c); continue

    # La fiche referme parfois un guillemet droit après le point final (« …studies." ») :
    # ce guillemet est celui de la fiche, pas du brut.
    n = normaliser(c).rstrip(".,;:!?\"'")

    if "…" not in c:
        # Une citation de moins de 4 mots peut être un titre ou un mot isolé : on la
        # contrôle quand même, mais on ne s'étonne pas qu'elle soit fréquente.
        if n and n in bruts:
            ok += 1
        else:
            absentes.append(c)
        continue

    # Une ellipse peut appartenir à la SOURCE (l'objet « whoops… » est écrit comme ça) :
    # la normalisation la retire des deux côtés, donc la citation entière se retrouve
    # telle quelle. On essaie ça d'abord, sinon on croit à une coupure là où il n'y en a pas.
    if n and n in bruts:
        ok += 1
        continue

    # Une ellipse d'auteur coupe un passage : la citation entière est introuvable,
    # mais CHAQUE fragment de part et d'autre doit exister, et dans l'ordre.
    # Les classer « non contrôlées » laisserait passer sans aucune vérification
    # toute citation portant un « … » : une citation inventée y passerait inaperçue.
    fragments = [normaliser(f).rstrip(".,;:!?\"'") for f in c.split("…")]
    fragments = [f for f in fragments if len(f) >= 12]
    if not fragments:
        # Rien d'assez long pour être distinctif : on ne prétend pas l'avoir vérifiée.
        editees.append(c); continue
    curseur, complet = 0, True
    for f in fragments:
        pos = bruts.find(f, curseur)
        if pos < 0:
            complet = False
            break
        curseur = pos + len(f)
    if complet:
        ok += 1
    else:
        absentes.append(c)

for c in absentes:
    print(f"ABSENTE  « {c[:110]}{'…' if len(c) > 110 else ''} »")
for c in editees:
    print(f"ÉDITÉE   « {c[:110]} »  (crochets : non contrôlée)")
print(f"\n{ok} citation(s) retrouvée(s) mot pour mot · {len(absentes)} absente(s) · {len(editees)} éditée(s) non contrôlée(s)")
sys.exit(1 if absentes else 0)
