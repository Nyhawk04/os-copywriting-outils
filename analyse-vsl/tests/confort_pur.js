// Essai de static/confort.js : les décisions du confort de travail (quelle touche la page garde, quand le transcript
// défile, filtre et tri de la bibliothèque, Tab dans une fenêtre...), en fonctions pures : aucun navigateur, aucun réseau.
// Lancé par tests/test_confort.py (qui saute si `node` manque) ; à la main : `node tests/confort_pur.js`. Chaque scénario
// écrit une ligne JSON {"nom", "ok", "detail"} ; le test Python en vérifie la liste complète.
const assert = require("assert");
const path = require("path");

const C = require(path.join(__dirname, "..", "static", "confort.js"));

const scenarios = [];
const cas = (nom, f) => scenarios.push([nom, f]);

/* ------------------------------------------------------------------ les touches */
cas("touche : la vidéo garde Espace et les flèches gauche et droite quand elle est la cible", () => {
  for (const t of [" ", "ArrowLeft", "ArrowRight"]) assert.strictEqual(C.laVideoGardeSaTouche(t, "VIDEO"), true, t);
  assert.strictEqual(C.laVideoGardeSaTouche(" ", "video"), true);   // la casse de la balise ne compte pas
});

cas("touche : sur la vidéo, C et les lettres des outils restent à la page", () => {
  for (const t of ["c", "C", "v", "h", "n", "t", "p", "m", "f", "e", "Escape", "Delete", "?"]) {
    assert.strictEqual(C.laVideoGardeSaTouche(t, "VIDEO"), false, t);
  }
});

cas("touche : sur un autre élément, Espace et les flèches sont gérées par la page", () => {
  for (const balise of ["BODY", "BUTTON", "DIV", "", undefined]) {
    for (const t of [" ", "ArrowLeft", "ArrowRight"]) assert.strictEqual(C.laVideoGardeSaTouche(t, balise), false, `${t} sur ${balise}`);
  }
});

/* ------------------------------------------------------------------ le transcript suit */
cas("suivi : « Suivre » décoché ou la landing affichée, rien ne défile, même après un saut", () => {
  const base = { saut: true, maintenant: 100_000, molette: 0 };
  assert.strictEqual(C.doitDefiler({ ...base, suivre: false, vue: "transcript" }), false);
  assert.strictEqual(C.doitDefiler({ ...base, suivre: true, vue: "landing" }), false);
  assert.strictEqual(C.doitDefiler({ ...base, suivre: true, vue: "transcript" }), true);
});

cas("suivi : un saut défile même si la molette a bougé il y a une seconde (la pause n'y change rien)", () => {
  assert.strictEqual(C.doitDefiler({ suivre: true, vue: "transcript", saut: true, maintenant: 11_000, molette: 10_000 }), true);
});

cas("suivi : sans saut, la molette garde la main 4 s, puis la rend", () => {
  const f = (ecoule) => C.doitDefiler({ suivre: true, vue: "transcript", saut: false, maintenant: 50_000 + ecoule, molette: 50_000 });
  assert.strictEqual(C.GRACE_MOLETTE_MS, 4000);
  assert.strictEqual(f(0), false);
  assert.strictEqual(f(3999), false);
  assert.strictEqual(f(4000), true);
  assert.strictEqual(f(60_000), true);
  assert.strictEqual(C.doitDefiler({ suivre: true, vue: "transcript", saut: false, maintenant: 5000, molette: 0 }), true);   // jamais touché
});

/* ------------------------------------------------------------------ la liste des commentaires */
cas("liste : un élément déjà visible ne fait pas défiler", () => {
  const cont = { top: 100, bottom: 500 };
  assert.strictEqual(C.decalageVers({ top: 120, bottom: 200 }, cont), 0);
  assert.strictEqual(C.decalageVers({ top: 108, bottom: 492 }, cont), 0);   // pile dans la marge de 8 px
});

