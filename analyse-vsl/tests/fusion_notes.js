// Essai de static/notes.js : la fusion des notes de deux onglets, les suppressions qu'on peut annuler et le double clic
// des boutons « Supprimer ». Des fonctions pures : aucun navigateur, aucun réseau. Lancé par tests/test_notes_front.py
// (qui saute si `node` manque) ; à la main : `node tests/fusion_notes.js`. Chaque scénario écrit une ligne JSON
// {"nom", "ok", "detail"} ; le test Python en vérifie la liste complète.
const assert = require("assert");
const path = require("path");

const N = require(path.join(__dirname, "..", "static", "notes.js"));

const notes = (extra = {}) => ({ version: 1, commentaires: [], surlignages: [], objets: [], ...extra });
const com = (id, texte, t = 10) => ({ id, t, texte, cree: "2026-11-25T10:00:00Z" });
const surl = (id, groupe, note = "") => ({ id, groupe, cellule: "p1:o", debut: 0, fin: 5, couleur: "jaune", style: "surligne", note });
const obj = (id, texte, extra = {}) => ({ id, type: "note", ancre: "p1", x: 10, dy: 4, couleur: "jaune", texte, ...extra });
const ids = (liste) => liste.map((x) => x.id);
const compteur = () => { let n = 0; return () => `nouveau${++n}`; };
const copie = (o) => JSON.parse(JSON.stringify(o));

const scenarios = [];
const cas = (nom, f) => scenarios.push([nom, f]);

/* ------------------------------------------------------------------ fusionner */
cas("fusion : rien n'a changé nulle part", () => {
  const b = notes({ commentaires: [com("c1", "a")], objets: [obj("o1", "x")] });
  const r = N.fusionner(copie(b), copie(b), copie(b), compteur());
  assert.deepStrictEqual(r, b);
});

cas("fusion : les ajouts des deux côtés sont gardés, dans les trois listes", () => {
  const b = notes({ commentaires: [com("c1", "a")] });
  const mien = notes({ commentaires: [com("c1", "a"), com("c2", "à moi")], surlignages: [surl("s1", "g1")], objets: [obj("o1", "ma note")] });
  const leur = notes({ commentaires: [com("c1", "a"), com("c3", "à eux")], surlignages: [surl("s2", "g2")], objets: [obj("o2", "leur note")] });
  const r = N.fusionner(b, mien, leur, compteur());
  assert.deepStrictEqual(ids(r.commentaires), ["c1", "c2", "c3"]);
  assert.deepStrictEqual(ids(r.surlignages), ["s1", "s2"]);
  assert.deepStrictEqual(ids(r.objets), ["o1", "o2"]);
});

cas("fusion : supprimé chez moi et inchangé chez eux = supprimé", () => {
  const b = notes({ commentaires: [com("c1", "a"), com("c2", "b")] });
  const r = N.fusionner(b, notes({ commentaires: [com("c1", "a")] }), copie(b), compteur());
  assert.deepStrictEqual(ids(r.commentaires), ["c1"]);
});

cas("fusion : supprimé chez eux et inchangé chez moi = supprimé", () => {
  const b = notes({ commentaires: [com("c1", "a"), com("c2", "b")] });
  const r = N.fusionner(b, copie(b), notes({ commentaires: [com("c2", "b")] }), compteur());
  assert.deepStrictEqual(ids(r.commentaires), ["c2"]);
});

cas("fusion : supprimé chez moi et modifié chez eux = gardé, avec leur version", () => {
  const b = notes({ objets: [obj("o1", "avant")] });
  const r = N.fusionner(b, notes(), notes({ objets: [obj("o1", "modifié par eux")] }), compteur());
  assert.deepStrictEqual(r.objets, [obj("o1", "modifié par eux")]);
});

cas("fusion : supprimé chez eux et modifié chez moi = gardé, avec ma version", () => {
  const b = notes({ objets: [obj("o1", "avant")] });
  const r = N.fusionner(b, notes({ objets: [obj("o1", "modifié par moi")] }), notes(), compteur());
  assert.deepStrictEqual(r.objets, [obj("o1", "modifié par moi")]);
});

cas("fusion : supprimé des deux côtés = supprimé", () => {
  const b = notes({ commentaires: [com("c1", "a")] });
  assert.deepStrictEqual(N.fusionner(b, notes(), notes(), compteur()).commentaires, []);
});

