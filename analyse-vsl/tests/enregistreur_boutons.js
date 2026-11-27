// Essai des boutons « Supprimer » de « Mes vidéos » et « Refaire » de la revue, puis du bouton « Transcrire »
// (static/enregistreur.js) dans un faux navigateur : deux clics, un double clic ignoré, la liste qui se redessine
// pendant la confirmation, le toast « Annuler » de la corbeille, la progression d'une transcription et la liste qui se
// relit toute seule tant qu'elle tourne. enregistreur.js et notes.js tournent tels quels ; la page, le serveur et le temps sont des
// doubles. Lancé par tests/test_notes_front.py (qui saute si `node` manque). Chaque scénario écrit une ligne JSON
// {"nom", "ok", "detail"}.
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const source = (nom) => fs.readFileSync(path.join(__dirname, "..", "static", nom), "utf8");
const ticks = async (n = 12) => { for (let i = 0; i < n; i++) await new Promise((r) => setImmediate(r)); };
const prise = (n, plus = {}) => ({
  n, titre: `Prise ${n}`, etat: "a_decider", duree: 30, taille: 1_000_000, cree: "2026-11-25T10:00:00", erreur: "",
  principale: "ecran", pistes: { ecran: { morceaux: 3, octets: 100 } }, dans_swipe: true, ...plus,
});