cas("liste : un élément sous le bas défile vers le bas, un élément au-dessus défile vers le haut", () => {
  const cont = { top: 100, bottom: 500 };
  assert.strictEqual(C.decalageVers({ top: 480, bottom: 560 }, cont), 68);    // son bas passe à 8 px du bas
  assert.strictEqual(C.decalageVers({ top: 40, bottom: 90 }, cont), -68);     // son haut passe à 8 px du haut
  assert.strictEqual(C.decalageVers({ top: 90, bottom: 190 }, cont, 0), -10);
});

cas("liste : un élément plus haut que la liste s'aligne sur son haut", () => {
  assert.strictEqual(C.decalageVers({ top: 300, bottom: 900 }, { top: 100, bottom: 500 }), 192);
});

cas("commentaire courant : le dernier dont le timecode est passé, aucun avant le premier", () => {
  const coms = [{ id: "a", t: 3 }, { id: "b", t: 9 }, { id: "c", t: 15 }];
  assert.strictEqual(C.commentaireCourant(coms, 0), null);
  assert.strictEqual(C.commentaireCourant(coms, 2.9), null);
  assert.strictEqual(C.commentaireCourant(coms, 2.96), "a");   // 0,05 s de marge : un saut sur le commentaire le rend courant
  assert.strictEqual(C.commentaireCourant(coms, 3), "a");
  assert.strictEqual(C.commentaireCourant(coms, 8.9), "a");
  assert.strictEqual(C.commentaireCourant(coms, 9), "b");
  assert.strictEqual(C.commentaireCourant(coms, 999), "c");
});

cas("commentaire courant : liste non triée, deux commentaires au même instant, liste vide", () => {
  assert.strictEqual(C.commentaireCourant([{ id: "c", t: 15 }, { id: "a", t: 3 }, { id: "b", t: 9 }], 10), "b");
  assert.strictEqual(C.commentaireCourant([{ id: "x", t: 5 }, { id: "y", t: 5 }], 6), "y");   // le dernier de la liste
  assert.strictEqual(C.commentaireCourant([], 10), null);
  assert.strictEqual(C.commentaireCourant(undefined, 10), null);
});

cas("Voir tout : seulement quand le texte dépasse de plus d'un pixel les 8 lignes visibles", () => {
  assert.strictEqual(C.MAX_LIGNES_COMMENTAIRE, 8);
  assert.strictEqual(C.aTropDeLignes(200, 200), false);
  assert.strictEqual(C.aTropDeLignes(201, 200), false);   // l'arrondi des hauteurs ne compte pas
  assert.strictEqual(C.aTropDeLignes(202, 200), true);
  assert.strictEqual(C.aTropDeLignes(0, 0), false);       // un panneau caché mesure zéro : rien à dire
});

/* ------------------------------------------------------------------ la bibliothèque */
const a = (id, plus = {}) => ({ id, titre: "", auteur: "", url: `https://x.test/${id}`, cree: "2026-11-20T10:00:00", duree: 60, remarques_texte: "", ...plus });

cas("normaliser : sans accents ni majuscules, espaces compactés", () => {
  assert.strictEqual(C.normaliser("  L'Été   ÉCLATANT à Noël "), "l'ete eclatant a noel");
  assert.strictEqual(C.normaliser(undefined), "");
  assert.strictEqual(C.normaliser(null), "");
});

