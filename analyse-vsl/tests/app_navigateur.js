// Essai de static/app.js dans un faux navigateur : la sauvegarde des notes entre deux onglets (409, fusion, copie de
// secours), les suppressions qu'on annule, la corbeille et les boutons « Supprimer ». app.js et notes.js tournent tels
// quels ; la page, le serveur et le temps sont des doubles. Lancé par tests/test_notes_front.py (qui saute si `node`
// manque) ; à la main : `node tests/app_navigateur.js`. Chaque scénario écrit une ligne JSON {"nom", "ok", "detail"}.
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const source = (nom) => fs.readFileSync(path.join(__dirname, "..", "static", nom), "utf8");
const vu = (x) => JSON.parse(JSON.stringify(x));          // un objet de ce monde-ci : les comparaisons passent d'un monde à l'autre
const ids = (liste) => liste.map((x) => x.id);
const com = (id, texte, t = 10) => ({ id, t, texte, cree: "2026-11-25T10:00:00Z" });
const surl = (id, groupe, note = "") => ({ id, groupe, cellule: "p1:o", debut: 0, fin: 5, couleur: "jaune", style: "surligne", note });
const note = (id, texte) => ({ id, type: "note", ancre: "p1", x: 10, dy: 4, couleur: "jaune", texte });
const trait = (id) => ({ id, type: "trait", ancre: "p1", couleur: "#e03131", epaisseur: 3, points: [[1, 1], [5, 5]] });
const forme = (id) => ({ id, type: "forme", forme: "rect", ancre: "p1", couleur: "#e03131", epaisseur: 3, x1: 1, y1: 1, x2: 9, y2: 9 });
const lieu = (liste) => liste.map((x) => `${x.id}:${x.texte ?? x.note ?? ""}`);

const reponse = (status, corps) => ({ ok: status < 400, status, json: async () => corps });
const ticks = async (n = 14) => { for (let i = 0; i < n; i++) await new Promise((r) => setImmediate(r)); };