async function ouvrir(prises) {
  const serveur = { prises: prises.map((x) => ({ ...x })), corbeille: [], appels: [], refus: "", lecturePanne: "" };
  const ecrits = [], ecouteurs = {}, registre = {}, minuteries = [], toasts = [];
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

  // Les boutons « Supprimer » de la liste, tels que le dernier dessin les a posés.
  let dessin = { ecritures: -1, boutons: [] };
  const boutonsDeLaListe = () => {
    const dessins = ecrits.filter((e) => e.el === "#liste-videos" && e.prop === "innerHTML");
    if (!dessins.length) return [];
    const html = dessins[dessins.length - 1].valeur;
    if (dessin.ecritures !== dessins.length) {   // un nouveau dessin = de nouveaux boutons (même si le HTML est identique)
      const boutons = [];
      for (const morceau of html.split("<article").slice(1)) {
        const n = /data-n="(\d+)"/.exec(morceau)[1];
        const m = /<button type="button" class="mv-suppr([^"]*)" data-act="supprimer">([^<]*)<\/button>/.exec(morceau);
        if (!m) continue;
        const classes = new Set(m[1].split(" ").filter(Boolean));
        const carte = { dataset: { n } };
        boutons.push({
          dataset: { act: "supprimer" }, disabled: false, textContent: m[2],
          classList: { contains: (c) => classes.has(c), toggle: (c, f) => { f ? classes.add(c) : classes.delete(c); }, add: (c) => classes.add(c), remove: (c) => classes.delete(c) },
          closest: (s) => (s === ".mv-carte" ? carte : null),
        });
      }
      dessin = { ecritures: dessins.length, boutons };
    }
    return dessin.boutons;
  };

  const horloge = { t: 1_800_000_000_000 };
  const deux = (x) => String(x).padStart(2, "0");
  const heureLocale = (ms) => {      // comme le serveur l'écrit : l'heure locale, sans fuseau
    const d = new Date(ms);
    return `${d.getFullYear()}-${deux(d.getMonth() + 1)}-${deux(d.getDate())}T${deux(d.getHours())}:${deux(d.getMinutes())}:${deux(d.getSeconds())}`;
  };
  const classeDate = class extends Date { static now() { return horloge.t; } };
  const reponse = (status, corps) => ({ ok: status < 400, status, json: async () => corps });
  const api = async (url, options = {}) => {
    const methode = options.method || "GET";
    serveur.appels.push(`${methode} ${url}`);
    if (url === "/api/analyses/abc/videos" && methode === "GET") {
      if (serveur.lecturePanne) throw new Error(serveur.lecturePanne);   // un serveur occupé, un hoquet de réseau
      return { videos: serveur.prises.map((x) => ({ ...x })) };
    }
    const m = /^\/api\/analyses\/abc\/videos\/(\d+)$/.exec(url);
    if (m && methode === "DELETE") {
      if (serveur.refus) throw new Error(serveur.refus);
      const n = Number(m[1]);
      const p = serveur.prises.find((x) => x.n === n);
      serveur.prises = serveur.prises.filter((x) => x.n !== n);
      const nom = `prise-abc-${n}-20261125-120000`;
      serveur.corbeille.push({ nom, p });
      return { ok: true, corbeille: nom };
    }
    const tr = /^\/api\/analyses\/abc\/videos\/(\d+)\/transcrire$/.exec(url);
    if (tr && methode === "POST") {
      if (serveur.refus) throw new Error(serveur.refus);
      const prise = serveur.prises.find((x) => x.n === Number(tr[1]));
      prise.transcription = { etat: "en_cours", detail: "", debut: heureLocale(horloge.t), duree_estimee: 120 };
      return { video: prise };
    }
    if (url === "/api/corbeille/restaurer" && methode === "POST") {
      const { nom } = JSON.parse(options.body);
      const t = serveur.corbeille.find((x) => x.nom === nom);
      if (!t) throw new Error("Cet élément n'est plus dans la corbeille.");
      serveur.corbeille = serveur.corbeille.filter((x) => x !== t);
      serveur.prises.push(t.p);
      return { ok: true };
    }
    throw new Error(`inconnu : ${methode} ${url}`);
  };

  const ctx = {
    console, Date: classeDate, Map, Set, URLSearchParams, encodeURIComponent,
    Option: function (texte, valeur) { this.text = texte; this.value = valeur; },   // `ouvrir` (rouvert par « Refaire ») remplit ses menus
    window: { addEventListener() {} },
    document: { querySelector: faux, querySelectorAll: (s) => (s === '#liste-videos button[data-act="supprimer"]' ? boutonsDeLaListe() : []), addEventListener() {}, createElement: () => faux("creer"), body: faux("body"), hidden: false },
    navigator: { mediaDevices: { enumerateDevices: async () => [], getUserMedia: async () => { throw Object.assign(new Error("absent"), { name: "NotFoundError" }); } } },
    localStorage: { getItem: () => null, setItem() {} },
    setTimeout: (f, ms) => { minuteries.push({ f, ms }); return minuteries.length; },
    clearTimeout() {}, setInterval: () => 0, clearInterval() {},
    fetch: async () => ({ ok: true, status: 200, json: async () => ({ libre: 1e12 }) }),
    AbortSignal: { timeout: () => undefined },
  };
  ctx.window.window = ctx.window;
  vm.createContext(ctx);
  vm.runInContext(source("notes.js"), ctx);
  vm.runInContext(source("transcription-prises.js"), ctx);
  vm.runInContext(source("enregistreur.js"), ctx);
  ctx.window.Enregistreur.brancher({ api, toast: (message, action, duree) => toasts.push({ message, action, duree }), phraseErreur: (e) => e.message });
  ctx.window.Enregistreur.monterListe("abc");
  await ticks();

  const page = {
    serveur, faux, toasts, horloge,
    avancer: (ms) => { horloge.t += ms; },
    async declencher(ms) {
      for (const m of minuteries.filter((x) => x.ms === ms)) { minuteries.splice(minuteries.indexOf(m), 1); m.f(); await ticks(); }
    },
    bouton: (n) => boutonsDeLaListe().find((b) => b.closest(".mv-carte").dataset.n === String(n)),
    libelle: (n) => page.bouton(n).textContent,
    arme: (n) => page.bouton(n).classList.contains("confirmer"),
    async cliquerSuppr(n) {
      const b = page.bouton(n);
      for (const f of ecouteurs["#liste-videos|click"] || []) f({ target: { closest: (s) => (s === "button[data-act]" ? b : null) } });
      await ticks();
    },
    // Un clic sur le bouton `act` de la carte de la prise `n` (un bouton qu'on invente : le dessin de la liste est du texte).
    async cliquer(n, act) {
      const carte = { dataset: { n: String(n) }, querySelector: (s) => faux(`carte ${s}`) };
      const b = { dataset: { act }, disabled: false, closest: (s) => (s === ".mv-carte" ? carte : null) };
      for (const f of ecouteurs["#liste-videos|click"] || []) f({ target: { closest: (s) => (s === "button[data-act]" ? b : null) } });
      await ticks();
      return b;
    },
    // Le HTML de la carte de la prise `n`, tel que le dernier dessin de la liste l'a posé.
    carte(n) {
      const dessins = ecrits.filter((e) => e.el === "#liste-videos" && e.prop === "innerHTML");
      const html = dessins.length ? dessins[dessins.length - 1].valeur : "";
      return html.split("<article").slice(1).find((m) => m.includes(`data-n="${n}"`)) || "";
    },
    minuteries: (ms) => minuteries.filter((x) => x.ms === ms).length,
    lectures: () => serveur.appels.filter((x) => x === "GET /api/analyses/abc/videos").length,
    async quitterLeChamp() { for (const f of ecouteurs["creer|blur"] || []) f(); await ticks(); },
    supprimes: () => serveur.appels.filter((x) => x.startsWith("DELETE")),
    dernierToast: () => toasts[toasts.length - 1],
    async revoir(video) { ctx.window.Enregistreur.revoir("abc", video); await ticks(); },
    async cliquerRefaire() { await faux("#rev-refaire").onclick(); await ticks(); },
    async recharger() { ctx.window.Enregistreur.monterListe("abc"); await ticks(); },
  };
  return page;
}