cas("filtrer : titre, auteur, lien et texte des remarques, sans accent ni casse", () => {
  const liste = [
    a("t", { titre: "La Preuve sociale" }), a("u", { auteur: "Étienne Dupont" }),
    a("l", { url: "https://vturb.example/Zone-De-Genie" }), a("r", { remarques_texte: "Le prix arrive après la préuve\nOffre à 97 €" }),
    a("rien"),
  ];
  const ids = (q) => C.filtrer(liste, q).map((x) => x.id);
  assert.deepStrictEqual(ids("preuve"), ["t", "r"]);
  assert.deepStrictEqual(ids("ETIENNE"), ["u"]);
  assert.deepStrictEqual(ids("zone de genie"), ["l"]);     // chaque mot se cherche à part : le lien les contient tous trois
  assert.deepStrictEqual(ids("zone-de-genie"), ["l"]);
  assert.deepStrictEqual(ids("97"), ["r"]);
  assert.deepStrictEqual(ids("OFFRE"), ["r"]);
});

cas("filtrer : plusieurs mots = tous doivent être là, dans n'importe quel champ", () => {
  const liste = [a("1", { titre: "Preuve sociale", auteur: "Léa" }), a("2", { titre: "Preuve", remarques_texte: "autre chose" }), a("3", { auteur: "Léa" })];
  assert.deepStrictEqual(C.filtrer(liste, "preuve lea").map((x) => x.id), ["1"]);
  assert.deepStrictEqual(C.filtrer(liste, "  preuve   chose ").map((x) => x.id), ["2"]);
  assert.deepStrictEqual(C.filtrer(liste, "preuve absent"), []);
});

cas("filtrer : une recherche vide rend tout, un champ absent ou nul ne casse rien", () => {
  const liste = [a("1"), { id: "2" }, { id: "3", titre: null, auteur: null, url: null, remarques_texte: null }];
  assert.strictEqual(C.filtrer(liste, "").length, 3);
  assert.strictEqual(C.filtrer(liste, "   ").length, 3);
  assert.strictEqual(C.filtrer(liste, undefined).length, 3);
  assert.deepStrictEqual(C.filtrer(liste, "x.test"), [liste[0]]);
});

cas("trier : récentes par date de création décroissante, stable à égalité", () => {
  const liste = [a("a", { cree: "2026-11-01T10:00:00" }), a("b", { cree: "2026-11-03T10:00:00" }), a("c", { cree: "2026-11-02T10:00:00" }), a("d", { cree: "2026-11-03T10:00:00" })];
  assert.deepStrictEqual(C.trier(liste, "recentes").map((x) => x.id), ["b", "d", "c", "a"]);
});

cas("trier : titre alphabétique sans tenir compte des accents ni de la casse, repli sur le lien", () => {
  const liste = [a("1", { titre: "zèbre" }), a("2", { titre: "Éclair" }), a("3", { titre: "" , url: "https://b.test/x" }), a("4", { titre: "arbre" }), a("5", { titre: "Eclat" })];
  assert.deepStrictEqual(C.trier(liste, "titre").map((x) => x.id), ["4", "2", "5", "3", "1"]);
});

cas("trier : durée décroissante, une analyse sans durée à la fin", () => {
  const liste = [a("1", { duree: 120 }), a("2", { duree: 0 }), a("3", { duree: 900 }), a("4", { duree: undefined }), a("5", { duree: 30 })];
  assert.deepStrictEqual(C.trier(liste, "duree").map((x) => x.id), ["3", "1", "5", "2", "4"]);
});

cas("trier : la liste d'origine n'est pas modifiée, un tri inconnu vaut « récentes »", () => {
  const liste = [a("a", { cree: "2026-11-01T10:00:00" }), a("b", { cree: "2026-11-02T10:00:00" })];
  const avant = JSON.stringify(liste);
  C.trier(liste, "duree");
  assert.strictEqual(JSON.stringify(liste), avant);
  assert.deepStrictEqual(C.trier(liste, "n'importe quoi").map((x) => x.id), ["b", "a"]);
  assert.deepStrictEqual(C.trier(liste, undefined).map((x) => x.id), ["b", "a"]);
});