cas("fusion : modifié d'un seul côté, on prend ce côté", () => {
  const b = notes({ commentaires: [com("c1", "a"), com("c2", "b")] });
  const mien = notes({ commentaires: [com("c1", "a changé par moi"), com("c2", "b")] });
  const leur = notes({ commentaires: [com("c1", "a"), com("c2", "b changé par eux")] });
  const r = N.fusionner(b, mien, leur, compteur());
  assert.deepStrictEqual(r.commentaires.map((c) => c.texte), ["a changé par moi", "b changé par eux"]);
});

cas("fusion : modifié des deux côtés, un objet garde la mienne et rien n'est ajouté", () => {
  const b = notes({ objets: [obj("o1", "avant")] });
  const r = N.fusionner(b, notes({ objets: [obj("o1", "la mienne")] }), notes({ objets: [obj("o1", "la leur")] }), compteur());
  assert.deepStrictEqual(r.objets, [obj("o1", "la mienne")]);
});

cas("fusion : modifié des deux côtés, un commentaire garde le mien et ajoute le leur avec un nouvel id", () => {
  const b = notes({ commentaires: [com("c1", "avant", 12)] });
  const r = N.fusionner(b, notes({ commentaires: [com("c1", "le mien", 12)] }), notes({ commentaires: [com("c1", "le leur", 12)] }), compteur());
  assert.strictEqual(r.commentaires.length, 2);
  assert.deepStrictEqual(r.commentaires[0], com("c1", "le mien", 12));
  assert.deepStrictEqual(r.commentaires[1], { ...com("c1", "le leur", 12), id: "nouveau1" });
});

cas("fusion : modifié pareil des deux côtés, aucun doublon", () => {
  const b = notes({ commentaires: [com("c1", "avant")] });
  const pareil = () => notes({ commentaires: [com("c1", "même texte")] });
  const r = N.fusionner(b, pareil(), pareil(), compteur());
  assert.deepStrictEqual(r.commentaires, [com("c1", "même texte")]);
});

cas("fusion : un commentaire ajouté chez moi garde sa place, ceux des autres s'ajoutent à la fin", () => {
  const b = notes({ commentaires: [com("c1", "a")] });
  const mien = notes({ commentaires: [com("c0", "avant"), com("c1", "a"), com("c9", "après")] });
  const leur = notes({ commentaires: [com("c1", "a"), com("cx", "eux")] });
  assert.deepStrictEqual(ids(N.fusionner(b, mien, leur, compteur()).commentaires), ["c0", "c1", "c9", "cx"]);
});

cas("fusion : une base inconnue ne supprime rien (les deux côtés comptent comme des ajouts)", () => {
  const mien = notes({ commentaires: [com("c1", "a"), com("c2", "à moi")] });
  const leur = notes({ commentaires: [com("c1", "a"), com("c3", "à eux")] });
  for (const base of [null, undefined]) {
    assert.deepStrictEqual(ids(N.fusionner(base, mien, leur, compteur()).commentaires), ["c1", "c2", "c3"]);
  }
});

cas("fusion : un groupe de surlignages supprimé chez moi, dont une note a été changée chez eux, revient par ce membre", () => {
  const b = notes({ surlignages: [surl("s1", "g1"), surl("s2", "g1")] });
  const leur = notes({ surlignages: [surl("s1", "g1"), surl("s2", "g1", "leur note")] });
  const r = N.fusionner(b, notes(), leur, compteur());
  assert.deepStrictEqual(r.surlignages, [surl("s2", "g1", "leur note")]);
});

cas("fusion : les arguments ne sont pas modifiés et le résultat ne partage rien avec eux", () => {
  const b = notes({ commentaires: [com("c1", "a")] });
  const mien = notes({ commentaires: [com("c1", "a"), com("c2", "b")] });
  const leur = notes({ commentaires: [com("c1", "a"), com("c3", "c")] });
  const avant = copie([b, mien, leur]);
  const r = N.fusionner(b, mien, leur, compteur());
  assert.deepStrictEqual([b, mien, leur], avant);
  r.commentaires[0].texte = "changé après coup";
  r.commentaires[2].texte = "changé après coup";
  assert.deepStrictEqual([b, mien, leur], avant);
});

cas("fusion : la clé version vaut 1, et rev ou enregistre ne passent pas dans le résultat", () => {
  const r = N.fusionner(notes(), notes({ rev: 4, enregistre: "x" }), notes({ rev: 5, enregistre: "y", version: 1 }), compteur());
  assert.strictEqual(r.version, 1);
  assert.deepStrictEqual(Object.keys(r).sort(), ["commentaires", "objets", "surlignages", "version"]);
});