const scenarios = [];
const cas = (nom, f) => scenarios.push([nom, f]);

cas("Mes vidéos : un premier clic arme (« Confirmer ? »), rien n'est supprimé", async () => {
  const p = await ouvrir([prise(1), prise(2)]);
  assert.strictEqual(p.libelle(1), "Supprimer");
  await p.cliquerSuppr(1);
  assert.strictEqual(p.libelle(1), "Confirmer ?");
  assert.strictEqual(p.arme(1), true);
  assert.strictEqual(p.arme(2), false);
  assert.deepStrictEqual(p.supprimes(), []);
});

cas("Mes vidéos : un second clic avant 700 ms est ignoré, un autre après supprime la prise", async () => {
  const p = await ouvrir([prise(1), prise(2)]);
  await p.cliquerSuppr(1);
  p.avancer(300);
  await p.cliquerSuppr(1);
  assert.deepStrictEqual(p.supprimes(), []);
  assert.strictEqual(p.arme(1), true);
  p.avancer(500);
  await p.cliquerSuppr(1);
  assert.deepStrictEqual(p.supprimes(), ["DELETE /api/analyses/abc/videos/1"]);
  assert.deepStrictEqual(p.serveur.prises.map((x) => x.n), [2]);
});

cas("Mes vidéos : après la suppression, le toast dit « gardée 7 jours » et Annuler remet la prise", async () => {
  const p = await ouvrir([prise(1), prise(2)]);
  await p.cliquerSuppr(1);
  p.avancer(800);
  await p.cliquerSuppr(1);
  const t = p.dernierToast();
  assert.strictEqual(t.message, "Vidéo supprimée, gardée 7 jours");
  assert.strictEqual(t.action.libelle, "Annuler");
  await t.action.faire();
  await ticks();
  assert.deepStrictEqual(p.serveur.prises.map((x) => x.n).sort(), [1, 2]);
  assert.strictEqual(p.serveur.corbeille.length, 0);
});