cas("compteur : « 12 analyses » sans filtre, « 3 analyses sur 12 » avec, accordé au singulier", () => {
  assert.strictEqual(C.compteur(12, 12, false), "12 analyses");
  assert.strictEqual(C.compteur(1, 1, false), "1 analyse");
  assert.strictEqual(C.compteur(3, 12, true), "3 analyses sur 12");
  assert.strictEqual(C.compteur(1, 12, true), "1 analyse sur 12");
  assert.strictEqual(C.compteur(0, 12, true), "0 analyse sur 12");
  assert.strictEqual(C.compteur(2, 2, true), "2 analyses sur 2");   // un filtre qui garde tout se dit quand même
});

cas("mémoire : la recherche et le tri se relisent, un texte absent, illisible ou inconnu rend les valeurs par défaut", () => {
  assert.deepStrictEqual(C.TRIS, ["recentes", "titre", "duree"]);
  assert.deepStrictEqual(C.lireBibliotheque(JSON.stringify({ q: "preuve", tri: "duree" })), { q: "preuve", tri: "duree" });
  const defaut = { q: "", tri: "recentes" };
  for (const brut of [null, undefined, "", "pas du json", "[]", "3", JSON.stringify({ tri: "bizarre", q: 4 }), JSON.stringify({ q: null })]) {
    assert.deepStrictEqual(C.lireBibliotheque(brut), defaut, String(brut));
  }
  assert.deepStrictEqual(C.lireBibliotheque(JSON.stringify({ q: "x", tri: "bizarre" })), { q: "x", tri: "recentes" });
  assert.strictEqual(C.lireBibliotheque(JSON.stringify({ q: "x".repeat(500) })).q.length, 200);
});

/* ------------------------------------------------------------------ les fenêtres */
cas("Tab : à la fin on revient au début, Maj+Tab au début va à la fin", () => {
  assert.strictEqual(C.prochainFocus({ n: 4, index: 3, arriere: false }), 0);
  assert.strictEqual(C.prochainFocus({ n: 4, index: 0, arriere: true }), 3);
  assert.strictEqual(C.prochainFocus({ n: 1, index: 0, arriere: false }), 0);
  assert.strictEqual(C.prochainFocus({ n: 1, index: 0, arriere: true }), 0);
});

cas("Tab : au milieu la page laisse faire, la fenêtre elle-même ou le dehors entrent par le bon bout", () => {
  assert.strictEqual(C.prochainFocus({ n: 4, index: 1, arriere: false }), null);
  assert.strictEqual(C.prochainFocus({ n: 4, index: 2, arriere: true }), null);
  assert.strictEqual(C.prochainFocus({ n: 4, index: -1, arriere: false }), 0);   // le focus est sur la fenêtre ou dehors
  assert.strictEqual(C.prochainFocus({ n: 4, index: -1, arriere: true }), 3);
});

cas("Tab : une fenêtre sans rien de focalisable garde le focus sur elle-même", () => {
  assert.strictEqual(C.prochainFocus({ n: 0, index: -1, arriere: false }), -1);
  assert.strictEqual(C.prochainFocus({ n: 0, index: -1, arriere: true }), -1);
});

cas("fond : un clic sur le fond ferme, pas un glisser parti de la carte ni un clic sur la carte", () => {
  const fond = { classList: { contains: (c) => c === "modale" } };
  const carte = { classList: { contains: () => false } };
  assert.strictEqual(C.clicSurLeFond(fond, fond), true);
  assert.strictEqual(C.clicSurLeFond(carte, fond), false);    // appuyé sur la carte, relâché sur le fond : une sélection de texte
  assert.strictEqual(C.clicSurLeFond(fond, carte), false);
  assert.strictEqual(C.clicSurLeFond(carte, carte), false);
  assert.strictEqual(C.clicSurLeFond(null, fond), false);
});

(async () => {
  for (const [nom, f] of scenarios) {
    let ok = true, detail = "";
    try { await f(); } catch (e) { ok = false; detail = String(e && e.message || e); }
    console.log(JSON.stringify({ nom, ok, detail }));
  }
})();
