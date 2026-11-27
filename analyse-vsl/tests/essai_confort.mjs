// Essai navigateur du confort de travail (static/confort.js + son câblage dans app.js), dans un vrai Chrome sans fenêtre.
//
//     timeout 400 node tests/essai_confort.mjs
//
// Ce que seul un vrai navigateur sait : le piège du focus, Échap, le clic sur le fond, l'Espace sur la vidéo (un seul
// effet), le transcript qui suit un saut en pause, la lecture qui reprend après Entrée, les listes qui défilent, « Voir
// tout », la recherche de la bibliothèque. Même méthode que tests/essai_enregistreur.mjs : un décor jetable (trois
// analyses d'essai dont une avec une vidéo de 46 s faite par ffmpeg), le serveur d'essai (tests/serveur_essai.py, sur un
// port libre : jamais 8777, jamais le vrai data/), un Chrome à profil temporaire (jamais celui de Marie) piloté par le
// protocole CDP, avec de vraies touches et de vraies souris. Une ligne OK ou ÉCHEC par preuve, puis une ligne de bilan ;
// tout est tué dans un `finally`, et l'essai s'arrête de lui-même au bout de 380 s.
//
// `ESSAI_SEULEMENT=a,b` ne rejoue que ces preuves ; `ESSAI_GARDER=1` garde le décor après l'essai ; `ESSAI_CAPTURES=<dossier>`
// y dépose une capture d'écran des états à regarder (l'aide ouverte, « Voir tout », la bibliothèque filtrée).
import { spawn, execFileSync } from "node:child_process";
import fs from "node:fs";
import net from "node:net";
import os from "node:os";
import path from "node:path";
import { AsyncLocalStorage } from "node:async_hooks";
import { fileURLToPath } from "node:url";

const AV = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const LIMITE_TOTALE = 380_000;
const LIMITE_PREUVE = 40_000;      // une preuve qui dépasse est abandonnée (ECHEC), puis la page est rechargée
const DELAI_CDP = 20_000;
const ANALYSE = "essai";
const DUREE = 46;                  // secondes de la vidéo d'essai

const dormir = (ms) => new Promise((r) => setTimeout(r, ms));
const contexte = new AsyncLocalStorage();
const abandonnee = () => !!contexte.getStore()?.abandonnee;
async function attendre(fn, delai = 8000, quoi = "une condition", pas = 100) {
  const fin = Date.now() + delai;
  let derniere;
  while (Date.now() < fin) {
    if (abandonnee()) throw new Error("preuve abandonnée");
    try {
      const v = await fn();
      if (v) return v;
    } catch (e) { derniere = e; }
    await dormir(pas);
  }
  throw new Error(`délai dépassé (${delai / 1000} s) : ${quoi}${derniere ? ` [${derniere.message}]` : ""}`);
}

// ------------------------------------------------------------------ les processus lancés, tous tués à la fin
const enfants = new Set();
function lancer(commande, args, options = {}) {
  const e = spawn(commande, args, { stdio: ["ignore", "pipe", "pipe"], ...options });
  e.journal = "";
  e.stdout.on("data", (d) => { e.journal = (e.journal + d).slice(-4000); });
  e.stderr.on("data", (d) => { e.journal = (e.journal + d).slice(-4000); });
  e.fini = new Promise((r) => e.once("exit", r));
  enfants.add(e);
  e.once("exit", () => enfants.delete(e));
  return e;
}
async function tuer(e) {
  if (!e || e.exitCode !== null || e.signalCode !== null) return;
  e.kill("SIGKILL");
  await Promise.race([e.fini, dormir(3000)]);
}
async function toutTuer() { await Promise.all([...enfants].map(tuer)); }
const portLibre = () => new Promise((res, rej) => {
  const s = net.createServer();
  s.once("error", rej);
  s.listen(0, "127.0.0.1", () => { const p = s.address().port; s.close(() => res(p)); });
});

// ------------------------------------------------------------------ le décor
const PHRASE = "Une phrase assez longue pour que chaque paragraphe prenne plusieurs lignes dans sa colonne, et que le texte déborde de l'écran.";
const paragraphes = Array.from({ length: 60 }, (_, i) => ({
  id: `p${i + 1}`, debut: i * 0.75, fin: i * 0.75 + 0.7, texte: `Paragraphe ${i + 1}. ${PHRASE} ${PHRASE}`, traduction: `Paragraphe ${i + 1}. ${PHRASE}`,
  segments: [{ debut: i * 0.75, fin: i * 0.75 + 0.7, texte: `Paragraphe ${i + 1}. ${PHRASE} ${PHRASE}` }],
}));
// 10 commentaires courts toutes les 4 s (de 4 à 40 s) et un commentaire très long à 2 s : la liste déborde du panneau.
const LONG = Array.from({ length: 14 }, (_, i) => `Ligne ${i + 1} de ce long commentaire que Marie a écrit.`).join("\n");
const commentaires = [
  { id: "long", t: 2, texte: LONG, cree: "2026-11-25T10:00:00Z" },
  ...Array.from({ length: 10 }, (_, i) => ({ id: `c${i + 1}`, t: 4 * (i + 1), texte: `Remarque courte numéro ${i + 1}`, cree: "2026-11-25T10:00:00Z" })),
];
const ecrireNotes = (data) => fs.writeFileSync(path.join(data, ANALYSE, "notes.json"), JSON.stringify({ version: 1, commentaires, surlignages: [], objets: [] }));