cas("Mes vidéos : un redessin de la liste pendant la confirmation garde le bouton armé", async () => {
  const p = await ouvrir([prise(1), prise(2)]);
  await p.cliquerSuppr(1);
  p.avancer(1000);
  await p.recharger();                                          // la liste se relit (après une autre action) et se redessine
  assert.strictEqual(p.arme(1), true, p.libelle(1));
  assert.strictEqual(p.libelle(1), "Confirmer ?");
  assert.strictEqual(p.arme(2), false);
  p.avancer(3100);
  await p.recharger();
  assert.strictEqual(p.libelle(1), "Supprimer");                // passé 3 s, le redessin ne l'arme plus
});

cas("Mes vidéos : armer un second bouton désarme le premier", async () => {
  const p = await ouvrir([prise(1), prise(2)]);
  await p.cliquerSuppr(1);
  p.avancer(100);
  await p.cliquerSuppr(2);
  assert.strictEqual(p.arme(1), false);
  assert.strictEqual(p.arme(2), true);
});

cas("Mes vidéos : sans second clic, le bouton redevient « Supprimer » après 3 s", async () => {
  const p = await ouvrir([prise(1)]);
  await p.cliquerSuppr(1);
  p.avancer(3100);
  await p.declencher(3100);
  assert.strictEqual(p.libelle(1), "Supprimer");
  assert.deepStrictEqual(p.supprimes(), []);
});

cas("Mes vidéos : un refus du serveur s'affiche, la prise reste, le bouton redevient « Supprimer »", async () => {
  const p = await ouvrir([prise(1)]);
  p.serveur.refus = "Le rangement tourne déjà : attends qu'il finisse.";
  await p.cliquerSuppr(1);
  p.avancer(800);
  await p.cliquerSuppr(1);
  assert.strictEqual(p.dernierToast().message, "Le rangement tourne déjà : attends qu'il finisse.");
  assert.strictEqual(p.libelle(1), "Supprimer");
  assert.deepStrictEqual(p.serveur.prises.map((x) => x.n), [1]);
});

cas("Refaire : un premier clic demande « Confirmer ? », rien n'est supprimé", async () => {
  const p = await ouvrir([prise(1)]);
  await p.revoir(prise(1));
  assert.strictEqual(p.faux("#rev-refaire").textContent, "Refaire");
  await p.cliquerRefaire();
  assert.strictEqual(p.faux("#rev-refaire").textContent, "Confirmer ?");
  assert.strictEqual(p.faux("#rev-refaire").classList.contains("confirmer"), true);
  assert.deepStrictEqual(p.supprimes(), []);
});

cas("Refaire : un second clic avant 700 ms est ignoré, un autre après supprime la prise", async () => {
  const p = await ouvrir([prise(1)]);
  await p.revoir(prise(1));
  await p.cliquerRefaire();
  p.avancer(300);
  await p.cliquerRefaire();
  assert.deepStrictEqual(p.supprimes(), []);
  assert.strictEqual(p.faux("#rev-refaire").textContent, "Confirmer ?");
  p.avancer(500);
  await p.cliquerRefaire();
  assert.deepStrictEqual(p.supprimes(), ["DELETE /api/analyses/abc/videos/1"]);
  assert.deepStrictEqual(p.serveur.prises, []);
});

cas("Refaire : sans second clic, le bouton redevient « Refaire » après 3 s", async () => {
  const p = await ouvrir([prise(1)]);
  await p.revoir(prise(1));
  await p.cliquerRefaire();
  p.avancer(3100);
  await p.declencher(3100);
  assert.strictEqual(p.faux("#rev-refaire").textContent, "Refaire");
  assert.deepStrictEqual(p.supprimes(), []);
});

cas("Refaire : ouvrir la revue d'une autre prise remet le bouton à « Refaire »", async () => {
  const p = await ouvrir([prise(1), prise(2)]);
  await p.revoir(prise(1));
  await p.cliquerRefaire();
  assert.strictEqual(p.faux("#rev-refaire").textContent, "Confirmer ?");
  await p.revoir(prise(2));
  assert.strictEqual(p.faux("#rev-refaire").textContent, "Refaire");
  p.avancer(800);
  await p.cliquerRefaire();                                    // premier clic sur la nouvelle prise : arme, ne supprime pas
  assert.deepStrictEqual(p.supprimes(), []);
});

