// Essai de static/transcription-prises.js : ce que « Mes vidéos » montre pour la transcription d'une prise (le bouton, la
// progression, le lien), en fonctions pures : aucun navigateur, aucun réseau, le temps est un argument. Lancé par
// tests/test_transcription_front.py (qui saute si `node` manque) ; à la main : `node tests/transcription_pure.js`. Chaque
// scénario écrit une ligne JSON {"nom", "ok", "detail"} ; le test Python en vérifie la liste complète.
const assert = require("assert");
const path = require("path");

const T = require(path.join(__dirname, "..", "static", "transcription-prises.js"));

const scenarios = [];
const cas = (nom, f) => scenarios.push([nom, f]);

const DEBUT = "2026-11-26T10:00:00";
const t0 = new Date(DEBUT).getTime();      // l'heure locale, comme le serveur l'écrit
const prise = (plus = {}) => ({ n: 1, etat: "a_decider", duree: 60, erreur: "", ...plus });
const enCours = (plus = {}) => ({ etat: "en_cours", detail: "", debut: DEBUT, duree_estimee: 120, ...plus });

cas("jamais transcrite : « Transcrire », actif, ni texte ni lien", () => {
  assert.deepStrictEqual(T.etat(prise(), false, t0), { bouton: "Transcrire", desactive: false, texte: "", erreur: "", lien: false });
});

cas("une ancienne prise sans `transcription` se comporte comme une prise jamais transcrite", () => {
  const ancienne = { n: 3, titre: "Vieille prise", etat: "gardee", duree: 12, taille: 1, cree: "2026-11-01T10:00:00", dans_swipe: true };
  assert.deepStrictEqual(T.etat(ancienne, false, t0), T.etat(prise(), false, t0));
  assert.strictEqual(T.unEnCours([ancienne]), false);
});

cas("une autre transcription tourne : le bouton est désactivé, partout", () => {
  assert.strictEqual(T.etat(prise(), true, t0).desactive, true);
  assert.strictEqual(T.etat(prise({ transcription: { etat: "pret", detail: "" } }), true, t0).desactive, true);
  assert.strictEqual(T.etat(prise({ transcription: { etat: "erreur", detail: "x" } }), true, t0).desactive, true);
});

cas("en cours : « Transcription… environ N min », N = ce qui reste de l'estimation, arrondi à la minute au-dessus", () => {
  const v = prise({ transcription: enCours() });          // estimée à 120 s
  assert.strictEqual(T.etat(v, true, t0).texte, "Transcription… environ 2 min");           // 120 s restantes
  assert.strictEqual(T.etat(v, true, t0 + 10_000).texte, "Transcription… environ 2 min");  // 110 s
  assert.strictEqual(T.etat(v, true, t0 + 59_000).texte, "Transcription… environ 2 min");  // 61 s
  assert.strictEqual(T.etat(v, true, t0 + 60_000).texte, "Transcription… environ 1 min");  // 60 s
  assert.strictEqual(T.etat(v, true, t0 + 119_000).texte, "Transcription… environ 1 min"); // 1 s : jamais « 0 min »
});

cas("en cours : le bouton est désactivé, il n'y a ni erreur ni lien", () => {
  const e = T.etat(prise({ transcription: enCours() }), true, t0 + 5000);
  assert.deepStrictEqual([e.bouton, e.desactive, e.erreur, e.lien], ["Transcrire", true, "", false]);
});

cas("en cours, estimation dépassée : on ne promet plus de minutes", () => {
  const v = prise({ transcription: enCours() });
  for (const trop of [120_000, 300_000, 3_600_000]) {
    assert.strictEqual(T.etat(v, true, t0 + trop).texte, "Transcription… un peu plus longue que prévu", String(trop));
  }
});

cas("en cours, début ou estimation illisibles : « Transcription… » seul, sans chiffre inventé", () => {
  for (const abime of [{ debut: "n'importe quoi" }, { debut: undefined }, { duree_estimee: undefined }, { duree_estimee: "beaucoup" }]) {
    assert.strictEqual(T.etat(prise({ transcription: enCours(abime) }), true, t0 + 1000).texte, "Transcription…", JSON.stringify(abime));
  }
});

cas("une horloge en retard sur le serveur ne donne jamais plus que l'estimation", () => {
  assert.strictEqual(T.etat(prise({ transcription: enCours() }), true, t0 - 30_000).texte, "Transcription… environ 2 min");
});

cas("prête : « Retranscrire » et le lien « Voir la transcription »", () => {
  const e = T.etat(prise({ transcription: { etat: "pret", detail: "" } }), false, t0);
  assert.deepStrictEqual(e, { bouton: "Retranscrire", desactive: false, texte: "", erreur: "", lien: true });
});

cas("en erreur : « Transcrire » à nouveau, la raison du serveur, pas de lien", () => {
  const raison = "Cette prise n'a pas de son : rien à transcrire.";
  const e = T.etat(prise({ transcription: { etat: "erreur", detail: raison } }), false, t0);
  assert.deepStrictEqual(e, { bouton: "Transcrire", desactive: false, texte: "", erreur: raison, lien: false });
});

cas("en erreur sans raison écrite : une phrase par défaut qui dit de relancer", () => {
  const e = T.etat(prise({ transcription: { etat: "erreur" } }), false, t0);
  assert.strictEqual(e.erreur, "La transcription n'a pas abouti : relance-la.");
});

cas("pas de bouton pour une prise en cours d'enregistrement, ni pour une prise dont la vidéo est abîmée", () => {
  assert.strictEqual(T.etat(prise({ etat: "enregistrement" }), false, t0).bouton, null);
  assert.strictEqual(T.etat(prise({ etat: "interrompue", erreur: "La vidéo n'a pas pu être réparée." }), false, t0).bouton, null);
  assert.strictEqual(T.etat(prise({ erreur: "Aucune image reçue : supprime-la." }), false, t0).bouton, null);
});

cas("une prise interrompue mais réparée (sans erreur) se transcrit comme les autres", () => {
  assert.strictEqual(T.etat(prise({ etat: "interrompue" }), false, t0).bouton, "Transcrire");
});

cas("unEnCours : vrai dès qu'une prise de la liste est en cours, faux sinon (liste vide, états finis)", () => {
  assert.strictEqual(T.unEnCours([]), false);
  assert.strictEqual(T.unEnCours(undefined), false);
  assert.strictEqual(T.unEnCours([prise(), prise({ transcription: { etat: "pret" } }), prise({ transcription: { etat: "erreur" } })]), false);
  assert.strictEqual(T.unEnCours([prise(), prise({ n: 2, transcription: enCours() })]), true);
});

cas("l'état d'une prise n'est jamais modifié par le calcul", () => {
  const v = prise({ transcription: enCours() });
  const avant = JSON.stringify(v);
  T.etat(v, true, t0 + 70_000);
  assert.strictEqual(JSON.stringify(v), avant);
});

/* ------------------------------------------------------------------ */
(async () => {
  for (const [nom, f] of scenarios) {
    try {
      await f();
      console.log(JSON.stringify({ nom, ok: true, detail: "" }));
    } catch (e) {
      console.log(JSON.stringify({ nom, ok: false, detail: String(e && e.message || e) }));
    }
  }
})();
