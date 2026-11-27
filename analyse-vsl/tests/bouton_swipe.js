// Essai du clic sur « Ranger dans mon swipe » (static/app.js) dans un faux navigateur : l'onglet d'attente s'ouvre-t-il
// au bon moment, et que se passe-t-il quand le navigateur le bloque ou que le rangement ne part pas ? app.js tourne tel
// quel ; la page, le réseau et le temps sont des doubles. Lancé par tests/test_attente_swipe.py (qui saute si `node`
// manque). Chaque scénario écrit une ligne JSON {"nom", "ok", "detail"}.
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const source = fs.readFileSync(path.join(__dirname, "..", "static", "app.js"), "utf8");
const BLOQUE = "Ton navigateur a bloqué l'onglet de suivi : le texte d'avancement, en haut, dira quand c'est rangé.";

// Un élément de page qui accepte tout : on lit ce que app.js y a écrit, et ses méthodes ne font rien.
function monter(journal, ecrits) {
  const registre = {};
  const faux = (nom) => {
    if (registre[nom]) return registre[nom];
    const valeurs = {};
    const el = new Proxy(function () {}, {
      get(_, p) {
        if (p in valeurs) return valeurs[p];
        if (p === "then" || typeof p === "symbol") return undefined;
        if (p === "classList") return { contains: () => false, add() {}, remove() {}, toggle() {} };
        if (p === "style" || p === "dataset") return (valeurs[p] = {});
        if (p === "querySelectorAll") return () => [];
        if (p === "querySelector") return (s) => faux(`${nom} ${s}`);
        return (...args) => faux(`${nom}.${String(p)}()`);
      },
      set(_, p, v) { valeurs[p] = v; ecrits.push({ el: nom, prop: p, valeur: v }); return true; },
      apply() { return faux(`${nom}()`); },
    });
    return (registre[nom] = el);
  };
  return faux;
}

async function essayer({ ouverture, reponsePost }) {
  const journal = [];
  const ecrits = [];
  const faux = monter(journal, ecrits);
  const onglet = ouverture === "bloque" ? null : {
    closed: false,
    close() { journal.push("onglet.close"); this.closed = true; },
    set location(u) { journal.push(`onglet.location=${u}`); },
  };
  const ctx = {
    console, URLSearchParams, encodeURIComponent, Object, JSON, Math, Date, Promise, Error, TypeError,
    window: {
      DocVSL: { echapper: (s) => String(s), tc: (t) => String(t) },
      addEventListener() {},
      open: (u, cible) => { journal.push(`open ${u}`); return onglet; },
    },
    document: { querySelector: faux, querySelectorAll: () => [], addEventListener() {}, createElement: () => faux("creer"), body: faux("body"), title: "", hidden: false },
    location: { pathname: "/vsl/abc", search: "" },
    history: { pushState() {} },
    localStorage: { getItem: () => null, setItem() {} },
    setTimeout: () => 0,
    clearTimeout() {},
    fetch: async (url, options = {}) => {
      const methode = options.method || "GET";
      if (methode === "POST" && url.endsWith("/ranger")) {
        journal.push("POST /ranger");
        await new Promise((r) => setImmediate(r)); // la réponse arrive plus tard que l'appel
        if (reponsePost === "reseau") throw new TypeError("Failed to fetch");
        if (reponsePost === "refus") return { ok: false, status: 409, json: async () => ({ erreur: "Le rangement tourne déjà" }) };
        journal.push("réponse OK");
        return { ok: true, status: 200, json: async () => ({ ok: true }) };
      }
      const swipe = methode === "GET" && journal.includes("réponse OK") ? { etape: "pdf", detail: "Fiche PDF" } : {};
      return { ok: true, status: 200, json: async () => ({ meta: { etape: "attente", titre: "T", swipe }, transcript: { paragraphes: [] } }) };
    },
  };
  vm.createContext(ctx);
  vm.runInContext(fs.readFileSync(path.join(__dirname, "..", "static", "confort.js"), "utf8"), ctx);   // app.js s'appuie sur window.Confort
  vm.runInContext(source, ctx);
  const vide = () => new Promise((r) => setImmediate(r));
  for (let i = 0; i < 6; i++) await vide(); // le routeur ouvre l'analyse « abc »
  journal.length = 0;
  ecrits.length = 0;
  const clic = faux("#bouton-swipe").onclick();
  const avantLaReponse = [...journal]; // ce qui s'est passé avant le premier `await` du clic
  await clic;
  for (let i = 0; i < 4; i++) await vide();
  const toasts = ecrits.filter((e) => e.el === "#toast" && e.prop === "innerHTML").map((e) => e.valeur);
  return { journal, avantLaReponse, toasts };
}

const resultats = [];
function verifier(nom, conditions, r) {
  const rates = Object.entries(conditions).filter(([, ok]) => !ok).map(([quoi]) => quoi);
  const detail = rates.length ? `${rates.join(" ; ")} | ${JSON.stringify(r)}` : "";
  resultats.push({ nom, ok: rates.length === 0 });
  console.log(JSON.stringify({ nom, ok: rates.length === 0, detail }));
}

(async () => {
  let r = await essayer({ ouverture: "ok", reponsePost: "ok" });
  verifier("clic : l'onglet s'ouvre tout de suite sur about:blank, puis reçoit sa page après la réponse OK", {
    "l'onglet est ouvert avant tout appel réseau, sur about:blank": r.avantLaReponse.length === 1 && r.avantLaReponse[0] === "open about:blank",
    "l'adresse n'est donnée qu'après la réponse OK du rangement": r.journal.join(" > ") === "open about:blank > POST /ranger > réponse OK > onglet.location=/static/attente-swipe.html?id=abc",
    "aucun paramètre « avant »": !r.journal.some((l) => l.includes("avant")),
    "aucun toast d'erreur": r.toasts.length === 0,
  }, r);

  r = await essayer({ ouverture: "ok", reponsePost: "refus" });
  verifier("clic : le rangement est refusé, l'onglet vide est refermé et ne reçoit jamais de page", {
    "l'onglet est fermé": r.journal.includes("onglet.close"),
    "aucune adresse donnée à l'onglet": !r.journal.some((l) => l.startsWith("onglet.location")),
    "le toast dit le refus": r.toasts.some((t) => t.includes("Le rangement tourne déjà")),
  }, r);

  r = await essayer({ ouverture: "ok", reponsePost: "reseau" });
  verifier("clic : l'app est coupée, l'onglet vide est refermé", {
    "l'onglet est fermé": r.journal.includes("onglet.close"),
    "aucune adresse donnée à l'onglet": !r.journal.some((l) => l.startsWith("onglet.location")),
    "le toast dit que l'app ne répond plus": r.toasts.some((t) => t.includes("L'app ne répond plus")),
  }, r);

  r = await essayer({ ouverture: "bloque", reponsePost: "ok" });
  verifier("clic : le navigateur bloque l'onglet, un toast le dit et le rangement part quand même", {
    "le toast dit où suivre le rangement": r.toasts.some((t) => t.includes(BLOQUE)),
    "le rangement est parti": r.journal.includes("POST /ranger"),
    "rien n'est fermé ni redirigé": !r.journal.some((l) => l.startsWith("onglet")),
  }, r);

  process.exitCode = resultats.every((x) => x.ok) ? 0 : 1;
})();