/* ------------------------------------------------------------------ « Transcrire » */
const bouton_transcrire = /<button type="button" class="bouton petit fantome" data-act="transcrire"( disabled)?>([^<]*)<\/button>/;
const debut_en_cours = "2026-11-26T10:00:00";
const en_cours = (plus = {}) => ({ etat: "en_cours", detail: "", debut: debut_en_cours, duree_estimee: 120, ...plus });

cas("Transcrire : chaque prise finie a son bouton actif, une prise abîmée n'en a pas, une ancienne prise se dessine sans erreur", async () => {
  const ancienne = { n: 1, titre: "Vieille prise", etat: "gardee", duree: 12, taille: 1, cree: "2026-11-01T10:00:00", dans_swipe: true };
  const p = await ouvrir([ancienne, prise(2), prise(3, { etat: "interrompue", erreur: "La vidéo n'a pas pu être réparée." })]);
  for (const n of [1, 2]) {
    const m = bouton_transcrire.exec(p.carte(n));
    assert.ok(m, `prise ${n} : pas de bouton`);
    assert.deepStrictEqual([m[1], m[2]], [undefined, "Transcrire"], `prise ${n}`);
  }
  assert.strictEqual(bouton_transcrire.exec(p.carte(3)), null);
  assert.ok(!p.carte(1).includes("Voir la transcription"));
});

cas("Transcrire : le clic lance la transcription, la carte dit « environ 2 min » et le bouton des autres prises est grisé", async () => {
  const p = await ouvrir([prise(1), prise(2)]);
  await p.cliquer(1, "transcrire");
  assert.deepStrictEqual(p.serveur.appels.filter((x) => x.startsWith("POST")), ["POST /api/analyses/abc/videos/1/transcrire"]);
  assert.ok(p.carte(1).includes("Transcription… environ 2 min"), p.carte(1));
  assert.strictEqual(bouton_transcrire.exec(p.carte(1))[1], " disabled");     // celle qui tourne
  assert.strictEqual(bouton_transcrire.exec(p.carte(2))[1], " disabled");     // et les autres : une seule à la fois
  assert.ok(!p.carte(2).includes("Transcription…"));
});

cas("Transcrire : tant qu'elle tourne la liste se relit toute seule toutes les 2 s, puis elle s'arrête quand c'est prêt", async () => {
  const p = await ouvrir([prise(1)]);
  assert.strictEqual(p.minuteries(2000), 0);                                  // rien ne tourne : aucun suivi
  await p.cliquer(1, "transcrire");
  assert.strictEqual(p.minuteries(2000), 1);
  p.avancer(70_000);
  await p.declencher(2000);
  assert.ok(p.carte(1).includes("Transcription… environ 1 min"), p.carte(1));  // le temps passe, la liste le dit
  assert.strictEqual(p.minuteries(2000), 1);                                  // et le suivi continue
  p.serveur.prises[0].transcription = { etat: "pret", detail: "", debut: debut_en_cours, duree_estimee: 120 };
  await p.declencher(2000);
  assert.strictEqual(p.minuteries(2000), 0);                                  // fini : plus de relecture
  const m = bouton_transcrire.exec(p.carte(1));
  assert.deepStrictEqual([m[1], m[2]], [undefined, "Retranscrire"]);
  assert.ok(p.carte(1).includes('href="/media/abc/videos/1/transcription.md"'), p.carte(1));
  assert.ok(p.carte(1).includes("Voir la transcription"));
  assert.ok(!p.carte(1).includes("Transcription…"));
});

cas("Transcrire : une transcription déjà en cours quand la page s'ouvre est suivie sans clic", async () => {
  const p = await ouvrir([prise(1, { transcription: en_cours() })]);
  assert.strictEqual(p.minuteries(2000), 1);
  assert.ok(p.carte(1).includes("Transcription…"), p.carte(1));
});