function monterDonnees(dossier) {
  const data = path.join(dossier, "data");
  const d = path.join(data, ANALYSE);
  fs.mkdirSync(d, { recursive: true });
  execFileSync("ffmpeg", ["-nostdin", "-loglevel", "error", "-y",
    "-f", "lavfi", "-i", `testsrc=size=640x360:rate=30:duration=${DUREE}`, "-f", "lavfi", "-i", `sine=frequency=440:duration=${DUREE}`,
    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", path.join(d, "video.mp4")], { timeout: 60_000 });
  fs.writeFileSync(path.join(d, "meta.json"), JSON.stringify({
    id: ANALYSE, url: "https://example.org/essai", titre: "Analyse d'essai", etape: "pret", detail: "",
    cree: "2026-11-21T10:00:00", duree: DUREE, auteur: "Essai",
  }));
  fs.writeFileSync(path.join(d, "transcript.json"), JSON.stringify({ langue: "en", langue_traduction: "fr", paragraphes }));
  ecrireNotes(data);
  // Deux autres analyses, pour la recherche et le tri de la bibliothèque (la liste ne lit que meta.json et notes.json).
  for (const [id, titre, auteur, duree, cree, remarque] of [
    ["zebre", "Zèbre en vitesse", "Marie Dupont", 30, "2026-11-22T10:00:00", ""],
    ["eclair", "Éclair magique", "Paul Martin", 90, "2026-11-23T10:00:00", "le mot parapluie est ici"],
  ]) {
    const dossierA = path.join(data, id);
    fs.mkdirSync(dossierA, { recursive: true });
    fs.writeFileSync(path.join(dossierA, "meta.json"), JSON.stringify({ id, url: `https://example.org/${id}`, titre, etape: "pret", detail: "", cree, duree, auteur }));
    fs.writeFileSync(path.join(dossierA, "notes.json"), JSON.stringify({ version: 1, commentaires: remarque ? [{ id: "r", t: 1, texte: remarque, cree }] : [], surlignages: [], objets: [] }));
  }
  return data;
}

class Serveur {
  constructor(port, data) { this.port = port; this.data = data; this.proc = null; }
  get url() { return `http://127.0.0.1:${this.port}`; }
  async demarrer() {
    this.proc = lancer("python3", [path.join(AV, "tests", "serveur_essai.py"), String(this.port), this.data]);
    await attendre(async () => (await fetch(`${this.url}/api/disque`).catch(() => null))?.ok, 20_000, "le serveur d'essai répond");
  }
  async tuer() { await tuer(this.proc); }
}

// ------------------------------------------------------------------ Chrome, par le protocole CDP
class Chrome {
  static async lancer(tmp) {
    const profil = fs.mkdtempSync(path.join(tmp, "profil-"));
    const args = ["--headless=new", "--mute-audio", "--remote-debugging-port=0", `--user-data-dir=${profil}`, "--window-size=1400,900",
      "--no-first-run", "--no-default-browser-check", "--autoplay-policy=no-user-gesture-required",
      "--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream", "about:blank"];
    const c = new Chrome();
    c.proc = lancer(CHROME, args);
    const port = (await attendre(() => {
      try { return fs.readFileSync(path.join(profil, "DevToolsActivePort"), "utf8").split("\n")[0]; } catch { return null; }
    }, 20_000, "Chrome écrit DevToolsActivePort")).trim();
    const cible = await attendre(async () => (await (await fetch(`http://127.0.0.1:${port}/json/list`)).json())
      .find((t) => t.type === "page"), 10_000, "une page Chrome");
    c.ws = new WebSocket(cible.webSocketDebuggerUrl);
    await new Promise((res, rej) => { c.ws.onopen = res; c.ws.onerror = () => rej(new Error("WebSocket CDP")); });
    c.id = 0; c.attentes = new Map(); c.erreursJs = [];
    c.ws.onmessage = (m) => {
      const d = JSON.parse(m.data);
      if (d.id && c.attentes.has(d.id)) { c.attentes.get(d.id)(d); c.attentes.delete(d.id); }
      else if (d.method === "Page.javascriptDialogOpening") c.ws.send(JSON.stringify({ id: ++c.id, method: "Page.handleJavaScriptDialog", params: { accept: true } }));
      else if (d.method === "Runtime.exceptionThrown") c.erreursJs.push(d.params.exceptionDetails.exception?.description || d.params.exceptionDetails.text);
    };
    await c.envoyer("Runtime.enable");
    await c.envoyer("Page.enable");
    await c.envoyer("Emulation.setDeviceMetricsOverride", { width: 1400, height: 900, deviceScaleFactor: 1, mobile: false });
    return c;
  }
  envoyer(methode, params = {}, delai = DELAI_CDP) {
    return new Promise((res, rej) => {
      if (abandonnee()) return rej(new Error(`${methode} : preuve abandonnée`));
      const i = ++this.id;
      const minuteur = setTimeout(() => { this.attentes.delete(i); rej(new Error(`${methode} : pas de réponse de Chrome en ${delai / 1000} s`)); }, delai);
      this.attentes.set(i, (d) => { clearTimeout(minuteur); if (d.error) rej(new Error(`${methode} : ${d.error.message}`)); else res(d.result); });
      this.ws.send(JSON.stringify({ id: i, method: methode, params }));
    });
  }
  async ev(expression, delai = DELAI_CDP) {
    const r = await this.envoyer("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true }, delai);
    if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description || r.exceptionDetails.text);
    return r.result.value;
  }
  async centre(selecteur) {
    const r = await this.ev(`(() => { const e = document.querySelector(${JSON.stringify(selecteur)});
      if (!e) return null; e.scrollIntoView({ block: "center" }); const b = e.getBoundingClientRect();
      return { x: b.x + b.width / 2, y: b.y + b.height / 2, w: b.width, h: b.height, desactive: !!e.disabled }; })()`);
    if (!r || !r.w || !r.h) throw new Error(`élément introuvable ou caché : ${selecteur}`);
    if (r.desactive) throw new Error(`élément grisé : ${selecteur}`);
    return r;
  }
  souris(type, x, y, buttons = 0, extra = {}) {
    return this.envoyer("Input.dispatchMouseEvent", { type, x, y, button: "left", buttons, clickCount: 1, ...extra });
  }
  async cliquer(selecteur) {
    const r = await this.centre(selecteur);
    await this.clicEn(r.x, r.y);
  }
  async clicEn(x, y) {
    await this.souris("mouseMoved", x, y);
    await this.souris("mousePressed", x, y, 1);
    await this.souris("mouseReleased", x, y, 0);
  }
  // Une touche, comme si Marie la tapait : elle va à l'élément qui a le focus.
  async touche(key, code, vk, { modifiers = 0, text } = {}) {
    const base = { key, code, windowsVirtualKeyCode: vk, modifiers };
    await this.envoyer("Input.dispatchKeyEvent", { type: text ? "keyDown" : "rawKeyDown", ...base, ...(text ? { text } : {}) });
    await this.envoyer("Input.dispatchKeyEvent", { type: "keyUp", ...base });
  }
  tab(arriere = false) { return this.touche("Tab", "Tab", 9, { modifiers: arriere ? 8 : 0 }); }
  echap() { return this.touche("Escape", "Escape", 27); }
  entree() { return this.touche("Enter", "Enter", 13, { text: "\r" }); }
  espace() { return this.touche(" ", "Space", 32, { text: " " }); }
  lettre(l) { return this.touche(l, `Key${l.toUpperCase()}`, l.toUpperCase().charCodeAt(0), { text: l }); }
  async aller(url, attenteSel) {
    await this.envoyer("Page.navigate", { url });
    await attendre(() => this.ev(`document.readyState === "complete"`), 15_000, "la page se charge");
    if (attenteSel) await attendre(() => this.visible(attenteSel), 15_000, `${attenteSel} visible`);
  }
  visible(sel) { return this.ev(`(() => { const e = document.querySelector(${JSON.stringify(sel)}); return !!e && !e.hidden && e.getBoundingClientRect().width > 0; })()`); }
  async fermer() { try { this.ws.close(); } catch { /* déjà fermé */ } await tuer(this.proc); }
}

// ------------------------------------------------------------------ les preuves
const resultats = [];
const decor = { chrome: null, serveur: null };
const SEULEMENT = (process.env.ESSAI_SEULEMENT || "").split(",").map((x) => x.trim()).filter(Boolean);

async function preuve(nom, fn) {
  const lettre = (/^\((\w+)\)/.exec(nom) || [])[1];
  if (SEULEMENT.length && !SEULEMENT.includes(lettre)) return;
  const ctx = { abandonnee: false };
  let ok = false, detail, minuteur;
  try {
    const r = await Promise.race([
      contexte.run(ctx, fn),
      new Promise((_, rej) => { minuteur = setTimeout(() => rej(new Error(`la preuve dépasse ${LIMITE_PREUVE / 1000} s`)), LIMITE_PREUVE); }),
    ]);
    ok = !!r.ok; detail = r.detail;
  } catch (e) { detail = `exception : ${e.message}`; }
  clearTimeout(minuteur);
  resultats.push({ nom, ok });
  console.log(`${ok ? "OK    " : "ÉCHEC "} ${nom} : ${detail}`);
  if (!ok) ctx.abandonnee = true;
}
let bilanFait = false;
function bilan() {
  const echecs = resultats.filter((r) => !r.ok).length;
  if (!bilanFait) console.log(`\n${resultats.length - echecs} OK, ${echecs} ÉCHEC sur ${resultats.length} preuves`);
  bilanFait = true;
  return echecs ? 1 : 0;
}

// Une page d'analyse neuve, notes remises à l'état de départ, vidéo en pause au début.
async function analyse(c, serveur) {
  ecrireNotes(serveur.data);
  await c.aller(`${serveur.url}/vsl/${ANALYSE}`, "#a-espace");
  await attendre(() => c.ev(`document.querySelectorAll("#pages-transcript .ligne").length >= 60`), 10_000, "le transcript est dessiné");
  await attendre(() => c.ev(`document.querySelector("#video").readyState >= 1`), 10_000, "la vidéo est prête");
  await c.ev(`(() => { const v = document.querySelector("#video"); v.pause(); v.currentTime = 0; document.activeElement.blur(); })()`);
  await dormir(150);
}
async function bibliotheque(c, serveur) {
  await c.aller(`${serveur.url}/`, "#biblio-outils");
}
// Une capture de la page, seulement si `ESSAI_CAPTURES` est posé : de quoi regarder ce que les mesures ne disent pas.
async function capturer(c, nom) {
  if (!process.env.ESSAI_CAPTURES) return;
  fs.mkdirSync(process.env.ESSAI_CAPTURES, { recursive: true });
  const r = await c.envoyer("Page.captureScreenshot", { format: "png" });
  fs.writeFileSync(path.join(process.env.ESSAI_CAPTURES, `${nom}.png`), Buffer.from(r.data, "base64"));
}
const etatVideo = (c) => c.ev(`(() => { const v = document.querySelector("#video"); return { pause: v.paused, t: v.currentTime, vitesse: v.playbackRate }; })()`);
// L'élément est-il entièrement dans le cadre (à 2 px près) ?
const dansLeCadre = (c, sel, cadre) => c.ev(`(() => { const e = document.querySelector(${JSON.stringify(sel)}), f = document.querySelector(${JSON.stringify(cadre)});
  if (!e || !f) return false; const a = e.getBoundingClientRect(), b = f.getBoundingClientRect(); return a.top >= b.top - 2 && a.bottom <= b.bottom + 2; })()`);
const FOCUSABLES = `a[href], button, input, select, textarea, video[controls], [tabindex]:not([tabindex="-1"])`;
// Les éléments focalisables et visibles d'une fenêtre, comme le piège du focus les compte.
const focalisablesDe = (fenetre) => `[...document.querySelectorAll(${JSON.stringify(FOCUSABLES.split(", ").map((x) => `${fenetre} ${x}`).join(", "))})].filter((e) => !e.disabled && e.getClientRects().length)`;
const dansLaCarte = (c, fenetre) => c.ev(`(() => { const f = document.querySelector(${JSON.stringify(fenetre)}); return !!f && f.contains(document.activeElement); })()`);
const actif = (c) => c.ev(`(() => { const a = document.activeElement; return a ? (a.id || a.tagName) : null; })()`);

async function main() {
  const tmp = fs.mkdtempSync(path.join(process.env.ESSAI_TMP || os.tmpdir(), "essai-confort-"));
  console.log(`Décor dans ${tmp}`);
  let chrome = null, serveur = null;
  try {
    const data = monterDonnees(tmp);
    serveur = new Serveur(await portLibre(), data);
    decor.serveur = serveur;
    await serveur.demarrer();
    console.log(`Serveur d'essai sur ${serveur.url} (jamais 8777)`);
    chrome = await Chrome.lancer(tmp);
    decor.chrome = chrome;
    const c = chrome;

    // (a) Réglages : le focus entre, Tab ne sort jamais, Maj+Tab depuis le premier va au dernier
    await preuve("(a) Réglages : le focus entre dans la fenêtre, Tab n'en sort jamais, Maj+Tab depuis le premier va au dernier", async () => {
      await bibliotheque(c, serveur);
      await c.cliquer("#bouton-reglages");
      await attendre(() => c.visible("#panneau-reglages"), 8000, "Réglages s'ouvre");
      await attendre(() => dansLaCarte(c, "#panneau-reglages"), 3000, "le focus est dans Réglages");
      const premier = await actif(c);
      const n = await c.ev(`${focalisablesDe("#panneau-reglages")}.length`);
      let dehors = 0;
      for (let i = 0; i < n + 3; i++) { await c.tab(); if (!(await dansLaCarte(c, "#panneau-reglages"))) dehors++; }
      const dernier = await c.ev(`(() => { const l = ${focalisablesDe("#panneau-reglages")}; l[0].focus(); return l[l.length - 1].id || l[l.length - 1].tagName; })()`);
      await c.tab(true);
      const apresMajTab = await actif(c);
      return { ok: premier === "reg-prenom" && n >= 5 && dehors === 0 && apresMajTab === dernier,
        detail: `focus d'ouverture « ${premier} », ${n} éléments focalisables, ${dehors} sortie(s) en ${n + 3} Tab, Maj+Tab depuis le premier → « ${apresMajTab} » (attendu « ${dernier} »)` };
    });

    // (b) Échap ferme Réglages et rend le focus au bouton qui l'a ouvert
    await preuve("(b) Réglages : Échap ferme la fenêtre et le focus revient sur le bouton « Réglages »", async () => {
      await bibliotheque(c, serveur);
      await c.cliquer("#bouton-reglages");
      await attendre(() => c.visible("#panneau-reglages"), 8000, "Réglages s'ouvre");
      await c.echap();
      await attendre(async () => !(await c.visible("#panneau-reglages")), 3000, "Réglages se ferme");
      await dormir(100);
      const f = await actif(c);
      return { ok: f === "bouton-reglages", detail: `focus après Échap : « ${f} »` };
    });

    // (c) clic sur le fond ferme ; clic dans la carte ou glisser parti de la carte non
    await preuve("(c) Réglages : un clic sur le fond ferme, pas un clic dans la carte ni un glisser parti de la carte", async () => {
      await bibliotheque(c, serveur);
      await c.cliquer("#bouton-reglages");
      await attendre(() => c.visible("#panneau-reglages"), 8000, "Réglages s'ouvre");
      const carte = await c.centre("#form-reglages .reg-aide");
      await c.clicEn(carte.x, carte.y);
      const apresCarte = await c.visible("#panneau-reglages");
      const champ = await c.centre("#reg-prenom");
      await c.souris("mouseMoved", champ.x, champ.y);
      await c.souris("mousePressed", champ.x, champ.y, 1);
      await c.souris("mouseMoved", 8, 8, 1);
      await c.souris("mouseReleased", 8, 8, 0);
      const apresGlisser = await c.visible("#panneau-reglages");
      await c.clicEn(8, 8);
      await attendre(async () => !(await c.visible("#panneau-reglages")), 3000, "Réglages se ferme sur le fond");
      return { ok: apresCarte && apresGlisser, detail: `ouverte après un clic dans la carte : ${apresCarte}, après un glisser carte → fond : ${apresGlisser} ; un clic sur le fond la ferme` };
    });

    // (d) Enregistrer : Échap ferme le panneau quand aucune prise ne tourne
    await preuve("(d) Enregistrer : Échap ferme le panneau (aucune prise), le focus revient sur « Enregistrer »", async () => {
      await analyse(c, serveur);
      await c.cliquer("#bouton-enregistrer");
      await attendre(() => c.visible("#panneau-enregistrer"), 8000, "le panneau s'ouvre");
      const dedans = await attendre(() => dansLaCarte(c, "#panneau-enregistrer"), 3000, "le focus est dans le panneau");
      await c.echap();
      await attendre(async () => !(await c.visible("#panneau-enregistrer")), 3000, "le panneau se ferme");
      await dormir(100);
      const f = await actif(c);
      return { ok: dedans && f === "bouton-enregistrer", detail: `focus entré : ${dedans}, focus après Échap : « ${f} »` };
    });

    // (e) pendant une prise, ni Échap ni le fond ne ferment le panneau
    await preuve("(e) Enregistrer, prise en cours : ni Échap ni un clic sur le fond ne ferment le panneau", async () => {
      await analyse(c, serveur);
      await c.ev(`navigator.mediaDevices.getDisplayMedia = () => new Promise(() => {})`);   // le partage attend : la prise est « en cours », le panneau reste
      await c.cliquer("#bouton-enregistrer");
      await attendre(() => c.visible("#panneau-enregistrer"), 8000, "le panneau s'ouvre");
      await attendre(() => c.ev(`!document.querySelector("#enr-lancer").disabled`), 12_000, "le bouton Lancer est actif");
      await c.cliquer("#enr-lancer");
      await attendre(() => c.ev(`Enregistreur.enCours()`), 5000, "une prise est en cours");
      await c.echap();
      await dormir(250);
      const apresEchap = await c.visible("#panneau-enregistrer");
      await c.clicEn(8, 8);
      await dormir(250);
      const apresFond = await c.visible("#panneau-enregistrer");
      const enCours = await c.ev(`Enregistreur.enCours()`);
      return { ok: apresEchap && apresFond && enCours, detail: `panneau ouvert après Échap : ${apresEchap}, après un clic sur le fond : ${apresFond}, prise toujours en cours : ${enCours}` };
    });

    // (f) vitesse puis Espace : le sélecteur rend le focus, Espace joue la vidéo
    await preuve("(f) vitesse choisie puis Espace : le sélecteur rend le focus et la vidéo joue", async () => {
      await analyse(c, serveur);
      await c.ev(`(() => { const s = document.querySelector("#vitesse"); s.focus(); s.value = "1.5"; s.dispatchEvent(new Event("change", { bubbles: true })); })()`);
      const focus = await actif(c);
      await c.espace();
      await dormir(400);
      const v = await etatVideo(c);
      return { ok: focus !== "vitesse" && !v.pause && v.vitesse === 1.5, detail: `focus après le choix : « ${focus} », vidéo ${v.pause ? "en pause" : "qui joue"} à ${v.vitesse}×` };
    });

    // (g) Espace et flèches sur la vidéo focalisée : un seul effet, la page n'y touche pas
    await preuve("(g) vidéo focalisée : Espace a un seul effet, la page laisse la touche à la vidéo (aucun preventDefault, aucun saut de la page)", async () => {
      await analyse(c, serveur);
      // Un témoin posé APRÈS le gestionnaire de l'app : il voit si l'app a pris la touche (defaultPrevented).
      await c.ev(`(() => { window.__cles = []; document.addEventListener("keydown", (e) => window.__cles.push([e.key, e.target.tagName, e.defaultPrevented])); })()`);
      await c.ev(`document.querySelector("#video").focus()`);
      await c.espace();
      await dormir(400);
      const apresEspace = await etatVideo(c);
      await c.ev(`(() => { const v = document.querySelector("#video"); v.pause(); v.currentTime = 10; v.focus(); })()`);
      await dormir(300);
      const avant = await etatVideo(c);
      await c.touche("ArrowRight", "ArrowRight", 39);
      await dormir(400);
      const apresFleche = await etatVideo(c);
      const cles = await c.ev(`window.__cles`);
      const prises = cles.filter(([, , pris]) => pris).length;
      const saut = apresFleche.t - avant.t;
      // Un seul effet : la vidéo joue après UN Espace (le double effet la remettrait en pause), et la page n'a rien pris.
      // Une flèche ne fait jamais deux sauts (+10 s) : au plus l'effet natif de la vidéo (+5 s).
      return { ok: !apresEspace.pause && prises === 0 && saut < 7 && cles.every(([, cible]) => cible === "VIDEO"),
        detail: `Espace : vidéo ${apresEspace.pause ? "en pause (double effet)" : "qui joue (un seul effet)"} ; flèche droite : ${saut >= 0 ? "+" : ""}${saut.toFixed(2)} s (la vidéo ${apresFleche.pause ? "en pause" : "joue"}) ; touches vues ${JSON.stringify(cles)}, dont ${prises} prise(s) par la page` };
    });

    // (h) le transcript suit un saut, en pause
    await preuve("(h) frise : un saut en pause fait suivre le transcript ; « Suivre » décoché, il reste", async () => {
      await analyse(c, serveur);
      const haut0 = await c.ev(`document.querySelector("#visionneuse").scrollTop`);
      const frise = await c.centre("#frise");
      await c.clicEn(frise.x - frise.w / 2 + frise.w * 0.8, frise.y);   // 80 % de la vidéo, la vidéo reste en pause
      await attendre(() => dansLeCadre(c, "#pages-transcript .ligne.en-cours", "#visionneuse"), 5000, "la ligne en cours se voit");
      const v = await etatVideo(c);
      await dormir(1500);   // le défilement doux se termine
      const haut1 = await c.ev(`document.querySelector("#visionneuse").scrollTop`);
      // « Suivre » décoché : un second saut ne fait plus défiler
      await c.ev(`document.querySelector("#suivre").click()`);
      const decoche = await c.ev(`!document.querySelector("#suivre").checked`);
      await c.ev(`document.querySelector("#visionneuse").scrollTop = 0`);
      await dormir(200);
      await c.clicEn(frise.x - frise.w / 2 + frise.w * 0.5, frise.y);
      await dormir(900);
      const haut2 = await c.ev(`document.querySelector("#visionneuse").scrollTop`);
      return { ok: v.pause && haut1 > haut0 + 300 && decoche && haut2 < 5, detail: `vidéo ${v.pause ? "restée en pause" : "relancée"} ; défilement ${haut0} → ${haut1} px après le saut à 80 % ; « Suivre » décoché, défilement ${haut2} px après un autre saut` };
    });

    // (i) un saut défile même juste après un coup de molette ; les flèches aussi
    await preuve("(i) un coup de molette ne bloque pas un saut : la flèche droite fait défiler quand même", async () => {
      await analyse(c, serveur);
      const zone = await c.centre("#visionneuse");
      await c.envoyer("Input.dispatchMouseEvent", { type: "mouseWheel", x: zone.x, y: zone.y, deltaX: 0, deltaY: 40 });
      await dormir(150);
      await c.ev(`(() => { const v = document.querySelector("#video"); v.currentTime = 30; })()`);   // hors saut de l'utilisateur : pas de défilement attendu (la molette a 4 s)
      await dormir(700);
      const apresMolette = await c.ev(`document.querySelector("#visionneuse").scrollTop`);
      await c.touche("ArrowRight", "ArrowRight", 39);
      await attendre(() => dansLeCadre(c, "#pages-transcript .ligne.en-cours", "#visionneuse"), 5000, "la ligne en cours se voit après la flèche");
      const apresFleche = await c.ev(`document.querySelector("#visionneuse").scrollTop`);
      return { ok: apresFleche > apresMolette + 300, detail: `défilement ${apresMolette} px après la molette puis un saut hors geste, ${apresFleche} px après la flèche droite` };
    });

    // (j) Entrée sur un commentaire : la lecture reprend si elle jouait ; sinon elle reste en pause ; Échap ne reprend pas
    await preuve("(j) commentaire : Entrée reprend la lecture si elle jouait, la laisse en pause sinon, Échap ne la reprend pas", async () => {
      await analyse(c, serveur);
      await c.ev(`document.querySelector("#video").play()`);
      await attendre(async () => !(await etatVideo(c)).pause, 4000, "la vidéo joue");
      await c.lettre("c");
      await attendre(() => c.visible("#composeur"), 3000, "le composeur s'ouvre");
      const pauseALOuverture = (await etatVideo(c)).pause;
      await c.envoyer("Input.insertText", { text: "un commentaire pris en jouant" });
      await c.entree();
      await attendre(async () => !(await etatVideo(c)).pause, 3000, "la lecture reprend");
      // vidéo en pause : elle le reste
      await c.ev(`document.querySelector("#video").pause()`);
      await dormir(200);
      await c.lettre("c");
      await attendre(() => c.visible("#composeur"), 3000, "le composeur se rouvre");
      await c.envoyer("Input.insertText", { text: "un commentaire pris en pause" });
      await c.entree();
      await dormir(500);
      const resteEnPause = (await etatVideo(c)).pause;
      // Échap : annule, ne reprend pas
      await c.ev(`document.querySelector("#video").play()`);
      await attendre(async () => !(await etatVideo(c)).pause, 3000, "la vidéo rejoue");
      await c.lettre("c");
      await attendre(() => c.visible("#composeur"), 3000, "le composeur s'ouvre une 3e fois");
      await c.echap();
      await dormir(500);
      const apresEchap = (await etatVideo(c)).pause;
      const textes = await c.ev(`[...document.querySelectorAll("#liste-commentaires .item-texte")].map((e) => e.textContent)`);
      return { ok: pauseALOuverture && resteEnPause && apresEchap && textes.includes("un commentaire pris en jouant") && textes.includes("un commentaire pris en pause"),
        detail: `pause à l'ouverture : ${pauseALOuverture} ; après Entrée vidéo jouante : reprise ; après Entrée en pause : ${resteEnPause ? "reste en pause" : "relancée (faux)"} ; après Échap : ${apresEchap ? "reste en pause" : "relancée (faux)"} ; ${textes.length} commentaires` };
    });

    // (k) la liste défile sur le commentaire ajouté
    await preuve("(k) commentaire ajouté en bas de liste : la liste défile et le montre", async () => {
      await analyse(c, serveur);
      await c.ev(`document.querySelector("#panneau-commentaires").scrollTop = 0`);
      await c.ev(`(() => { const v = document.querySelector("#video"); v.currentTime = 44.5; })()`);
      await dormir(300);
      await c.lettre("c");
      await attendre(() => c.visible("#composeur"), 3000, "le composeur s'ouvre");
      await c.envoyer("Input.insertText", { text: "le tout dernier commentaire" });
      await c.entree();
      await attendre(() => c.ev(`[...document.querySelectorAll("#liste-commentaires .item-texte")].some((e) => e.textContent === "le tout dernier commentaire")`), 4000, "le commentaire est dans la liste");
      const sel = `#liste-commentaires .item:last-child`;
      await attendre(() => dansLeCadre(c, sel, "#panneau-commentaires"), 4000, "le dernier commentaire se voit");
      const haut = await c.ev(`document.querySelector("#panneau-commentaires").scrollTop`);
      return { ok: haut > 100, detail: `liste défilée de ${haut} px, dernier commentaire visible` };
    });

    // (l) la liste suit le commentaire en cours pendant la lecture
    await preuve("(l) lecture : le commentaire en cours est surligné et la liste le suit", async () => {
      await analyse(c, serveur);
      await c.ev(`(() => { document.querySelector("#panneau-commentaires").scrollTop = 0; const v = document.querySelector("#video"); v.currentTime = 28.3; v.play(); })()`);
      const courant = () => c.ev(`(() => { const e = document.querySelector("#liste-commentaires .item.en-cours"); return e ? e.dataset.id : null; })()`);
      await attendre(async () => (await courant()) === "c7", 4000, "le commentaire de 28 s est en cours");
      const vu1 = await attendre(() => dansLeCadre(c, "#liste-commentaires .item.en-cours", "#panneau-commentaires"), 3000, "c7 se voit").catch(() => false);
      await attendre(async () => (await courant()) === "c8", 6000, "le commentaire de 32 s prend le relais");
      const vu2 = await attendre(() => dansLeCadre(c, "#liste-commentaires .item.en-cours", "#panneau-commentaires"), 3000, "c8 se voit").catch(() => false);
      const unSeul = await c.ev(`document.querySelectorAll("#liste-commentaires .item.en-cours").length`);
      return { ok: vu1 && vu2 && unSeul === 1, detail: `c7 en cours puis c8, visibles dans la liste : ${vu1} / ${vu2}, ${unSeul} commentaire(s) surligné(s)` };
    });

    // (m) commentaire long : 8 lignes puis « Voir tout »
    await preuve("(m) commentaire long : 8 lignes puis « Voir tout », « Réduire » le replie, un commentaire court n'a pas de bouton", async () => {
      await analyse(c, serveur);
      const mesure = () => c.ev(`(() => { const t = document.querySelector('#liste-commentaires .item[data-id="long"] .item-texte');
        const b = document.querySelector('#liste-commentaires .item[data-id="long"] .voir-tout');
        const court = document.querySelector('#liste-commentaires .item[data-id="c1"] .voir-tout');
        const ligne = parseFloat(getComputedStyle(t).lineHeight) || 21;
        return { h: t.clientHeight, lignes: t.clientHeight / ligne, plein: t.scrollHeight / ligne, bouton: !b.hidden, label: b.textContent, aria: b.getAttribute("aria-expanded"), courtCache: court.hidden }; })()`);
      const ferme = await mesure();
      await capturer(c, "voir-tout-replie");
      await c.cliquer('#liste-commentaires .item[data-id="long"] .voir-tout');
      await dormir(150);
      const ouvert = await mesure();
      await c.cliquer('#liste-commentaires .item[data-id="long"] .voir-tout');
      await dormir(150);
      const referme = await mesure();
      return { ok: ferme.bouton && Math.abs(ferme.lignes - 8) < 0.6 && ferme.label === "Voir tout" && ferme.aria === "false" && ferme.courtCache
        && ouvert.lignes > 13 && ouvert.label === "Réduire" && ouvert.aria === "true" && Math.abs(referme.lignes - 8) < 0.6,
        detail: `replié : ${ferme.lignes.toFixed(1)} lignes sur ${ferme.plein.toFixed(1)} (« ${ferme.label} ») ; déplié : ${ouvert.lignes.toFixed(1)} lignes (« ${ouvert.label} ») ; replié de nouveau : ${referme.lignes.toFixed(1)} ; bouton absent d'un commentaire court : ${ferme.courtCache}` };
    });

    // (n) la bibliothèque : recherche (titre, remarques, accents), tri, compteur, mémoire
    await preuve("(n) bibliothèque : recherche sur le titre et sur les remarques, sans accent, tri, compteur, mémorisée après rechargement", async () => {
      await bibliotheque(c, serveur);
      const titres = () => c.ev(`[...document.querySelectorAll("#liste .carte-titre")].map((e) => e.textContent)`);
      const compteur = () => c.ev(`document.querySelector("#compteur-liste").textContent`);
      const chercher = async (q) => { await c.ev(`(() => { const r = document.querySelector("#recherche"); r.value = ${JSON.stringify(q)}; r.dispatchEvent(new Event("input", { bubbles: true })); })()`); await dormir(120); };
      const depart = [await compteur(), (await titres()).length];
      await chercher("parapluie");                 // un mot qui n'est que dans une remarque
      const remarque = [await compteur(), await titres()];
      await chercher("ÉCLAIR");                    // titre, sans accent ni casse
      const accent = [await compteur(), await titres()];
      await chercher("marie dupont");              // l'auteur, deux mots
      const auteur = await titres();
      await chercher("zzz");
      const vide = [await compteur(), await c.ev(`document.querySelector("#liste").textContent.trim()`)];
      await chercher("");
      await c.ev(`(() => { const t = document.querySelector("#tri"); t.value = "titre"; t.dispatchEvent(new Event("change", { bubbles: true })); })()`);
      await dormir(120);
      const parTitre = await titres();
      await c.ev(`(() => { const t = document.querySelector("#tri"); t.value = "duree"; t.dispatchEvent(new Event("change", { bubbles: true })); })()`);
      await dormir(120);
      const parDuree = await titres();
      await chercher("parapluie");
      await capturer(c, "bibliotheque-filtree");
      await c.aller(`${serveur.url}/`, "#biblio-outils");     // rechargement : la recherche et le tri reviennent
      const memo = await c.ev(`({ q: document.querySelector("#recherche").value, tri: document.querySelector("#tri").value })`);
      const apresMemo = [await compteur(), await titres()];
      const ok = depart[0] === "3 analyses" && depart[1] === 3
        && remarque[0] === "1 analyse sur 3" && remarque[1].join() === "Éclair magique"
        && accent[0] === "1 analyse sur 3" && accent[1].join() === "Éclair magique"
        && auteur.join() === "Zèbre en vitesse"
        && vide[0] === "0 analyse sur 3" && /Aucune analyse/.test(vide[1])
        && parTitre.join() === "Analyse d'essai,Éclair magique,Zèbre en vitesse"
        && parDuree.join() === "Éclair magique,Analyse d'essai,Zèbre en vitesse"
        && memo.q === "parapluie" && memo.tri === "duree" && apresMemo[0] === "1 analyse sur 3";
      return { ok, detail: `départ « ${depart[0]} » ; « parapluie » (remarque) → ${remarque[0]} ${remarque[1]} ; « ÉCLAIR » → ${accent[1]} ; auteur → ${auteur} ; « zzz » → « ${vide[0]} » ; titre → ${parTitre} ; durée → ${parDuree} ; après rechargement : ${JSON.stringify(memo)}, « ${apresMemo[0]} »` };
    });

    // (o) l'aide : « ? » l'ouvre, Échap la ferme, la liste est celle des touches gérées
    await preuve("(o) aide des raccourcis : « ? » ouvre la bulle, Échap la ferme, le bouton la rouvre", async () => {
      await analyse(c, serveur);
      await c.touche("?", "Slash", 191, { modifiers: 8, text: "?" });
      await dormir(150);
      const ouverte = await c.visible("#aide-raccourcis");
      await capturer(c, "aide-ouverte");
      const touches = await c.ev(`[...document.querySelectorAll("#aide-raccourcis kbd")].map((k) => k.textContent)`);
      const outil = await c.ev(`document.querySelector("#outils .outil.actif").dataset.outil`);
      await c.echap();
      await dormir(150);
      const fermee = !(await c.visible("#aide-raccourcis"));
      await c.cliquer("#bouton-aide");
      await dormir(150);
      const rouverte = await c.visible("#aide-raccourcis");
      const aria = await c.ev(`document.querySelector("#bouton-aide").getAttribute("aria-expanded")`);
      await c.clicEn(5, 450);                       // un clic ailleurs la ferme
      await dormir(150);
      const fermeeAuClic = !(await c.visible("#aide-raccourcis"));
      return { ok: ouverte && touches.length >= 15 && fermee && rouverte && aria === "true" && fermeeAuClic && outil === "selection",
        detail: `ouverte par « ? » : ${ouverte} (${touches.length} touches) ; Échap : ${fermee ? "fermée" : "restée ouverte"} ; bouton : ${rouverte ? "rouverte" : "sans effet"} ; clic ailleurs : ${fermeeAuClic ? "fermée" : "ouverte"}` };
    });

    // (p) le focus au clavier se voit : timecode, bouton, bascule « Suivre »
    await preuve("(p) focus au clavier visible : timecode du transcript, bouton, bascule « Suivre »", async () => {
      await analyse(c, serveur);
      await c.tab();   // on est « au clavier » : le focus donné ensuite compte comme un focus clavier
      const style = (sel, cible = sel) => c.ev(`(() => { document.querySelector(${JSON.stringify(sel)}).focus(); const e = document.querySelector(${JSON.stringify(cible)}); const s = getComputedStyle(e);
        return { focusVisible: document.querySelector(${JSON.stringify(sel)}).matches(":focus-visible"), contour: s.outlineStyle, largeur: parseFloat(s.outlineWidth) }; })()`);
      const tc = await style("#pages-transcript .tc");
      const bouton = await style("#bouton-commenter");
      const bascule = await style("#suivre", "#suivre + span");
      const visible = (x) => x.focusVisible && x.contour === "solid" && x.largeur >= 2;
      return { ok: visible(tc) && visible(bouton) && visible(bascule), detail: `timecode : ${tc.contour} ${tc.largeur}px ; bouton : ${bouton.contour} ${bouton.largeur}px ; bascule : ${bascule.contour} ${bascule.largeur}px` };
    });

    if (chrome.erreursJs.length) console.log(`Erreurs JS vues dans la page (${chrome.erreursJs.length}) :\n  - ${[...new Set(chrome.erreursJs)].slice(0, 8).join("\n  - ")}`);
  } finally {
    if (chrome) await chrome.fermer();
    if (serveur) await serveur.tuer();
    await toutTuer();
    if (!process.env.ESSAI_GARDER) fs.rmSync(tmp, { recursive: true, force: true });
  }
  return bilan();
}

// Limite de temps totale, et arrêt propre si `timeout` nous envoie SIGTERM : aucun Chrome ni serveur ne doit rester.
const garde = setTimeout(async () => { console.log("ÉCHEC : limite de temps de 380 s atteinte"); bilan(); await toutTuer(); process.exit(1); }, LIMITE_TOTALE);
for (const signal of ["SIGTERM", "SIGINT"]) process.on(signal, async () => { console.log(`ÉCHEC : ${signal} reçu`); bilan(); await toutTuer(); process.exit(1); });
main().then(async (code) => { clearTimeout(garde); await toutTuer(); process.exit(code); },
  async (e) => { console.log(`ÉCHEC : ${e.stack || e}`); bilan(); clearTimeout(garde); await toutTuer(); process.exit(1); });
