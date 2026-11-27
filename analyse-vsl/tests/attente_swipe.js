// Essai de la page d'attente du bouton « Ranger dans mon swipe » (static/attente-swipe.html), dans un faux navigateur :
// le temps et les réponses du serveur sont scriptés, rien ne touche au réseau. Lancé par tests/test_attente_swipe.py
// (qui saute si `node` manque) ; à la main : `node tests/attente_swipe.js`. Chaque scénario écrit une ligne JSON
// {"nom", "ok", "detail"} ; le test Python en vérifie la liste complète.
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const html = fs.readFileSync(path.join(__dirname, "..", "static", "attente-swipe.html"), "utf8");
const script = html.split("<script>")[1].split("</script>")[0];

// Une réponse du serveur : { swipe } (200), { status, erreur } (une erreur HTTP) ou { reseau: true } (la requête n'aboutit pas).
const etat = (swipe) => ({ swipe });
const enCours = (etape) => etat({ etape, detail: etape, fiche: { chemin: "a-moi/swipe-vsl/x/fiche.md" } });
const CHEMIN = "a-moi/swipe-vsl/x/fiche.md";
const fini = (swipe = {}) => etat({ etape: "fini", range_le: "T1", fiche: { chemin: CHEMIN }, ...swipe });

async function scenario(reponses, { arret = 60 } = {}) {
  const els = {};
  // « #chemin » est caché dans le HTML au départ.
  const el = (s) => (els[s] ||= { className: "", textContent: "", hidden: s === "#chemin", href: "" });
  let maintenant = 1_000_000;
  const file = [];
  const remplacements = [];
  let appels = 0;
  const ctx = {
    URLSearchParams, encodeURIComponent, console,
    location: { search: "?id=abc", replace: (u) => remplacements.push(u) },
    document: { querySelector: el },
    window: {},
    Date: { now: () => maintenant },
    setTimeout: (f, ms) => file.push([maintenant + ms, f]),
    fetch: async () => {
      const r = reponses[Math.min(appels, reponses.length - 1)];
      appels++;
      if (r.reseau) throw new TypeError("Failed to fetch");
      if (r.status) return { ok: false, status: r.status, json: async () => ({ erreur: r.erreur }) };
      return { ok: true, status: 200, json: async () => ({ meta: { swipe: r.swipe } }) };
    },
  };
  vm.createContext(ctx);
  vm.runInContext(script, ctx);
  for (let k = 0; k < arret && remplacements.length === 0; k++) {
    await new Promise((r) => setImmediate(r));
    await new Promise((r) => setImmediate(r));
    if (!file.length) break;
    file.sort((a, b) => a[0] - b[0]);
    const [t, f] = file.shift();
    maintenant = Math.max(maintenant, t);
    f();
  }
  await new Promise((r) => setImmediate(r));
  return {
    titre: el("#titre").textContent, detail: el("#detail").textContent, chemin: el("#chemin-texte").textContent,
    cheminCache: el("#chemin").hidden,
    remplacements, appels, tourne: file.length > 0,
  };
}

const resultats = [];
function verifier(nom, conditions, r) {
  const rates = Object.entries(conditions).filter(([, ok]) => !ok).map(([quoi]) => quoi);
  const detail = rates.length ? `${rates.join(" ; ")} | ${JSON.stringify(r)}` : "";
  resultats.push({ nom, ok: rates.length === 0, detail });
  console.log(JSON.stringify({ nom, ok: rates.length === 0, detail }));
}

(async () => {
  let r = await scenario([enCours("pdf"), enCours("resume"), enCours("fiche"), fini()]);
  verifier("fini : la fiche est rangée, son chemin est affiché, le suivi s'arrête", {
    "dit que la fiche est rangée dans l'OS": /rangée dans ton OS Copywriting/.test(r.titre),
    "le chemin de la fiche est affiché": r.chemin === CHEMIN && !r.cheminCache,
    "aucune bascule vers un autre site": r.remplacements.length === 0,
    "le suivi s'arrête": !r.tourne,
    "trois lectures avant la fin": r.appels === 4,
  }, r);

  r = await scenario([enCours("pdf"), enCours("resume")], { arret: 6 });
  verifier("en cours : attend, ne s'arrête pas", {
    "aucune bascule": r.remplacements.length === 0,
    "dit que le rangement tourne": /Rangement dans mon swipe/.test(r.titre),
    "affiche l'étape": /resume/.test(r.detail),
    "le chemin n'est pas affiché": r.cheminCache,
    "le suivi tourne encore": r.tourne,
  }, r);

  r = await scenario([enCours("pdf"), etat({ etape: "erreur", detail: "Le résumé n'a pas pu être fait (claude a dépassé 600 s). Reclique sur le bouton du swipe pour réessayer." })]);
  verifier("état erreur : le détail est affiché, le suivi s'arrête", {
    "dit que le rangement a échoué": /échoué/.test(r.titre),
    "affiche le détail du serveur": /claude a dépassé 600 s/.test(r.detail),
    "le chemin n'est pas affiché": r.cheminCache,
    "le suivi s'arrête": !r.tourne,
  }, r);

  r = await scenario([enCours("pdf"), { status: 500, erreur: "boum" }, fini()]);
  verifier("un 500 passager, puis fini : la fin s'affiche", {
    "la fin est affichée": /rangée dans ton OS Copywriting/.test(r.titre) && r.chemin === CHEMIN,
    "les trois lectures ont eu lieu": r.appels === 3,
  }, r);

  r = await scenario([enCours("pdf"), { reseau: true }, { reseau: true }, fini()]);
  verifier("une panne réseau passagère, puis fini : la fin s'affiche", {
    "la fin est affichée": /rangée dans ton OS Copywriting/.test(r.titre) && r.chemin === CHEMIN,
  }, r);

  r = await scenario([{ status: 404, erreur: "analyse introuvable" }]);
  verifier("404 : le suivi s'arrête", {
    "une seule lecture, plus de nouvelle tentative": r.appels === 1 && !r.tourne,
    "dit que le rangement ne peut pas être suivi": /ne peut pas être suivi/.test(r.titre),
  }, r);

  r = await scenario([{ status: 500, erreur: "boum" }], { arret: 10 });
  verifier("un 500 qui dure : le suivi réessaie sans s'arrêter", {
    "plusieurs lectures": r.appels > 3,
    "le suivi tourne encore": r.tourne,
  }, r);

  r = await scenario([etat({})], { arret: 6 });
  verifier("aucun état : « Démarrage… »", {
    "dit Démarrage": r.detail === "Démarrage…",
    "le suivi tourne encore": r.tourne,
  }, r);

  process.exitCode = resultats.every((x) => x.ok) ? 0 : 1;
})();