cas("Transcrire : pendant la saisie d'un titre la relecture attend (elle effacerait le champ), puis reprend", async () => {
  const p = await ouvrir([prise(1, { transcription: en_cours() })]);
  await p.cliquer(1, "renommer");
  const avant = p.lectures();
  await p.declencher(2000);
  assert.strictEqual(p.lectures(), avant);                // rien relu, rien redessiné
  assert.strictEqual(p.minuteries(2000), 1);              // mais le suivi reste programmé
  await p.quitterLeChamp();                               // titre inchangé : la liste se redessine
  await p.declencher(2000);
  assert.strictEqual(p.lectures(), avant + 1);
});

cas("Transcrire : une relecture qui rate ne coupe pas le suivi, la carte passe à « prête » dès que le serveur répond", async () => {
  const p = await ouvrir([prise(1, { transcription: en_cours() })]);
  assert.strictEqual(p.minuteries(2000), 1);
  p.serveur.lecturePanne = "Le serveur ne répond pas.";
  for (let i = 0; i < 3; i++) {                                              // trois relectures ratées de suite
    await p.declencher(2000);
    assert.strictEqual(p.minuteries(2000), 1, `relecture ${i + 1} ratée : le suivi doit rester programmé`);
  }
  assert.ok(p.carte(1).includes("Transcription…"), p.carte(1));               // la carte ne ment pas : on ne sait rien de plus
  assert.strictEqual(p.toasts.length, 0, "une relecture de fond ratée ne doit pas empiler des messages toutes les 2 s");
  p.serveur.lecturePanne = "";
  p.serveur.prises[0].transcription = { etat: "pret", detail: "", debut: debut_en_cours, duree_estimee: 120 };
  await p.declencher(2000);
  assert.strictEqual(p.minuteries(2000), 0);                                  // fini : plus de relecture
  assert.ok(p.carte(1).includes("Voir la transcription"), p.carte(1));
  assert.ok(!p.carte(1).includes("Transcription…"));
});

cas("Mes vidéos : une lecture de la liste qui rate à l'ouverture le dit (un message), sans suivi quand rien ne tourne", async () => {
  const p = await ouvrir([prise(1)]);
  p.serveur.lecturePanne = "Le serveur ne répond pas.";
  await p.recharger();
  assert.strictEqual(p.dernierToast().message, "Le serveur ne répond pas.");
  assert.strictEqual(p.minuteries(2000), 0);
});

cas("Transcrire : un refus du serveur s'affiche tel quel, rien ne tourne, le bouton reste « Transcrire »", async () => {
  const p = await ouvrir([prise(1)]);
  p.serveur.refus = "Une transcription tourne déjà : attends qu'elle finisse.";
  await p.cliquer(1, "transcrire");
  assert.strictEqual(p.dernierToast().message, "Une transcription tourne déjà : attends qu'elle finisse.");
  assert.strictEqual(p.minuteries(2000), 0);
  assert.deepStrictEqual([bouton_transcrire.exec(p.carte(1))[1], bouton_transcrire.exec(p.carte(1))[2]], [undefined, "Transcrire"]);
});

cas("Transcrire : une erreur dite par le serveur s'affiche sur la carte, avec « Transcrire » pour relancer", async () => {
  const raison = "Cette prise n'a pas de son : rien à transcrire.";
  const p = await ouvrir([prise(1, { transcription: { etat: "erreur", detail: raison } })]);
  assert.ok(p.carte(1).includes(raison.replace(/'/g, "&#39;")), p.carte(1));      // l'apostrophe passe par l'échappement HTML
  assert.strictEqual(bouton_transcrire.exec(p.carte(1))[2], "Transcrire");
  assert.strictEqual(p.minuteries(2000), 0);
});

(async () => {
  for (const [nom, f] of scenarios) {
    let ok = true, detail = "";
    try { await f(); } catch (e) { ok = false; detail = String((e && e.stack) || e).split("\n").slice(0, 3).join(" ").slice(0, 600); }
    console.log(JSON.stringify({ nom, ok, detail }));
  }
})();