cas("fusion : l'identifiant par défaut du commentaire ajouté est neuf", () => {
  const b = notes({ commentaires: [com("c1", "avant")] });
  const r = N.fusionner(b, notes({ commentaires: [com("c1", "mien")] }), notes({ commentaires: [com("c1", "leur")] }));
  assert.strictEqual(r.commentaires.length, 2);
  assert.ok(r.commentaires[1].id && r.commentaires[1].id !== "c1", r.commentaires[1].id);
});

cas("fusion : deux fusions de suite sur le même état donnent le même résultat", () => {
  const b = notes({ commentaires: [com("c1", "a")], objets: [obj("o1", "x")] });
  const mien = notes({ commentaires: [com("c1", "a"), com("c2", "b")], objets: [] });
  const leur = notes({ commentaires: [com("c1", "a changé")], objets: [obj("o1", "x"), obj("o2", "y")] });
  const un = N.fusionner(b, mien, leur, compteur());
  const deux = N.fusionner(leur, un, leur, compteur());   // renvoyée : la base est maintenant ce que le disque porte
  assert.deepStrictEqual(deux, un);
});

/* ------------------------------------------------------------------ identiques, adopter */
cas("identiques : l'ordre des clés n'y change rien, une valeur oui", () => {
  const a = notes({ commentaires: [{ id: "c1", t: 1, texte: "a" }] });
  const b = notes({ commentaires: [{ texte: "a", t: 1, id: "c1" }] });
  assert.ok(N.identiques(a, b));
  assert.ok(N.identiques(a, { ...b, rev: 9, enregistre: "autre" }));   // seules les trois listes comptent
  assert.ok(!N.identiques(a, notes({ commentaires: [{ id: "c1", t: 1, texte: "b" }] })));
  assert.ok(!N.identiques(a, notes()));
});

cas("adopter : les objets déjà présents gardent leur identité, le contenu et l'ordre suivent la source", () => {
  const c1 = com("c1", "avant"), c2 = com("c2", "x");
  const cible = notes({ commentaires: [c1, c2], objets: [obj("o1", "a")] });
  const source = notes({ commentaires: [com("c3", "neuf"), com("c1", "après")], surlignages: [surl("s1", "g")], objets: [] });
  N.adopter(cible, source);
  assert.deepStrictEqual(ids(cible.commentaires), ["c3", "c1"]);
  assert.strictEqual(cible.commentaires[1], c1);              // le même objet : un éditeur ouvert dessus continue de marcher
  assert.strictEqual(c1.texte, "après");
  assert.deepStrictEqual(cible.surlignages, source.surlignages);
  assert.deepStrictEqual(cible.objets, []);
  cible.commentaires[0].texte = "autre";
  assert.strictEqual(source.commentaires[0].texte, "neuf");   // pas de partage avec la source
});

/* ------------------------------------------------------------------ retirer, remettre */
cas("retirer : enlève sur place et rend ce qui est parti avec sa place", () => {
  const n = notes({ commentaires: [com("c1", "a"), com("c2", "b"), com("c3", "c")] });
  const partis = N.retirer(n, "commentaires", (c) => c.id !== "c1");
  assert.deepStrictEqual(ids(n.commentaires), ["c1"]);
  assert.deepStrictEqual(partis.map((p) => [p.cle, p.index, p.element.id]), [["commentaires", 1, "c2"], ["commentaires", 2, "c3"]]);
  assert.deepStrictEqual(N.retirer(n, "commentaires", () => false), []);
});

cas("remettre : les éléments reviennent exactement, à leur place, quoi qu'on ait fait entre-temps", () => {
  const n = notes({ commentaires: [com("c1", "a"), com("c2", "b"), com("c3", "c")] });
  const partis = N.retirer(n, "commentaires", (c) => c.id === "c2");
  n.commentaires.push(com("c4", "ajouté ensuite"));
  n.commentaires[0].texte = "modifié ensuite";
  n.objets.push(obj("o1", "autre chose"));
  N.remettre(n, partis);
  assert.deepStrictEqual(ids(n.commentaires), ["c1", "c2", "c3", "c4"]);
  assert.deepStrictEqual(n.commentaires[1], com("c2", "b"));
  assert.strictEqual(n.commentaires[0].texte, "modifié ensuite");   // le reste n'est pas touché
  assert.deepStrictEqual(ids(n.objets), ["o1"]);
});