// Une page d'analyse « abc » dans un faux navigateur, avec un faux serveur dont `serveur` est l'état (le disque).
async function ouvrir(depart = {}) {
  const serveur = {
    rev: 3, notes: { version: 1, commentaires: [com("c1", "un"), com("c2", "deux")], surlignages: [], objets: [] },
    recupere: false, refus409: false, puts: [], appels: [], analyses: [], corbeille: [], refusSuppression: "",
    analyseurs: 0, boutonPendantEnvoi: null, ...depart,
  };
  const chemin = depart.chemin || "/vsl/abc";
  const horloge = { t: 1_800_000_000_000 };
  const classeDate = class extends Date { static now() { return horloge.t; } };   // le temps de la page : celui que le test avance
  const ecrits = [], ecouteurs = {}, registre = {}, minuteries = [];
  const faux = (nom) => {
    if (registre[nom]) return registre[nom];
    const valeurs = { hidden: false, textContent: "", innerHTML: "", value: "", dataset: {}, style: {}, checked: false, disabled: false, src: "" };
    const classes = new Set();
    const classList = {
      contains: (c) => classes.has(c), add: (c) => classes.add(c), remove: (c) => classes.delete(c),
      toggle: (c, force) => { const met = force === undefined ? !classes.has(c) : !!force; met ? classes.add(c) : classes.delete(c); return met; },
    };
    const el = new Proxy(function () {}, {
      get(_, p) {
        if (p in valeurs) return valeurs[p];
        if (p === "then" || typeof p === "symbol") return undefined;
        if (p === "classList") return classList;
        if (p === "addEventListener") return (type, f) => (ecouteurs[`${nom}|${type}`] ||= []).push(f);
        if (p === "querySelectorAll") return () => [];
        if (p === "querySelector") return (s) => faux(`${nom} ${s}`);
        if (p === "closest" || p === "matches") return () => null;
        return (...args) => faux(`${nom}.${String(p)}()`);
      },
      set(_, p, v) { valeurs[p] = v; ecrits.push({ el: nom, prop: p, valeur: v }); return true; },
      apply() { return faux(`${nom}()`); },
    });
    return (registre[nom] = el);
  };
  const ctx = {
    console, URLSearchParams, encodeURIComponent, Map, Set, Date: classeDate,
    window: {
      addEventListener() {}, open: () => null,
      DocVSL: {
        echapper: (s) => String(s ?? ""), tc: (t) => String(t), COULEURS_PLEINES: {}, PAGE_L: 794, PAGE_H: 1123,
        construire: () => ({ pages: [], lignes: new Map([["p1", { page: 0, el: {}, para: { id: "p1", debut: 0, texte: "Le texte du premier paragraphe", traduction: "" } }]]), ordre: ["p1"] }),
        ajouterLanding() {}, numeroter: () => new Map(), peindreSurlignages() {}, peindreObjets() {},
      },
    },
    document: { querySelector: faux, querySelectorAll: (s) => (s === "#liste [data-suppr]" ? boutonsDeLaListe() : []), addEventListener() {}, createElement: () => faux("creer"), body: faux("body"), title: "", hidden: false },
    location: { pathname: chemin, search: "" },
    history: { pushState() {} },
    localStorage: { getItem: () => null, setItem() {} },
    setTimeout: (f, ms) => { minuteries.push({ f, ms }); return minuteries.length; },
    clearTimeout() {},
    fetch: async (url, options = {}) => {
      const methode = options.method || "GET";
      serveur.appels.push(`${methode} ${url}`);
      if (url === "/api/analyses" && methode === "GET") return reponse(200, vu(serveur.analyses));
      if (url === "/api/analyses" && methode === "POST") {
        serveur.analyseurs += 1;
        serveur.boutonPendantEnvoi = faux("#form-lien button[type=submit]").disabled;
        await ticks(2);
        return reponse(201, { id: "abc" });
      }
      if (url.startsWith("/api/analyses/") && methode === "DELETE") {
        const id = url.split("/").pop();
        if (serveur.refusSuppression) return reponse(409, { erreur: serveur.refusSuppression });
        const a = serveur.analyses.find((x) => x.id === id);
        serveur.analyses = serveur.analyses.filter((x) => x.id !== id);
        const nom = `${id}-20261125-120000`;
        serveur.corbeille.push({ nom, a });
        return reponse(200, { ok: true, corbeille: nom });
      }
      if (url === "/api/corbeille/restaurer" && methode === "POST") {
        const { nom } = JSON.parse(options.body);
        const trouve = serveur.corbeille.find((x) => x.nom === nom);
        if (!trouve) return reponse(404, { erreur: "Cet élément n'est plus dans la corbeille." });
        serveur.corbeille = serveur.corbeille.filter((x) => x !== trouve);
        serveur.analyses.push(trouve.a);
        return reponse(200, { ok: true });
      }
      if (url === "/api/corbeille" && methode === "GET") {
        return reponse(200, { elements: [], nombre: serveur.corbeille.length, taille: serveur.tailleCorbeille ?? serveur.corbeille.length * 1_400_000_000 });
      }
      if (url === "/api/corbeille/vider" && methode === "POST") {
        const n = serveur.corbeille.length;
        serveur.corbeille = [];
        return reponse(200, { ok: true, supprimes: n });
      }
      if (url === "/api/reglages" && methode === "GET") return reponse(200, { prenom: "", os: "" });
      if (url === "/api/version" && methode === "GET") {   // sans `version`, c'est une app d'avant cette route : 404
        if (serveur.version === "reseau") throw new TypeError("Failed to fetch");
        return serveur.version ? reponse(200, vu(serveur.version)) : reponse(404, { erreur: "page introuvable" });
      }
      if (url === "/api/analyses/abc" && methode === "GET") {
        return reponse(200, { meta: serveur.meta || { id: "abc", etape: "pret", titre: "T", duree: 100, url: "https://x" }, transcript: { paragraphes: [] }, landing: null });
      }
      if (url === "/api/analyses/abc/notes" && methode === "GET") {
        return reponse(200, { ...vu(serveur.notes), rev: serveur.rev, ...(serveur.recupere ? { recupere: true } : {}) });
      }
      if (url === "/api/analyses/abc/notes" && methode === "PUT") {
        const corps = JSON.parse(options.body);
        serveur.puts.push(corps);
        if (serveur.refus409 || corps.rev !== serveur.rev) {
          return reponse(409, { erreur: "Ces notes ont changé dans un autre onglet.", notes: { ...vu(serveur.notes), rev: serveur.rev }, rev: serveur.rev, ...(serveur.recupere ? { recupere: true } : {}) });
        }
        const { rev, ...notes } = corps;
        serveur.notes = notes;
        serveur.rev += 1;
        return reponse(200, { ok: true, enregistre: "T", rev: serveur.rev });
      }
      return reponse(404, { erreur: `inconnu : ${methode} ${url}` });
    },
  };
  ctx.window.window = ctx.window;
  vm.createContext(ctx);
  vm.runInContext(source("notes.js"), ctx);
  vm.runInContext(source("confort.js"), ctx);
  vm.runInContext(source("app.js"), ctx);
  await ticks();

  // Les boutons « Supprimer » de la bibliothèque tels que le dernier dessin de la liste les a posés : ce que l'utilisateur voit.
  let dessin = { ecritures: -1, boutons: [] };
  function boutonsDeLaListe() {
    const dessins = ecrits.filter((e) => e.el === "#liste" && e.prop === "innerHTML");
    if (!dessins.length) return [];
    const html = dessins[dessins.length - 1].valeur;
    if (dessin.ecritures !== dessins.length) {   // un nouveau dessin = de nouveaux boutons (même si le HTML est identique)
      const boutons = [];
      for (const m of html.matchAll(/<button class="carte-suppr([^"]*)" data-suppr="([^"]*)" data-confirmation="([^"]*)">([^<]*)<\/button>/g)) {
        const classes = new Set(m[1].split(" ").filter(Boolean));
        boutons.push({
          dataset: { suppr: m[2], confirmation: m[3].replace(/&amp;/g, "&").replace(/&#39;/g, "'") }, disabled: false,
          textContent: m[4].replace(/&amp;/g, "&").replace(/&#39;/g, "'"),
          classList: { contains: (c) => classes.has(c), toggle: (c, f) => { f ? classes.add(c) : classes.delete(c); }, add: (c) => classes.add(c), remove: (c) => classes.delete(c) },
        });
      }
      dessin = { ecritures: dessins.length, boutons };
    }
    return dessin.boutons;
  }
  const page = {
    serveur, faux, ecouteurs, horloge,
    bouton: (id) => boutonsDeLaListe().find((b) => b.dataset.suppr === id),
    avancer(ms) { horloge.t += ms; },
    // Les minuteries posées pour ce délai exact (1re : le redessin de la liste, 3100 : le retour de « Supprimer »).
    async declencher(ms) {
      const dues = minuteries.filter((m) => m.ms === ms);
      for (const m of dues) { minuteries.splice(minuteries.indexOf(m), 1); m.f(); await ticks(); }
    },
    async cliquerSuppr(id) {
      const b = page.bouton(id);
      const cible = { closest: (s) => (s === "[data-suppr]" ? b : null) };
      for (const f of ecouteurs["#liste|click"] || []) await f({ target: cible, stopPropagation() {} });
      await ticks();
    },
    libelle: (id) => page.bouton(id).textContent,
    arme: (id) => page.bouton(id).classList.contains("confirmer"),
    toasts: () => ecrits.filter((e) => e.el === "#toast" && e.prop === "innerHTML").map((e) => e.valeur),
    dernierToast: () => page.toasts().slice(-1)[0] || "",
    // Les minuteries courtes (l'envoi différé de 450 ms, pas le retour de 3 s) puis les réponses du serveur.
    async enregistrer(maxMs = 1000) {
      for (let tour = 0; tour < 30; tour++) {
        const i = minuteries.findIndex((m) => m.ms <= maxMs);
        if (i < 0) break;
        const [m] = minuteries.splice(i, 1);
        m.f();
        await ticks();
      }
      await ticks();
    },
    async commenter(texte, t = 20) {
      faux("#video").currentTime = t;
      faux("#bouton-commenter").onclick();
      faux("#composeur-texte").value = texte;
      faux("#composeur-ok").onclick();
      await ticks(2);
    },
    cliquer(zone, selecteur, dataset) {
      const cible = { closest: (s) => (s === selecteur ? { dataset } : null) };
      for (const f of ecouteurs[`${zone}|click`] || []) f({ target: cible, stopPropagation() {} });
    },
    async annulerLeToast() { faux("creer").onclick(); await ticks(2); },
    commentairesDuDisque: () => lieu(serveur.notes.commentaires),
    histoireVide: () => faux("#annuler").disabled === true,
  };
  return page;
}

const scenarios = [];
const cas = (nom, f) => scenarios.push([nom, f]);

/* ------------------------------------------------------------------ deux onglets */
cas("ouverture : l'envoi porte le rev lu, puis celui que le serveur vient de rendre", async () => {
  const p = await ouvrir();
  await p.commenter("trois");
  await p.enregistrer();
  await p.commenter("quatre");
  await p.enregistrer();
  assert.deepStrictEqual(p.serveur.puts.map((x) => x.rev), [3, 4]);
  assert.strictEqual(p.serveur.rev, 5);
  assert.deepStrictEqual(p.commentairesDuDisque().map((x) => x.split(":")[1]), ["un", "deux", "trois", "quatre"]);
  assert.strictEqual(p.toasts().length, 0);
});

cas("409 : la page fusionne avec le disque, renvoie avec le nouveau rev, et le dit", async () => {
  const p = await ouvrir();
  p.serveur.notes.commentaires.push(com("cx", "écrit dans l'autre onglet"));   // l'autre onglet a enregistré : rev 4
  p.serveur.rev = 4;
  await p.commenter("écrit ici");
  await p.enregistrer();
  assert.deepStrictEqual(p.serveur.puts.map((x) => x.rev), [3, 4]);
  assert.deepStrictEqual(p.commentairesDuDisque().map((x) => x.split(":")[1]), ["un", "deux", "écrit ici", "écrit dans l'autre onglet"]);
  assert.strictEqual(p.serveur.rev, 5);
  assert.ok(p.dernierToast().includes("Notes mises à jour depuis un autre onglet"), p.dernierToast());
  assert.ok(p.faux("#etat-sauvegarde").textContent === "Enregistré", p.faux("#etat-sauvegarde").textContent);
});

cas("409 : ce que l'autre onglet a supprimé (et que je n'ai pas touché) disparaît ici aussi", async () => {
  const p = await ouvrir();
  p.serveur.notes.commentaires = [com("c2", "deux")];          // c1 supprimé ailleurs
  p.serveur.rev = 4;
  await p.commenter("trois");
  await p.enregistrer();
  assert.deepStrictEqual(ids(p.serveur.notes.commentaires).length, 2);
  assert.deepStrictEqual(p.commentairesDuDisque().map((x) => x.split(":")[1]), ["deux", "trois"]);
});

cas("409 : l'historique d'annulation est vidé quand la fusion a apporté quelque chose", async () => {
  const p = await ouvrir();
  p.serveur.notes.commentaires.push(com("cx", "ailleurs"));
  p.serveur.rev = 4;
  await p.commenter("ici");
  assert.strictEqual(p.histoireVide(), false);                 // une action à annuler avant l'enregistrement
  await p.enregistrer();
  assert.strictEqual(p.histoireVide(), true);
});

cas("409 : l'historique est gardé quand la fusion n'a rien changé", async () => {
  const p = await ouvrir();
  p.serveur.rev = 4;                                           // l'autre onglet a ré-enregistré les mêmes notes
  await p.commenter("ici");
  await p.enregistrer();
  assert.deepStrictEqual(p.serveur.puts.map((x) => x.rev), [3, 4]);
  assert.strictEqual(p.histoireVide(), false);
  assert.ok(p.dernierToast().includes("Notes mises à jour depuis un autre onglet"), p.dernierToast());
});

cas("409 après une reprise de la copie de secours : rien de ce que la page montre n'est supprimé", async () => {
  const p = await ouvrir();
  p.serveur.notes.commentaires = [com("c2", "deux")];          // la copie de secours est plus ancienne : c1 n'y est plus
  p.serveur.rev = 1;
  p.serveur.recupere = true;
  await p.commenter("trois");
  await p.enregistrer();
  const textes = p.commentairesDuDisque().map((x) => x.split(":")[1]);
  assert.deepStrictEqual(textes.sort(), ["deux", "trois", "un"]);
  assert.ok(p.dernierToast().includes("Tes notes étaient abîmées : j'ai repris la copie de secours."), p.dernierToast());
});

cas("ouverture : des notes reprises de la copie de secours sont annoncées", async () => {
  const p = await ouvrir({ recupere: true });
  assert.ok(p.toasts().some((t) => t.includes("Tes notes étaient abîmées : j'ai repris la copie de secours.")), p.toasts().join("|"));
});

cas("409 qui dure : la page n'insiste pas à l'infini et dit que ce n'est pas enregistré", async () => {
  const p = await ouvrir();
  p.serveur.refus409 = true;
  await p.commenter("trois");
  await p.enregistrer(500);
  assert.ok(p.serveur.puts.length <= 7, String(p.serveur.puts.length));
  assert.ok(p.faux("#etat-sauvegarde").textContent.startsWith("Non enregistré"), p.faux("#etat-sauvegarde").textContent);
});

cas("409 qui dure : après la pause de 3 s le nouvel essai refusionne, et enregistre quand le disque s'est calmé", async () => {
  const p = await ouvrir();
  p.serveur.refus409 = true;
  await p.commenter("trois");
  await p.enregistrer(500);
  assert.ok(p.faux("#etat-sauvegarde").textContent.startsWith("Non enregistré"));
  p.serveur.refus409 = false;
  p.serveur.rev = 9;                                            // le disque a avancé pendant la pause
  await p.enregistrer(3000);                                    // le nouvel essai (3 s)
  assert.strictEqual(p.faux("#etat-sauvegarde").textContent, "Enregistré");
  assert.strictEqual(p.serveur.rev, 10);
  assert.ok(p.commentairesDuDisque().some((x) => x.endsWith(":trois")));
});

cas("une erreur réseau garde l'ancien comportement : « Non enregistré », nouvel essai", async () => {
  const p = await ouvrir();
  const vrai = p.serveur.puts;
  p.serveur.puts = { push() { throw new TypeError("Failed to fetch"); } };   // la requête n'aboutit pas
  await p.commenter("trois");
  await p.enregistrer(500);
  assert.ok(p.faux("#etat-sauvegarde").textContent.startsWith("Non enregistré"), p.faux("#etat-sauvegarde").textContent);
  assert.strictEqual(vrai.length, 0);
});

/* ------------------------------------------------------------------ annuler une suppression */
const AVEC_TOUT = () => ({
  notes: {
    version: 1, commentaires: [com("c1", "un"), com("c2", "deux")],
    surlignages: [surl("s1", "g1", "note un"), surl("s2", "g1", "note un"), surl("s3", "g2")],
    objets: [note("o1", "ma note"), trait("t1"), forme("f1")],
  },
});

cas("annuler une suppression : le commentaire revient tel quel, même après d'autres modifications", async () => {
  const p = await ouvrir(AVEC_TOUT());
  p.cliquer("#liste-commentaires", "[data-suppr-com]", { supprCom: "c1" });
  assert.ok(p.dernierToast().includes("Commentaire supprimé"), p.dernierToast());
  await p.commenter("ajouté ensuite");
  await p.annulerLeToast();
  await p.enregistrer();
  const textes = p.commentairesDuDisque().map((x) => x.split(":")[1]);
  assert.deepStrictEqual(textes, ["un", "deux", "ajouté ensuite"]);
  assert.deepStrictEqual(vu(p.serveur.notes.commentaires[0]), com("c1", "un"));
});

cas("annuler une suppression : un second clic sur « Annuler » ne remet rien en double", async () => {
  const p = await ouvrir(AVEC_TOUT());
  p.cliquer("#liste-commentaires", "[data-suppr-com]", { supprCom: "c2" });
  await p.annulerLeToast();
  await p.annulerLeToast();
  await p.enregistrer();
  assert.deepStrictEqual(ids(p.serveur.notes.commentaires), ["c1", "c2"]);
});

cas("annuler une suppression : tout le groupe de surlignages revient, avec sa note", async () => {
  const p = await ouvrir(AVEC_TOUT());
  p.cliquer("#liste-notes", "[data-suppr-g]", { supprG: "g1" });
  await p.enregistrer();
  assert.deepStrictEqual(ids(p.serveur.notes.surlignages), ["s3"]);
  assert.ok(p.dernierToast().includes("Annotation supprimée"), p.dernierToast());
  await p.annulerLeToast();
  await p.enregistrer();
  assert.deepStrictEqual(vu(p.serveur.notes.surlignages), vu(AVEC_TOUT().notes.surlignages));
});

cas("annuler une suppression : l'objet supprimé revient seul, le reste n'est pas touché", async () => {
  const p = await ouvrir(AVEC_TOUT());
  p.cliquer("#liste-notes", "[data-suppr-o]", { supprO: "o1" });
  await p.commenter("entre-temps");
  await p.annulerLeToast();
  await p.enregistrer();
  assert.deepStrictEqual(vu(p.serveur.notes.objets), vu(AVEC_TOUT().notes.objets));
  assert.strictEqual(p.serveur.notes.commentaires.length, 3);
});

cas("annuler une suppression : la page de dessins revient (traits et formes), pas la note", async () => {
  const p = await ouvrir(AVEC_TOUT());
  p.cliquer("#liste-notes", "[data-suppr-page]", { supprPage: "0" });
  await p.enregistrer();
  assert.deepStrictEqual(ids(p.serveur.notes.objets), ["o1"]);
  assert.ok(p.dernierToast().includes("Dessins effacés"), p.dernierToast());
  await p.annulerLeToast();
  await p.enregistrer();
  assert.deepStrictEqual(vu(p.serveur.notes.objets).map((o) => o.id).sort(), ["f1", "o1", "t1"]);
});

cas("annuler une suppression : n'efface pas l'historique général, la suppression s'y ajoute comme un `modifier`", async () => {
  const p = await ouvrir(AVEC_TOUT());
  await p.commenter("avant");                                   // 1 entrée d'historique
  p.cliquer("#liste-commentaires", "[data-suppr-com]", { supprCom: "c1" });   // 2
  await p.annulerLeToast();                                     // 3 : la remise est une modification comme une autre
  assert.strictEqual(p.histoireVide(), false);
  await p.enregistrer();
  assert.deepStrictEqual(ids(p.serveur.notes.commentaires).includes("c1"), true);
  assert.ok(p.serveur.notes.commentaires.some((c) => c.texte === "avant"));
});

/* ------------------------------------------------------------------ bibliothèque : supprimer une analyse */
const CARTE = (id, extra = {}) => ({
  id, titre: `Analyse ${id}`, url: "https://x", etape: "pret", cree: "2026-11-20T10:00:00", duree: 120, auteur: "A",
  compteurs: { commentaires: 0, surlignages: 0, objets: 0 }, videos: { nombre: 0, duree: 0 }, vignette: false, ...extra,
});
const bibliotheque = (analyses, plus = {}) => ouvrir({ chemin: "/", analyses, ...plus });

cas("bibliothèque : le bouton dit ce que la suppression emporte (commentaires et vidéo)", async () => {
  const p = await bibliotheque([CARTE("a1", { compteurs: { commentaires: 37, surlignages: 2, objets: 0 }, videos: { nombre: 1, duree: 3180 } }), CARTE("a2")]);
  assert.strictEqual(p.libelle("a1"), "Supprimer");
  await p.cliquerSuppr("a1");
  assert.strictEqual(p.libelle("a1"), "Supprimer aussi 37 commentaires et 1 vidéo (53 min) ?");
  assert.strictEqual(p.arme("a1"), true);
  assert.strictEqual(p.serveur.appels.filter((x) => x.startsWith("DELETE")).length, 0);
});

cas("bibliothèque : sans commentaire ni vidéo, « Confirmer ? »", async () => {
  const p = await bibliotheque([CARTE("a1")]);
  await p.cliquerSuppr("a1");
  assert.strictEqual(p.libelle("a1"), "Confirmer ?");
});

cas("bibliothèque : un second clic avant 700 ms est ignoré, un autre après supprime", async () => {
  const p = await bibliotheque([CARTE("a1"), CARTE("a2")]);
  await p.cliquerSuppr("a1");
  p.avancer(300);
  await p.cliquerSuppr("a1");
  assert.strictEqual(p.serveur.appels.filter((x) => x.startsWith("DELETE")).length, 0);
  assert.strictEqual(p.arme("a1"), true);                       // toujours armé : le double clic n'a rien confirmé
  p.avancer(500);                                               // 800 ms depuis le premier clic
  await p.cliquerSuppr("a1");
  assert.deepStrictEqual(p.serveur.appels.filter((x) => x.startsWith("DELETE")), ["DELETE /api/analyses/a1"]);
  assert.deepStrictEqual(p.serveur.analyses.map((a) => a.id), ["a2"]);
});

cas("bibliothèque : après la suppression, le toast dit « gardée 7 jours » et Annuler remet l'analyse", async () => {
  const p = await bibliotheque([CARTE("a1"), CARTE("a2")]);
  await p.cliquerSuppr("a1");
  p.avancer(800);
  await p.cliquerSuppr("a1");
  assert.ok(p.dernierToast().includes("Analyse supprimée, gardée 7 jours"), p.dernierToast());
  await p.annulerLeToast();
  assert.deepStrictEqual(p.serveur.appels.filter((x) => x.includes("corbeille/restaurer")), ["POST /api/corbeille/restaurer"]);
  assert.deepStrictEqual(p.serveur.analyses.map((a) => a.id).sort(), ["a1", "a2"]);
  assert.strictEqual(p.serveur.corbeille.length, 0);
  const derniereListe = p.serveur.appels.filter((x) => x === "GET /api/analyses").length;
  assert.ok(derniereListe >= 3, `la liste est relue après Annuler : ${derniereListe}`);
});

cas("bibliothèque : le redessin de la liste pendant la confirmation garde le bouton armé", async () => {
  const p = await bibliotheque([CARTE("a1"), CARTE("a2", { etape: "transcription", detail: "…" })]);   // une analyse en cours : la liste se redessine toutes les 2 s
  await p.cliquerSuppr("a1");
  const avant = p.faux("#liste").innerHTML;
  p.avancer(2000);
  await p.declencher(2000);                                     // le redessin
  assert.notStrictEqual(p.faux("#liste").innerHTML, undefined);
  assert.ok(p.serveur.appels.filter((x) => x === "GET /api/analyses").length >= 2, "la liste a bien été redessinée");
  assert.strictEqual(p.arme("a1"), true, p.libelle("a1"));
  assert.ok(/class="carte-suppr confirmer" data-suppr="a1"/.test(p.faux("#liste").innerHTML), "le nouveau dessin porte l'état armé");
  assert.ok(avant.length > 0);
});

cas("bibliothèque : sans second clic, le bouton redevient « Supprimer » après 3 s", async () => {
  const p = await bibliotheque([CARTE("a1")]);
  await p.cliquerSuppr("a1");
  p.avancer(3100);
  await p.declencher(3100);
  assert.strictEqual(p.libelle("a1"), "Supprimer");
  assert.strictEqual(p.arme("a1"), false);
});

cas("bibliothèque : armer un second bouton désarme le premier", async () => {
  const p = await bibliotheque([CARTE("a1"), CARTE("a2")]);
  await p.cliquerSuppr("a1");
  p.avancer(100);
  await p.cliquerSuppr("a2");
  assert.strictEqual(p.arme("a1"), false);
  assert.strictEqual(p.arme("a2"), true);
});

cas("bibliothèque : un refus du serveur (l'analyse tourne) s'affiche, rien ne disparaît, le bouton redevient « Supprimer »", async () => {
  const p = await bibliotheque([CARTE("a1")], { refusSuppression: "L'analyse tourne encore : attends qu'elle finisse." });
  await p.cliquerSuppr("a1");
  p.avancer(800);
  await p.cliquerSuppr("a1");
  assert.ok(p.dernierToast().includes("L'analyse tourne encore : attends qu'elle finisse."), p.dernierToast());
  assert.strictEqual(p.libelle("a1"), "Supprimer");
  assert.strictEqual(p.bouton("a1").disabled, false);
  assert.deepStrictEqual(p.serveur.analyses.map((a) => a.id), ["a1"]);
});

/* ------------------------------------------------------------------ Analyser */
cas("Analyser : le bouton est désactivé pendant l'envoi, et un second envoi n'en lance pas une deuxième", async () => {
  const p = await bibliotheque([]);
  p.faux("#lien").value = "https://www.youtube.com/watch?v=abcdefghijk";
  const envoyer = (e) => (p.ecouteurs["#form-lien|submit"] || []).map((f) => f({ preventDefault() {} }));
  const premier = envoyer();
  const second = envoyer();                                     // le même instant : la main a double cliqué
  await Promise.all([...premier, ...second]);
  await ticks();
  assert.strictEqual(p.serveur.analyseurs, 1);
  assert.strictEqual(p.serveur.boutonPendantEnvoi, true);
  assert.strictEqual(p.faux("#form-lien button[type=submit]").disabled, false);   // réactivé une fois la réponse arrivée
});

/* ------------------------------------------------------------------ Réglages : la corbeille */
const reglages = async (plus) => {
  const p = await bibliotheque([], plus);
  await p.faux("#bouton-reglages").onclick();
  await ticks();
  return p;
};
const ligne = (p) => p.faux("#reg-corbeille").textContent;

cas("Réglages : « Corbeille : N éléments, X Go » et le bouton Vider", async () => {
  const p = await reglages({ corbeille: [{ nom: "a-20261125-120000" }, { nom: "b-20261125-120000" }, { nom: "c-20261125-120000" }] });
  assert.strictEqual(ligne(p), "Corbeille : 3 éléments, 4,2 Go");
  assert.strictEqual(p.faux("#reg-vider").hidden, false);
  assert.strictEqual(p.faux("#reg-vider").textContent, "Vider");
});

cas("Réglages : un élément au singulier, une petite corbeille sous 0,1 Go, une corbeille vide sans bouton", async () => {
  let p = await reglages({ corbeille: [{ nom: "a-20261125-120000" }], tailleCorbeille: 12_000_000 });
  assert.strictEqual(ligne(p), "Corbeille : 1 élément, < 0,1 Go");
  p = await reglages({ corbeille: [] });
  assert.strictEqual(ligne(p), "Corbeille : 0 élément, 0 Go");
  assert.strictEqual(p.faux("#reg-vider").hidden, true);
});

cas("Réglages : Vider se fait en deux clics, le second avant 700 ms est ignoré", async () => {
  const p = await reglages({ corbeille: [{ nom: "a-20261125-120000" }, { nom: "b-20261125-120000" }] });
  const cliquer = async () => { await p.faux("#reg-vider").onclick(); await ticks(); };
  await cliquer();
  assert.strictEqual(p.faux("#reg-vider").textContent, "Confirmer ?");
  assert.strictEqual(p.faux("#reg-vider").classList.contains("confirmer"), true);
  assert.strictEqual(p.serveur.corbeille.length, 2);
  p.avancer(300);
  await cliquer();
  assert.strictEqual(p.serveur.corbeille.length, 2);            // ignoré
  p.avancer(500);
  await cliquer();
  assert.strictEqual(p.serveur.corbeille.length, 0);
  assert.strictEqual(ligne(p), "Corbeille : 0 élément, 0 Go");
  assert.ok(p.toasts().some((x) => x.includes("Corbeille vidée")), p.toasts().join("|"));
  assert.strictEqual(p.faux("#reg-vider").hidden, true);
});

cas("Réglages : sans second clic, Vider redevient « Vider » après 3 s", async () => {
  const p = await reglages({ corbeille: [{ nom: "a-20261125-120000" }] });
  await p.faux("#reg-vider").onclick();
  p.avancer(3100);
  await p.declencher(3100);
  assert.strictEqual(p.faux("#reg-vider").textContent, "Vider");
  assert.strictEqual(p.serveur.corbeille.length, 1);
});

/* ------------------------------------------------------------------ la version de l'app */
const VERSION = (demarree, disque) => ({ app: "analyse-vsl", demarree, disque, occupe: [] });
const appelsVersion = (p) => p.serveur.appels.filter((x) => x === "GET /api/version").length;

cas("version : le code a changé sur le disque depuis le démarrage, un toast dit de relancer l'app", async () => {
  const p = await ouvrir({ version: VERSION("aaa", "bbb") });
  const toast = p.toasts().find((x) => x.includes("mise à jour"));
  assert.ok(toast && toast.includes("double-clique à nouveau sur l'icône Analyse VSL"), p.toasts().join("|"));
  assert.ok(!toast.includes("ferme-la"), toast);   // un membre ne peut pas « fermer » une app qui n'a pas de fenêtre
});

cas("version : la même empreinte au démarrage et sur le disque, aucun toast", async () => {
  const p = await ouvrir({ version: VERSION("aaa", "aaa") });
  assert.ok(!p.toasts().some((x) => x.includes("mise à jour")), p.toasts().join("|"));
  assert.strictEqual(appelsVersion(p), 1);
});

cas("version : une app d'avant cette route (404) ou injoignable ne montre ni toast ni erreur", async () => {
  for (const version of [undefined, "reseau", { app: "autre", demarree: "a", disque: "b" }, { app: "analyse-vsl" }]) {
    const p = await ouvrir({ version });
    assert.deepStrictEqual(p.toasts(), [], JSON.stringify(version));
  }
});

cas("version : une seule demande par chargement de la page, aucun sondage", async () => {
  const p = await ouvrir({ version: VERSION("aaa", "bbb") });
  await p.declencher(1500);
  await p.declencher(3100);
  assert.strictEqual(appelsVersion(p), 1);
});

cas("analyse en erreur sans titre : le titre n'est plus « Analyse en cours… »", async () => {
  const p = await ouvrir({ meta: { id: "abc", etape: "erreur", detail: "yt-dlp a échoué", url: "https://x" } });
  const titre = p.faux("#a-titre").textContent;
  assert.ok(titre && titre !== "Analyse en cours…", titre);
  assert.ok(!/en cours/i.test(titre), titre);
});

cas("analyse qui tourne encore sans titre : « Analyse en cours… » reste", async () => {
  const p = await ouvrir({ meta: { id: "abc", etape: "telechargement", detail: "Téléchargement : 3 %", url: "https://x" } });
  assert.strictEqual(p.faux("#a-titre").textContent, "Analyse en cours…");
});

(async () => {
  for (const [nom, f] of scenarios) {
    let ok = true, detail = "";
    try { await f(); } catch (e) { ok = false; detail = String((e && e.stack) || e).split("\n").slice(0, 3).join(" ").slice(0, 600); }
    console.log(JSON.stringify({ nom, ok, detail }));
  }
})();