cas("remettre : un groupe de surlignages, plusieurs listes d'un coup, et aucun doublon au second appel", () => {
  const n = notes({ surlignages: [surl("s1", "g1"), surl("s2", "g1"), surl("s3", "g2")], objets: [obj("o1", "a"), obj("o2", "b")] });
  const partis = [...N.retirer(n, "surlignages", (s) => s.groupe === "g1"), ...N.retirer(n, "objets", (o) => o.id === "o2")];
  assert.deepStrictEqual(ids(n.surlignages), ["s3"]);
  N.remettre(n, partis);
  N.remettre(n, partis);
  assert.deepStrictEqual(ids(n.surlignages), ["s1", "s2", "s3"]);
  assert.deepStrictEqual(ids(n.objets), ["o1", "o2"]);
});

cas("remettre : une place qui n'existe plus (liste raccourcie) met l'élément à la fin", () => {
  const n = notes({ objets: [obj("o1", "a"), obj("o2", "b"), obj("o3", "c")] });
  const partis = N.retirer(n, "objets", (o) => o.id === "o3");
  n.objets = [];
  N.remettre(n, partis);
  assert.deepStrictEqual(ids(n.objets), ["o3"]);
});

/* ------------------------------------------------------------------ confirmation (double clic des boutons Supprimer) */
cas("confirmation : un premier clic arme, un second clic avant 700 ms est ignoré, un autre après confirme", () => {
  let t = 1000;
  const c = N.confirmation(() => t);
  assert.strictEqual(c.armee("a"), false);
  assert.strictEqual(c.clic("a"), "armer");
  assert.strictEqual(c.armee("a"), true);
  t += 699;
  assert.strictEqual(c.clic("a"), "ignorer");
  assert.strictEqual(c.armee("a"), true);              // le bouton reste en « Confirmer ? »
  t += 1;                                              // 700 ms depuis le premier clic
  assert.strictEqual(c.clic("a"), "confirmer");
  assert.strictEqual(c.armee("a"), false);
});

cas("confirmation : un ignoré ne repousse pas le délai de 700 ms ni celui de 3 s", () => {
  let t = 0;
  const c = N.confirmation(() => t);
  c.clic("a");
  t = 500; assert.strictEqual(c.clic("a"), "ignorer");
  t = 700; assert.strictEqual(c.clic("a"), "confirmer");
});

cas("confirmation : après 3 s sans second clic le bouton se désarme", () => {
  let t = 0;
  const c = N.confirmation(() => t);
  c.clic("a");
  t = 2999; assert.strictEqual(c.armee("a"), true);
  t = 3000; assert.strictEqual(c.armee("a"), false);
  assert.strictEqual(c.clic("a"), "armer");           // un clic tardif recommence au lieu de supprimer
  assert.strictEqual(c.armee("a"), true);
});

cas("confirmation : un autre bouton prend la place, le premier est désarmé", () => {
  let t = 0;
  const c = N.confirmation(() => t);
  c.clic("a");
  t = 1000;
  assert.strictEqual(c.clic("b"), "armer");
  assert.strictEqual(c.armee("a"), false);
  assert.strictEqual(c.armee("b"), true);
  assert.strictEqual(c.clic("a"), "armer");
});

cas("confirmation : annuler désarme", () => {
  let t = 0;
  const c = N.confirmation(() => t);
  c.clic("a");
  c.annuler();
  assert.strictEqual(c.armee("a"), false);
  t = 800;
  assert.strictEqual(c.clic("a"), "armer");
});

cas("confirmation : les clés peuvent être des nombres (le numéro d'une prise)", () => {
  let t = 0;
  const c = N.confirmation(() => t);
  c.clic(3);
  assert.strictEqual(c.armee(3), true);
  assert.strictEqual(c.armee("3"), false);
});

cas("libellé de suppression : cite les commentaires et la vidéo, accorde le pluriel", () => {
  const L = N.libelleSuppression;
  assert.strictEqual(L(37, { nombre: 1, duree: 53 * 60 }), "Supprimer aussi 37 commentaires et 1 vidéo (53 min) ?");
  assert.strictEqual(L(1, { nombre: 2, duree: 90 }), "Supprimer aussi 1 commentaire et 2 vidéos (2 min) ?");
  assert.strictEqual(L(3, { nombre: 0, duree: 0 }), "Supprimer aussi 3 commentaires ?");
  assert.strictEqual(L(0, { nombre: 1, duree: 20 }), "Supprimer aussi 1 vidéo (1 min) ?");
  assert.strictEqual(L(0, { nombre: 0, duree: 0 }), "Confirmer ?");
  assert.strictEqual(L(undefined, undefined), "Confirmer ?");
});

(async () => {
  for (const [nom, f] of scenarios) {
    let ok = true, detail = "";
    try { await f(); } catch (e) { ok = false; detail = String(e && e.message || e); }
    console.log(JSON.stringify({ nom, ok, detail }));
  }
})();
