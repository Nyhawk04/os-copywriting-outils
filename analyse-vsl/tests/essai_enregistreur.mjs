// Essai navigateur de l'enregistreur vidéo (static/enregistreur.js), dans un vrai Chrome sans fenêtre.
//
//     timeout 400 node tests/essai_enregistreur.mjs
//
// Il monte tout seul son décor : un dossier de données temporaire avec une analyse d'essai (une vidéo de 20 s faite
// par ffmpeg), le serveur d'essai (tests/serveur_essai.py, sur un port libre : jamais 8777, jamais le vrai data/) et un
// Chrome lancé avec un profil temporaire (jamais celui de Marie) et des appareils factices (caméra et micro
// simulés). Il parle à Chrome par le protocole CDP (WebSocket intégré à Node, rien à installer) et clique avec de
// vraies souris CDP, pour que Chrome compte un geste de l'utilisateur. Une ligne OK ou ÉCHEC par preuve, puis toujours
// une ligne de bilan ; Chrome et les serveurs sont tués dans un `finally`, et au bout de 380 s l'essai s'arrête de
// lui-même. Rien ne le fige : chaque commande CDP a un délai, chaque preuve a le sien, et une preuve en échec est suivie
// d'un nettoyage (la prise qu'elle laisse est arrêtée, la page est remise à zéro) avant la suivante.
//
// `ESSAI_TMP=<dossier>` choisit où poser le décor (défaut : le dossier temporaire du système) ; `ESSAI_GARDER=1` le
// garde après l'essai, pour regarder ce que les prises ont donné.
import { spawn, spawnSync, execFileSync } from "node:child_process";
import fs from "node:fs";
import net from "node:net";
import os from "node:os";
import path from "node:path";
import { AsyncLocalStorage } from "node:async_hooks";
import { fileURLToPath } from "node:url";

const AV = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const LIMITE_TOTALE = 380_000;
const LIMITE_PREUVE = 90_000;      // une preuve qui dépasse est abandonnée (ECHEC), puis la page est nettoyée
const DELAI_CDP = 30_000;          // une commande à Chrome sans réponse en 30 s échoue
const ANALYSE = "essai";
const CLE_CHOIX = "analyse-vsl-enregistreur";

const MSG = {
  droit: "Chrome n'a pas le droit d'utiliser la caméra ou le micro : clique sur le cadenas à gauche de l'adresse et autorise-les.",
  pris: "La caméra ou le micro est déjà pris par une autre app (OBS ?) : ferme-la ou choisis-en un autre.",
  absent: "Aucune caméra ou aucun micro trouvé : branche-le, ou choisis « Aucune caméra ».",
  sonOnglet: "Le son de l'onglet n'est pas capté : relance et coche « Partager aussi l'audio de l'onglet » dans la fenêtre de Chrome.",
  sonEcran: "Le son du Mac n'est pas capté : seule ta voix sera enregistrée. Si Chrome te propose « Partager l'audio du système », coche-le au prochain essai.",
  occupe: "Un enregistrement tourne déjà sur cette analyse. Si tu viens de recharger la page, attends une minute.",
};

const dormir = (ms) => new Promise((r) => setTimeout(r, ms));
// La preuve en cours (par chaîne d'appels) : une fois abandonnée, ses commandes et ses attentes échouent aussitôt, pour
// qu'elle ne continue pas à piloter la page pendant la preuve suivante.
const contexte = new AsyncLocalStorage();
const abandonnee = () => !!contexte.getStore()?.abandonnee;
async function attendre(fn, delai = 10_000, quoi = "une condition", pas = 120) {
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
function monterDonnees(dossier) {
  const d = path.join(dossier, "data", ANALYSE);
  fs.mkdirSync(d, { recursive: true });
  execFileSync("ffmpeg", ["-nostdin", "-loglevel", "error", "-y",
    "-f", "lavfi", "-i", "testsrc=size=640x360:rate=30:duration=20", "-f", "lavfi", "-i", "sine=frequency=440:duration=20",
    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", path.join(d, "video.mp4")], { timeout: 60_000 });
  fs.writeFileSync(path.join(d, "meta.json"), JSON.stringify({
    id: ANALYSE, url: "https://example.org/essai", titre: "Analyse d'essai", etape: "pret", detail: "",
    cree: "2026-11-21T10:00:00", duree: 20, auteur: "Essai",
  }));
  fs.writeFileSync(path.join(d, "transcript.json"), JSON.stringify({
    langue: "en", langue_traduction: "fr",
    paragraphes: [{ id: "p1", debut: 0, fin: 5, texte: "Hello there.", traduction: "Salut.", segments: [{ debut: 0, fin: 5, texte: "Hello there." }] }],
  }));
  return path.join(dossier, "data");
}

class Serveur {
  constructor(port, data) { this.port = port; this.data = data; this.proc = null; }
  get url() { return `http://127.0.0.1:${this.port}`; }
  async demarrer() {
    this.proc = lancer("python3", [path.join(AV, "tests", "serveur_essai.py"), String(this.port), this.data]);
    await attendre(async () => (await fetch(`${this.url}/api/disque`).catch(() => null))?.ok, 20_000, "le serveur d'essai répond");
  }
  async tuer() { await tuer(this.proc); }
  async json(chemin, options) { return (await fetch(this.url + chemin, options)).json(); }
  async prises() { return (await this.json(`/api/analyses/${ANALYSE}/videos`)).videos; }
  dossierPrise(n) { return path.join(this.data, ANALYSE, "videos", String(n)); }
}

// ------------------------------------------------------------------ Chrome, par le protocole CDP
class Chrome {
  static async lancer(tmp, { factices = true } = {}) {
    const profil = fs.mkdtempSync(path.join(tmp, "profil-"));
    const args = ["--headless=new", "--mute-audio", "--remote-debugging-port=0", `--user-data-dir=${profil}`, "--window-size=1400,900",
      "--no-first-run", "--no-default-browser-check", "--autoplay-policy=no-user-gesture-required"];
    // Sans appareils factices : on refuse toute demande de permission, pour ne jamais ouvrir la vraie caméra du Mac.
    if (factices) args.push("--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream", "--auto-accept-this-tab-capture");
    else args.push("--deny-permission-prompts");
    args.push("about:blank");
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
      // La confirmation de `beforeunload` (une prise tourne encore) bloquerait la navigation suivante : on l'accepte.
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
      const minuteur = setTimeout(() => {
        this.attentes.delete(i);
        rej(new Error(`${methode} : pas de réponse de Chrome en ${delai / 1000} s`));
      }, delai);
      this.attentes.set(i, (d) => { clearTimeout(minuteur); if (d.error) rej(new Error(`${methode} : ${d.error.message}`)); else res(d.result); });
      this.ws.send(JSON.stringify({ id: i, method: methode, params }));
    });
  }
  // Évalue du JS dans la page (une promesse est attendue) et rend la valeur.
  async ev(expression, delai = DELAI_CDP) {
    const r = await this.envoyer("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true }, delai);
    if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description || r.exceptionDetails.text);
    return r.result.value;
  }
  // Un vrai clic de souris au centre de l'élément : Chrome le compte comme un geste de l'utilisateur.
  async cliquer(selecteur) {
    const r = await this.ev(`(() => { const e = document.querySelector(${JSON.stringify(selecteur)});
      if (!e) return null; e.scrollIntoView({ block: "center" }); const b = e.getBoundingClientRect();
      return { x: b.x + b.width / 2, y: b.y + b.height / 2, w: b.width, h: b.height, desactive: !!e.disabled }; })()`);
    if (!r || !r.w || !r.h) throw new Error(`élément introuvable ou caché : ${selecteur}`);
    if (r.desactive) throw new Error(`élément grisé : ${selecteur}`);
    for (const type of ["mouseMoved", "mousePressed", "mouseReleased"]) {
      await this.envoyer("Input.dispatchMouseEvent", { type, x: r.x, y: r.y, button: "left", buttons: type === "mousePressed" ? 1 : 0, clickCount: 1 });
    }
  }
  // Un glisser-déposer au centre de l'élément (la bulle caméra se déplace à la souris).
  async glisser(selecteur, dx, dy) {
    const r = await this.ev(`(() => { const e = document.querySelector(${JSON.stringify(selecteur)}); if (!e) return null;
      const b = e.getBoundingClientRect(); return { x: b.x + b.width / 2, y: b.y + b.height / 2 }; })()`);
    if (!r) throw new Error(`élément introuvable : ${selecteur}`);
    const souris = (type, x, y, buttons) => this.envoyer("Input.dispatchMouseEvent", { type, x, y, button: "left", buttons, clickCount: 1 });
    await souris("mouseMoved", r.x, r.y, 0);
    await souris("mousePressed", r.x, r.y, 1);
    for (let i = 1; i <= 5; i++) await souris("mouseMoved", r.x + (dx * i) / 5, r.y + (dy * i) / 5, 1);
    await souris("mouseReleased", r.x + dx, r.y + dy, 0);
  }
  async aller(url, attenteSel) {
    await this.envoyer("Page.navigate", { url });
    await attendre(() => this.ev(`document.readyState === "complete"`), 15_000, "la page se charge");
    if (attenteSel) await attendre(() => this.ev(`!!document.querySelector(${JSON.stringify(attenteSel)}) && !document.querySelector(${JSON.stringify(attenteSel)}).hidden`), 15_000, `${attenteSel} visible`);
  }
  visible(sel) { return this.ev(`(() => { const e = document.querySelector(${JSON.stringify(sel)}); return !!e && !e.hidden && e.getBoundingClientRect().width > 0; })()`); }
  texte(sel) { return this.ev(`(document.querySelector(${JSON.stringify(sel)}) || {}).textContent || ""`); }
  async fermer() { try { this.ws.close(); } catch { /* déjà fermé */ } await tuer(this.proc); }
}

// ------------------------------------------------------------------ ffprobe et ffmpeg
function sonder(fichier) {
  if (!fs.existsSync(fichier)) return { existe: false };
  const r = spawnSync("ffprobe", ["-v", "error", "-show_entries", "stream=codec_name,codec_type", "-show_entries", "format=duration",
    "-of", "json", fichier], { encoding: "utf8", timeout: 30_000 });
  let j = {};
  try { j = JSON.parse(r.stdout || "{}"); } catch { /* sortie vide */ }
  const codecs = (j.streams || []).map((s) => `${s.codec_type}:${s.codec_name}`);
  return { existe: true, code: r.status, erreurs: (r.stderr || "").trim(), codecs, duree: Number(j.format?.duration) };
}
// Décode toute la vidéo : un morceau en double ou manquant se voit ici (ffprobe seul ne lit que les en-têtes).
function decoder(fichier) {
  const r = spawnSync("ffmpeg", ["-nostdin", "-v", "error", "-i", fichier, "-f", "null", "-"], { encoding: "utf8", timeout: 60_000 });
  return { code: r.status, erreurs: (r.stderr || "").trim() };
}
const h264aac = (s) => s.existe && s.codecs.includes("video:h264") && s.codecs.includes("audio:aac");

// Une touche du clavier (appui puis relâchement), comme si Marie la tapait : elle va à l'élément qui a le focus.
async function taper(c, key, code, vk) {
  await c.envoyer("Input.dispatchKeyEvent", { type: "keyDown", key, code, windowsVirtualKeyCode: vk, text: key });
  await c.envoyer("Input.dispatchKeyEvent", { type: "keyUp", key, code, windowsVirtualKeyCode: vk });
}

// ------------------------------------------------------------------ les gestes de l'essai
const RACINE = `(window.documentPictureInPicture && documentPictureInPicture.window ? documentPictureInPicture.window.document.body : document.querySelector("#barre-enregistrement"))`;
const FENETRE = `!!(window.documentPictureInPicture && documentPictureInPicture.window)`;

async function accueil(c, serveur) {
  await c.aller(`${serveur.url}/vsl/${ANALYSE}`, "#a-espace");
  await c.ev(`(() => { const v = document.querySelector("#video"); v.loop = true; v.muted = false; return v.play().then(() => true, () => false); })()`);
}
async function ouvrirPanneau(c) {
  await c.cliquer("#bouton-enregistrer");
  await attendre(() => c.visible("#panneau-enregistrer"), 8000, "le panneau de départ s'ouvre");
}
// Le mode choisi se mémorise d'une prise à l'autre : chaque preuve dit le sien.
async function panneauPret(c, mode = "onglet") {
  await ouvrirPanneau(c);
  await c.cliquer(`#enr-mode [data-mode="${mode}"]`);
  await attendre(() => c.ev(`!document.querySelector("#enr-lancer").disabled`), 10_000, "le bouton Lancer est actif");
}
const temps = (c) => c.ev(`(() => { const r = ${RACINE}; const t = r && r.querySelector(".cmd-temps"); return t ? t.textContent : null; })()`);
const commande = (c, act) => c.ev(`(() => { const r = ${RACINE}; const b = r && r.querySelector('[data-act="${act}"]'); if (!b) return false; b.click(); return true; })()`);

// « Lancer », puis ce que Chrome ou le panneau demandent (son manquant, « Démarrer »), jusqu'à `● 00:00`.
async function lancerPrise(c, { accepterSon = true } = {}) {
  await c.cliquer("#enr-lancer");
  await attendre(async () => {
    if (/^●/.test((await temps(c)) || "")) return true;
    if (await c.visible("#enr-son")) { if (accepterSon) await c.cliquer("#enr-son-oui"); else return true; }
    else if (await c.visible("#enr-demarrer")) await c.cliquer("#enr-demarrer-bouton");
    return false;
  }, 30_000, "la prise démarre (● mm:ss)", 250);
}
async function arreterEtRevoir(c, serveur, n) {
  if (!(await commande(c, "arret"))) throw new Error("pas de bouton Arrêter dans les commandes");
  await attendre(() => c.visible("#revue-video"), 60_000, "la revue s'ouvre");
  const prise = (await serveur.prises()).find((p) => p.n === n);
  return prise;
}
async function dernierePrise(serveur) {
  const l = await serveur.prises();
  return l.sort((a, b) => a.n - b.n).at(-1);
}
async function fermerRevue(c) {
  if (await c.visible("#revue-video")) await c.cliquer("#rev-fermer");
}

// ------------------------------------------------------------------ des prises toutes faites, pour la liste « Mes vidéos »
// Une vraie prise coûte une dizaine de secondes de Chrome ; la liste, elle, n'a besoin que de prises qui existent côté
// serveur. Ici, le serveur les reçoit comme celles de Chrome (création, un morceau de MP4 fragmenté, `finir`), sans Chrome.
const JSON_ENTETES = { "Content-Type": "application/json" };
const URL_VIDEOS = `/api/analyses/${ANALYSE}/videos`;

function fabriquerMorceau(dossier) {
  const f = path.join(dossier, "morceau.mp4");
  execFileSync("ffmpeg", ["-nostdin", "-loglevel", "error", "-y",
    "-f", "lavfi", "-i", "testsrc=size=320x180:rate=30:duration=3", "-f", "lavfi", "-i", "sine=frequency=330:duration=3",
    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", "-movflags", "frag_keyframe+empty_moov", f], { timeout: 60_000 });
  return fs.readFileSync(f);
}
// Une prise « en cours » : créée, avec son premier morceau (sans lui, elle finirait « Interrompue » avec une erreur).
async function ouvrirPrise(serveur, morceau, { avecMorceau = true } = {}) {
  const { video, erreur } = await serveur.json(URL_VIDEOS, { method: "POST", headers: JSON_ENTETES, body: JSON.stringify({ mode: "onglet", pistes: ["ecran"] }) });
  if (!video) throw new Error(`création refusée : ${erreur}`);
  if (avecMorceau) {
    const r = await fetch(`${serveur.url}${URL_VIDEOS}/${video.n}/ecran?i=0`, { method: "PUT", body: morceau });
    if (!r.ok) throw new Error(`morceau refusé : ${r.status}`);
  }
  return video.n;
}
async function fabriquerPrise(serveur, morceau, { garder = false, titre = null } = {}) {
  const n = await ouvrirPrise(serveur, morceau);
  const fin = await serveur.json(`${URL_VIDEOS}/${n}/finir`, { method: "POST" });
  if (!fin.video || fin.video.etat !== "a_decider") throw new Error(`la prise ${n} ne finit pas : ${JSON.stringify(fin)}`);
  if (garder || titre) await serveur.json(`${URL_VIDEOS}/${n}`, { method: "PUT", headers: JSON_ENTETES, body: JSON.stringify({ garder, titre }) });
  return n;
}
async function viderPrises(serveur) {
  for (const v of await serveur.prises()) {
    if (v.etat === "enregistrement") await serveur.json(`${URL_VIDEOS}/${v.n}/finir`, { method: "POST" });
    await serveur.json(`${URL_VIDEOS}/${v.n}`, { method: "DELETE" });
  }
}
// Le dernier signe de vie reculé de `secondes` dans videos.json : c'est ce qu'une app arrêtée en pleine prise laisse derrière.
function reculerVu(serveur, n, secondes) {
  const f = path.join(serveur.data, ANALYSE, "videos.json");
  const j = JSON.parse(fs.readFileSync(f, "utf8"));
  j.videos.find((v) => v.n === n).vu = Date.now() / 1000 - secondes;
  fs.writeFileSync(f, JSON.stringify(j));
}

// L'onglet « Mes vidéos » : ouvert, avec le nombre de cartes attendu.
async function ouvrirMesVideos(c, cartesAttendues) {
  await c.cliquer('.onglet[data-onglet="videos"]');
  await attendre(() => c.ev(`!document.querySelector("#panneau-videos").hidden`), 5000, "le panneau « Mes vidéos » s'ouvre");
  if (cartesAttendues != null) await attendre(() => c.ev(`document.querySelectorAll("#liste-videos .mv-carte").length === ${cartesAttendues}`), 10_000, `${cartesAttendues} carte(s) dans la liste`);
}
// Ce que la liste montre, carte par carte.
const cartes = (c) => c.ev(`[...document.querySelectorAll("#liste-videos .mv-carte")].map((e) => ({
  n: Number(e.dataset.n), titre: (e.querySelector(".mv-titre") || {}).textContent || "", badge: (e.querySelector(".mv-badge") || {}).textContent || "",
  actes: [...e.querySelectorAll("[data-act]")].map((b) => b.dataset.act), swipe: (e.querySelector('input[data-act="swipe"]') || {}).checked,
  meta: (e.querySelector(".mv-meta") || {}).textContent || "", erreur: (e.querySelector(".mv-erreur") || {}).textContent || "",
  image: (() => { const i = e.querySelector("img"); return !!i && !i.hidden && i.naturalWidth > 0; })() }))`);
const bouton = (n, act) => `#liste-videos .mv-carte[data-n="${n}"] [data-act="${act}"]`;

// ------------------------------------------------------------------ les preuves
const resultats = [];
const decor = { chrome: null, serveur: null, tmp: null };    // ce que le nettoyage remet d'aplomb
// `ESSAI_SEULEMENT=f,g` ne rejoue que ces preuves (pour mettre au point) ; sans lui, toutes.
const SEULEMENT = (process.env.ESSAI_SEULEMENT || "").split(",").map((x) => x.trim()).filter(Boolean);

// Après une preuve en échec : le serveur répond de nouveau, aucune prise ne reste « en cours » (côté page et côté
// serveur), la revue et le panneau sont fermés. Le tout sous des délais : un nettoyage raté se dit, il ne fige rien.
async function nettoyer() {
  const { chrome, serveur, tmp } = decor;
  if (!chrome || !serveur) return;
  fs.rmSync(path.join(tmp, "finir-lent"), { force: true });
  if (!(await fetch(`${serveur.url}/api/disque`, { signal: AbortSignal.timeout(3000) }).catch(() => null))?.ok) {
    await serveur.tuer();
    await serveur.demarrer();
  }
  if (await chrome.ev(`window.Enregistreur ? Enregistreur.enCours() : false`, 8000).catch(() => false)) {
    await commande(chrome, "arret").catch(() => false);                 // « Arrêter » ou « Annuler », selon la phase
    await attendre(() => chrome.ev(`!Enregistreur.enCours()`, 8000), 12_000, "la prise se ferme côté page").catch(() => {});
  }
  for (const v of await serveur.prises().catch(() => [])) {
    if (v.etat === "enregistrement") await serveur.json(`/api/analyses/${ANALYSE}/videos/${v.n}/finir`, { method: "POST" }).catch(() => {});
  }
  await attendre(() => chrome.ev(`!Enregistreur.enCours()`, 8000), 12_000, "la prise se ferme").catch(() => {});
  for (const [zone, fermeture] of [["#revue-video", "#rev-fermer"], ["#panneau-enregistrer", "#enr-fermer"]]) {
    if (await chrome.visible(zone).catch(() => false)) await chrome.cliquer(fermeture).catch(() => {});
  }
}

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
  if (!ok) {
    ctx.abandonnee = true;
    try { await nettoyer(); } catch (e) { console.log(`       (nettoyage après l'échec : ${e.message})`); }
  }
}
const arr = (x) => Math.round(x * 100) / 100;

// La ligne de bilan sort toujours : à la fin normale, sur une erreur, au bout des 380 s, sur SIGTERM.
let bilanFait = false;
function bilan() {
  const echecs = resultats.filter((r) => !r.ok).length;
  if (!bilanFait) console.log(`\n${resultats.length - echecs} OK, ${echecs} ÉCHEC sur ${resultats.length} preuves`);
  bilanFait = true;
  return echecs ? 1 : 0;
}

async function main() {
  const tmpRacine = process.env.ESSAI_TMP || os.tmpdir();
  fs.mkdirSync(tmpRacine, { recursive: true });
  const tmp = fs.mkdtempSync(path.join(tmpRacine, "essai-enregistreur-"));
  console.log(`Décor dans ${tmp}`);
  let chrome = null, chromeSansAppareils = null, serveur = null;
  try {
    const data = monterDonnees(tmp);
    const morceau = fabriquerMorceau(tmp);
    serveur = new Serveur(await portLibre(), data);
    decor.serveur = serveur; decor.tmp = tmp;
    await serveur.demarrer();
    console.log(`Serveur d'essai sur ${serveur.url} (jamais 8777)`);
    chrome = await Chrome.lancer(tmp);
    decor.chrome = chrome;
    // Un crochet posé sur chaque nouvelle page : garde le flux partagé (pour lui envoyer « ended ») et, sur demande,
    // lui retire sa piste audio (le cas du son manquant) ; garde aussi les flux de caméra et de micro (pour voir quand
    // leurs pistes se ferment) et le code de chaque réponse de `vivant` (pour voir le signe de vie partir).
    await chrome.envoyer("Page.addScriptToEvaluateOnNewDocument", { source: `(() => {
      const md = navigator.mediaDevices; const orig = md.getDisplayMedia.bind(md);
      md.getDisplayMedia = async (o) => { const s = await orig(o); window.__partage = s;
        if (window.__sansSon) s.getAudioTracks().forEach((t) => { s.removeTrack(t); t.stop(); }); return s; };
      const gum = md.getUserMedia.bind(md); window.__flux = [];
      md.getUserMedia = async (o) => { const s = await gum(o); window.__flux.push(s); return s; };
      const f0 = window.fetch.bind(window); window.__vivants = [];
      window.fetch = async (u, o) => { const r = await f0(u, o); if (String(u).includes("/vivant")) window.__vivants.push(r.status); return r; };
    })()` });
    await accueil(chrome, serveur);

    // (a) le panneau liste les appareils factices, et la caméra choisie n'est pas celle d'OBS
    await preuve("(a) appareils factices listés, caméra par défaut hors OBS/virtual", async () => {
      await panneauPret(chrome);
      const vue = await chrome.ev(`(() => { const c = document.querySelector("#enr-camera"), m = document.querySelector("#enr-micro");
        return { cams: [...c.options].map((o) => o.textContent), choisie: c.selectedOptions[0] && c.selectedOptions[0].textContent,
          micros: [...m.options].map((o) => o.textContent), micro: m.selectedOptions[0] && m.selectedOptions[0].textContent,
          apercu: !!document.querySelector("#enr-apercu").srcObject, jauge: !!document.querySelector("#enr-jauge-micro") }; })()`);
      // Le Chrome d'essai n'a qu'une caméra : pour voir la règle jouer, une « OBS Virtual Camera » passe en tête de liste.
      await chrome.cliquer("#enr-fermer");
      await chrome.ev(`(() => { localStorage.removeItem(${JSON.stringify(CLE_CHOIX)}); const md = navigator.mediaDevices; window.__enum = md.enumerateDevices.bind(md);
        md.enumerateDevices = async () => [{ kind: "videoinput", deviceId: "obs-virtuelle", label: "OBS Virtual Camera", groupId: "g" }, ...(await window.__enum())]; })()`);
      await panneauPret(chrome);
      const avecObs = await chrome.ev(`(() => { const c = document.querySelector("#enr-camera");
        return { cams: [...c.options].map((o) => o.textContent), choisie: c.selectedOptions[0] && c.selectedOptions[0].textContent }; })()`);
      await chrome.ev(`navigator.mediaDevices.enumerateDevices = window.__enum`);
      await chrome.cliquer("#enr-fermer");
      const ok = vue.cams.some((t) => /fake_device_0/.test(t)) && vue.cams.some((t) => /Aucune caméra/.test(t)) && vue.micros.length >= 1
        && /fake_device_0/.test(vue.choisie || "") && !/obs|virtual/i.test(vue.choisie || "") && vue.apercu && vue.jauge
        && avecObs.cams.some((t) => /OBS Virtual Camera/.test(t)) && /fake_device_0/.test(avecObs.choisie || "");
      return { ok, detail: `caméras ${JSON.stringify(vue.cams)}, choisie « ${vue.choisie} », micros ${vue.micros.length} (« ${vue.micro} »), aperçu ${vue.apercu}; avec une OBS en tête : choisie « ${avecObs.choisie} »` };
    });

    await preuve("(a2) disque sous 5 Go : la ligne d'avertissement dit le nombre de minutes", async () => {
      await accueil(chrome, serveur);
      await chrome.ev(`(() => { const f = window.fetch.bind(window); window.fetch = (u, o) => String(u).includes("/api/disque")
        ? Promise.resolve(new Response(JSON.stringify({ libre: 3e9 }), { status: 200, headers: { "Content-Type": "application/json" } })) : f(u, o); })()`);
      await panneauPret(chrome);
      const note = (await chrome.texte("#enr-disque")).trim();
      const visible = await chrome.visible("#enr-disque");
      await chrome.cliquer("#enr-fermer");
      return { ok: visible && note === "Il reste moins de 5 Go sur le disque (environ 25 minutes d'enregistrement).", detail: `« ${note} » (visible ${visible})` };
    });

    // (a3) la mémoire des choix : jamais un menu encore vide, « Aucune caméra » seulement quand Marie la choisit
    await preuve("(a3) mémoire des choix : un clic avant la liste des appareils ne garde ni caméra ni micro vides ; une vieille valeur vide rend la caméra par défaut ; « Aucune caméra » ne se garde que choisie", async () => {
      await accueil(chrome, serveur);
      const lire = () => chrome.ev(`JSON.parse(localStorage.getItem(${JSON.stringify(CLE_CHOIX)}) || "{}")`);
      const menu = (sel) => chrome.ev(`(() => { const m = document.querySelector(${JSON.stringify(sel)});
        return { options: m.options.length, choisi: m.selectedOptions[0] ? m.selectedOptions[0].textContent : "" }; })()`);
      await chrome.ev(`localStorage.removeItem(${JSON.stringify(CLE_CHOIX)})`);
      // 1. Chrome met 2 s à rendre les appareils : le panneau est ouvert, les menus sont vides, et Marie clique.
      await chrome.ev(`(() => { const md = navigator.mediaDevices; const vrai = md.getUserMedia.bind(md); window.__vraiGum = vrai;
        md.getUserMedia = async (o) => { await new Promise((r) => setTimeout(r, 2000)); return vrai(o); }; })()`);
      await ouvrirPanneau(chrome);
      const videAvant = await menu("#enr-camera");
      await chrome.cliquer('#enr-mode [data-mode="ecran"]');
      await chrome.ev(`(() => { const b = document.querySelector("#enr-bulle"); b.click(); b.click(); })()`);
      const pendant = await lire();
      await attendre(() => chrome.ev(`!document.querySelector("#enr-lancer").disabled`), 12_000, "les menus se remplissent et Lancer devient actif");
      await chrome.ev(`navigator.mediaDevices.getUserMedia = window.__vraiGum`);
      const apresListes = await lire();
      await chrome.cliquer("#enr-fermer");
      // 2. L'ouverture suivante : la caméra par défaut, pas « Aucune caméra ».
      await panneauPret(chrome);
      const reouvert = await menu("#enr-camera");
      await chrome.cliquer("#enr-fermer");
      // 3. Une valeur vide laissée par l'ancienne version de l'app ne vaut pas « Aucune caméra » non plus.
      await chrome.ev(`localStorage.setItem(${JSON.stringify(CLE_CHOIX)}, JSON.stringify({ mode: "onglet", camera: "", micro: "default", bulle: true }))`);
      await panneauPret(chrome);
      const ancienne = await menu("#enr-camera");
      // 4. Marie choisit « Aucune caméra » : là, oui, elle se garde.
      await chrome.ev(`(() => { const m = document.querySelector("#enr-camera"); m.value = ""; m.dispatchEvent(new Event("change", { bubbles: true })); })()`);
      const apresChoix = await lire();
      await chrome.cliquer("#enr-fermer");
      await panneauPret(chrome);
      const aucune = await menu("#enr-camera");
      await chrome.cliquer("#enr-fermer");
      await chrome.ev(`localStorage.removeItem(${JSON.stringify(CLE_CHOIX)})`);
      const sansAppareil = (c) => !("camera" in c) && !("micro" in c);
      const ok = videAvant.options === 0 && pendant.mode === "ecran" && pendant.bulle === true && sansAppareil(pendant)
        && sansAppareil(apresListes) && /fake_device_0/.test(reouvert.choisi) && /fake_device_0/.test(ancienne.choisi)
        && apresChoix.camera === "aucune" && aucune.choisi === "Aucune caméra";
      return { ok, detail: `menu caméra avant la liste : ${videAvant.options} option(s) ; mémoire après le clic sur un mode et la case : ${JSON.stringify(pendant)} ; une fois la liste remplie : ${JSON.stringify(apresListes)} ; réouverture : « ${reouvert.choisi} » ; ancienne valeur vide : « ${ancienne.choisi} » ; après le choix « Aucune caméra » : ${JSON.stringify(apresChoix)}, réouverture « ${aucune.choisi} »` };
    });

    // (b) 6 s en mode onglet, pause de 2 s au milieu : ecran.mp4 et camera.mp4 en h264+aac, ecran.mp4 dure 4 ± 1 s
    await preuve("(b) prise onglet de 6 s avec pause de 2 s : ecran.mp4 et camera.mp4 h264+aac, ecran.mp4 = 4 ± 1 s, bulle en bas à gauche, sans le « 1.00 » de Video Speed Controller", async () => {
      await accueil(chrome, serveur);
      await panneauPret(chrome);
      await lancerPrise(chrome);
      const n = await chrome.ev(`Enregistreur.etat().n`);
      const pipOuverte = await chrome.ev(FENETRE);
      const lireBulle = () => chrome.ev(`(() => { const b = document.querySelector(".bulle-camera"); if (!b) return null; const r = b.getBoundingClientRect();
        return { position: getComputedStyle(b).position, x: Math.round(r.x), y: Math.round(r.y), image: !!b.querySelector("video").srcObject,
          gauche: r.x < innerWidth / 2 }; })()`);
      const bulle = await lireBulle();
      const panneauFerme = await chrome.ev(`document.querySelector("#panneau-enregistrer").hidden`);
      // l'extension Video Speed Controller pose un <vsc-controller> devant chaque vidéo : il ne doit pas se voir
      const vitesseCachee = await chrome.ev(`(() => { const b = document.querySelector(".bulle-camera"); const c = document.createElement("vsc-controller");
        c.textContent = "1.00"; b.prepend(c); const d = getComputedStyle(c).display; c.remove(); return d === "none"; })()`);
      await chrome.glisser(".bulle-camera", 200, -120);
      const apresGlisse = await lireBulle();
      await dormir(1400);
      await commande(chrome, "pause");
      await dormir(400);
      const enPause = await temps(chrome);
      const libelle = await chrome.ev(`(() => { const r = ${RACINE}; const b = r && r.querySelector('[data-act="pause"]'); return b ? b.textContent : null; })()`);
      await dormir(1600);
      await commande(chrome, "pause");
      await dormir(2000);
      const prise = await arreterEtRevoir(chrome, serveur, n);
      const ecran = sonder(path.join(serveur.dossierPrise(n), "ecran.mp4"));
      const camera = sonder(path.join(serveur.dossierPrise(n), "camera.mp4"));
      const bulleApres = await lireBulle();
      await fermerRevue(chrome);
      const ok = h264aac(ecran) && h264aac(camera) && Math.abs(ecran.duree - 4) <= 1 && !ecran.erreurs && !camera.erreurs
        && /^Pause/.test(enPause || "") && /Reprendre/.test(libelle || "") && prise.etat === "a_decider"
        && bulle && bulle.position === "fixed" && bulle.image && bulle.gauche && vitesseCachee && panneauFerme && apresGlisse.x > bulle.x + 100 && apresGlisse.y < bulle.y - 60 && !bulleApres;
      return { ok, detail: `bulle ${JSON.stringify(bulle)}, « 1.00 » caché ${vitesseCachee} → après glissé (${apresGlisse && apresGlisse.x}, ${apresGlisse && apresGlisse.y}), retirée à la fin ${!bulleApres}, panneau fermé pendant la prise ${panneauFerme} ; ecran ${ecran.codecs} ${arr(ecran.duree)} s, camera ${camera.codecs} ${arr(camera.duree)} s, pause « ${enPause} » / bouton « ${libelle} », état ${prise.etat}, fenêtre de commande (PiP) ${pipOuverte ? "ouverte" : "absente, repli dans la page"}` };
    });

    // (c) le serveur d'essai est tué 5 s puis relancé en pleine prise de 10 s : ecran.mp4 = 10 ± 1,5 s, ffprobe muet
    await preuve("(c) serveur coupé 5 s en pleine prise de 10 s : ecran.mp4 = 10 ± 1,5 s, ffprobe et décodage muets", async () => {
      await accueil(chrome, serveur);
      await panneauPret(chrome);
      await lancerPrise(chrome);
      const debut = Date.now();
      const n = await chrome.ev(`Enregistreur.etat().n`);
      await dormir(2000);
      await serveur.tuer();
      let fileMax = 0;
      for (let i = 0; i < 10; i++) { await dormir(500); fileMax = Math.max(fileMax, await chrome.ev(`Enregistreur.etat().file`)); }
      await serveur.demarrer();
      await dormir(Math.max(0, 10_000 - (Date.now() - debut)));     // la prise dure dix secondes en tout
      const prise = await arreterEtRevoir(chrome, serveur, n);
      const f = path.join(serveur.dossierPrise(n), "ecran.mp4");
      const ecran = sonder(f);
      const decodage = decoder(f);
      await fermerRevue(chrome);
      const ok = h264aac(ecran) && Math.abs(ecran.duree - 10) <= 1.5 && !ecran.erreurs && !decodage.erreurs && decodage.code === 0 && prise.etat === "a_decider" && fileMax >= 1;
      return { ok, detail: `ecran ${arr(ecran.duree)} s, ffprobe « ${ecran.erreurs} », décodage « ${decodage.erreurs} », file pendant la coupure jusqu'à ${fileMax}, état ${prise.etat}` };
    });

    await preuve("(c2) « Arrêter » pendant une coupure : « Envoi des dernières secondes… », puis la revue quand le serveur revient", async () => {
      await accueil(chrome, serveur);
      await panneauPret(chrome);
      await lancerPrise(chrome);
      const n = await chrome.ev(`Enregistreur.etat().n`);
      await dormir(2000);
      await serveur.tuer();
      await dormir(1500);
      await commande(chrome, "arret");
      await dormir(2500);
      const alerte = await chrome.ev(`(() => { const r = ${RACINE}; const a = r && r.querySelector(".cmd-alerte"); return a && !a.hidden ? a.textContent : null; })()`);
      const revueTropTot = await chrome.visible("#revue-video");
      await serveur.demarrer();
      await attendre(() => chrome.visible("#revue-video"), 60_000, "la revue s'ouvre quand le serveur revient");
      const prise = (await serveur.prises()).find((p) => p.n === n);
      const f = path.join(serveur.dossierPrise(n), "ecran.mp4");
      const ecran = sonder(f);
      const decodage = decoder(f);
      await fermerRevue(chrome);
      const ok = alerte === "Envoi des dernières secondes…" && !revueTropTot && prise.etat === "a_decider" && h264aac(ecran)
        && Math.abs(ecran.duree - 3.5) <= 1.5 && !ecran.erreurs && !decodage.erreurs;
      return { ok, detail: `message pendant la coupure « ${alerte} », revue avant le retour du serveur ${revueTropTot}, état ${prise.etat}, ecran ${arr(ecran.duree)} s, décodage « ${decodage.erreurs} »` };
    });

    // (c3) `finir` traîne (longue prise) : un `vivant` répond 409 pendant l'attente, et la revue s'ouvre quand même
    await preuve("(c3) « Arrêter » quand `finir` traîne 9 s : caméra et partage déjà fermés, un 409 sur `vivant` ne coupe rien, la revue s'ouvre", async () => {
      await accueil(chrome, serveur);
      await panneauPret(chrome);
      await lancerPrise(chrome);
      const n = await chrome.ev(`Enregistreur.etat().n`);
      await dormir(2500);
      const lent = path.join(tmp, "finir-lent");
      fs.writeFileSync(lent, "9");
      let ouvertes, revueTropTot, statuts, toast;
      try {
        await commande(chrome, "arret");
        await dormir(2000);
        // Le serveur tient encore la réponse de `finir` : les pistes de la caméra, du micro et du partage sont déjà fermées.
        ouvertes = await chrome.ev(`[...window.__flux.flatMap((s) => s.getTracks()), ...window.__partage.getTracks()].filter((t) => t.readyState === "live").length`);
        revueTropTot = await chrome.visible("#revue-video");
        await attendre(() => chrome.visible("#revue-video"), 40_000, "la revue s'ouvre malgré les 409");
        statuts = await chrome.ev(`window.__vivants.slice()`);
        toast = (await chrome.texte("#toast")).trim();
      } finally { fs.rmSync(lent, { force: true }); }
      const prise = (await serveur.prises()).find((p) => p.n === n);
      const ecran = sonder(path.join(serveur.dossierPrise(n), "ecran.mp4"));
      await fermerRevue(chrome);
      const ok = ouvertes === 0 && !revueTropTot && statuts.includes(409) && !/arrêt/.test(toast) && prise.etat === "a_decider"
        && h264aac(ecran) && Math.abs(ecran.duree - 4.5) <= 2;
      return { ok, detail: `pistes encore ouvertes 2 s après « Arrêter » : ${ouvertes}, revue avant la réponse de finir ${revueTropTot}, réponses de vivant ${JSON.stringify(statuts)}, toast « ${toast} », état ${prise.etat}, ecran ${arr(ecran.duree)} s` };
    });

    // (d) prise de 20 s : la file d'envoi ne dépasse jamais 3 morceaux ; la fenêtre de commande fermée à mi-parcours, la prise continue
    await preuve("(d) prise de 20 s : file ≤ 3 morceaux, la prise survit à la fermeture de la fenêtre de commande, le signe de vie part toutes les 5 s", async () => {
      await accueil(chrome, serveur);
      await panneauPret(chrome);
      await lancerPrise(chrome);
      const n = await chrome.ev(`Enregistreur.etat().n`);
      const pipAvant = await chrome.ev(FENETRE);
      let max = 0, echantillons = 0, barreVue = false, tempsAvant = null, tempsApres = null;
      const fin = Date.now() + 20_000;
      let ferme = false;
      while (Date.now() < fin) {
        max = Math.max(max, await chrome.ev(`Enregistreur.etat().file`));
        echantillons++;
        if (!ferme && Date.now() > fin - 12_000) {
          ferme = true;
          tempsAvant = await temps(chrome);
          await chrome.ev(`(() => { if (${FENETRE}) documentPictureInPicture.window.close(); })()`);
          await dormir(300);
          barreVue = await chrome.visible("#barre-enregistrement");
        }
        await dormir(250);
      }
      tempsApres = await temps(chrome);
      const encore = await chrome.ev(`Enregistreur.etat().enCours`);
      const cadence = await chrome.ev(`Enregistreur.etat().vivant`);
      const vivants = await chrome.ev(`window.__vivants.slice()`);
      const prise = await arreterEtRevoir(chrome, serveur, n);
      const ecran = sonder(path.join(serveur.dossierPrise(n), "ecran.mp4"));
      await fermerRevue(chrome);
      const ok = max <= 3 && echantillons >= 40 && barreVue && encore && Math.abs(ecran.duree - 20) <= 2 && h264aac(ecran) && prise.etat === "a_decider"
        && cadence === "worker" && vivants.length >= 3 && vivants.every((v) => v === 200);
      return { ok, detail: `file max ${max} sur ${echantillons} lectures, fenêtre PiP ${pipAvant ? "ouverte puis fermée" : "absente (repli depuis le début)"}, barre dans la page ${barreVue}, temps « ${tempsAvant} » puis « ${tempsApres} », ecran ${arr(ecran.duree)} s, signe de vie par ${cadence} : ${vivants.length} réponses ${vivants.length ? [...new Set(vivants)] : ""}` };
    });

    // (e) caméra seule : camera-seule.mp4 et pas de camera.mp4
    await preuve("(e) caméra seule : camera-seule.mp4 h264+aac, aucun camera.mp4, Marie se voit dans les commandes", async () => {
      await accueil(chrome, serveur);
      await panneauPret(chrome, "camera");
      await lancerPrise(chrome);
      const n = await chrome.ev(`Enregistreur.etat().n`);
      const mode = await chrome.ev(`Enregistreur.etat().mode`);
      const memoire = await chrome.ev(`JSON.parse(localStorage.getItem(${JSON.stringify(CLE_CHOIX)}) || "{}")`);
      const bulle = await chrome.ev(`!!document.querySelector(".bulle-camera")`);
      await dormir(1000);
      const miroir = await chrome.ev(`(() => { const r = ${RACINE}; const v = r && r.querySelector("video.cmd-camera.entiere"); if (!v) return null;
        const pistes = v.srcObject ? v.srcObject.getVideoTracks() : [];
        return { large: Math.round(v.getBoundingClientRect().width), vivante: pistes.length === 1 && pistes[0].readyState === "live", image: v.videoWidth > 0 }; })()`);
      await dormir(3000);
      const prise = await arreterEtRevoir(chrome, serveur, n);
      const seule = sonder(path.join(serveur.dossierPrise(n), "camera-seule.mp4"));
      const camera = fs.existsSync(path.join(serveur.dossierPrise(n), "camera.mp4"));
      const ecran = fs.existsSync(path.join(serveur.dossierPrise(n), "ecran.mp4"));
      await fermerRevue(chrome);
      const ok = h264aac(seule) && !camera && !ecran && mode === "camera" && Object.keys(prise.pistes).join() === "camera-seule"
        && memoire.mode === "camera" && /^[0-9a-f]{20,}$/.test(memoire.camera || "") && !!memoire.micro && memoire.bulle === true && !bulle
        && !!miroir && miroir.vivante && miroir.image && miroir.large >= 150;
      return { ok, detail: `mémoire ${JSON.stringify(memoire).slice(0, 90)}…, bulle dans la page ${bulle}, aperçu dans les commandes ${JSON.stringify(miroir)}, camera-seule ${seule.codecs} ${arr(seule.duree)} s, camera.mp4 ${camera ? "présent" : "absent"}, ecran.mp4 ${ecran ? "présent" : "absent"}, pistes ${Object.keys(prise.pistes)}, mode ${mode}` };
    });

    // (f) sans piste audio partagée : le message s'affiche, puis « Lancer quand même » enregistre
    await preuve("(f) sans son partagé : message exact, puis « Lancer quand même » enregistre", async () => {
      await accueil(chrome, serveur);
      await chrome.ev(`window.__sansSon = true`);
      await panneauPret(chrome);
      const avant = (await serveur.prises()).length;
      await chrome.cliquer("#enr-lancer");
      await attendre(() => chrome.visible("#enr-son"), 15_000, "le message de son manquant");
      const message = (await chrome.texte("#enr-son-texte")).trim();
      const apresMessage = (await serveur.prises()).length;
      await chrome.cliquer("#enr-son-oui");
      await attendre(async () => /^●/.test((await temps(chrome)) || ""), 30_000, "la prise démarre après « Lancer quand même »", 250);
      const n = await chrome.ev(`Enregistreur.etat().n`);
      await dormir(3000);
      const prise = await arreterEtRevoir(chrome, serveur, n);
      const ecran = sonder(path.join(serveur.dossierPrise(n), "ecran.mp4"));
      await fermerRevue(chrome);
      const ok = message === MSG.sonOnglet && apresMessage === avant && h264aac(ecran) && prise.etat === "a_decider";
      return { ok, detail: `message « ${message} », prises avant/après le message ${avant}/${apresMessage}, ecran ${ecran.codecs} ${arr(ecran.duree)} s (la voix seule : le micro est mélangé)` };
    });
    await preuve("(f2) sans son partagé, « Annuler » : rien n'est créé, le partage est fermé, Lancer est de nouveau actif", async () => {
      await accueil(chrome, serveur);
      await chrome.ev(`window.__sansSon = true`);
      await panneauPret(chrome);
      const avant = (await serveur.prises()).length;
      await chrome.cliquer("#enr-lancer");
      await attendre(() => chrome.visible("#enr-son"), 15_000, "le message de son manquant");
      await chrome.cliquer("#enr-son-non");
      await attendre(() => chrome.ev(`!document.querySelector("#enr-lancer").disabled && document.querySelector("#enr-son").hidden`), 8000, "retour au panneau de départ");
      const apres = (await serveur.prises()).length;
      const etat = await chrome.ev(`({ enCours: Enregistreur.etat().enCours, fini: window.__partage.getVideoTracks()[0].readyState })`);
      await chrome.ev(`window.__sansSon = false`);
      await chrome.cliquer("#enr-fermer");
      return { ok: apres === avant && !etat.enCours && etat.fini === "ended", detail: `prises ${avant} → ${apres}, enCours ${etat.enCours}, piste vidéo partagée ${etat.fini}` };
    });

    await preuve("(f3) plus de geste utilisateur après le choix du partage : « Démarrer » apparaît, son clic lance la prise", async () => {
      await accueil(chrome, serveur);
      await chrome.ev(`Object.defineProperty(navigator, "userActivation", { value: { isActive: false }, configurable: true })`);
      await panneauPret(chrome);
      const avant = (await serveur.prises()).length;
      await chrome.cliquer("#enr-lancer");
      await attendre(() => chrome.visible("#enr-demarrer"), 15_000, "le bouton Démarrer");
      const apres = (await serveur.prises()).length;
      await chrome.cliquer("#enr-demarrer-bouton");
      await attendre(async () => /^●/.test((await temps(chrome)) || ""), 30_000, "la prise démarre après Démarrer", 250);
      const n = await chrome.ev(`Enregistreur.etat().n`);
      await dormir(2000);
      const prise = await arreterEtRevoir(chrome, serveur, n);
      await fermerRevue(chrome);
      return { ok: prise.etat === "a_decider" && apres === avant, detail: `prises avant/pendant l'attente ${avant}/${apres}, prise ${n} : ${prise.etat}` };
    });

    await preuve("(f4) écran entier sans son partagé : le message dit que le son du Mac n'est pas capté (sans affirmer que Chrome ne peut pas), puis « Annuler »", async () => {
      await accueil(chrome, serveur);
      await chrome.ev(`window.__sansSon = true`);
      await panneauPret(chrome, "ecran");
      const avant = (await serveur.prises()).length;
      await chrome.cliquer("#enr-lancer");
      await attendre(() => chrome.visible("#enr-son"), 15_000, "le message de son manquant");
      const message = (await chrome.texte("#enr-son-texte")).trim();
      await chrome.cliquer("#enr-son-non");
      await attendre(() => chrome.ev(`!document.querySelector("#enr-lancer").disabled && document.querySelector("#enr-son").hidden`), 8000, "retour au panneau de départ");
      const apres = (await serveur.prises()).length;
      await chrome.ev(`window.__sansSon = false`);
      await chrome.cliquer("#enr-fermer");
      return { ok: message === MSG.sonEcran && apres === avant && !/ne capte pas/.test(message), detail: `message « ${message} », prises ${avant} → ${apres}` };
    });

    // (g) « ended » sur la piste vidéo partagée finit la prise : la revue s'ouvre, la prise est a_decider
    await preuve("(g) « Arrêter le partage » de Chrome (ended) : la revue s'ouvre, la prise est a_decider", async () => {
      await accueil(chrome, serveur);
      await panneauPret(chrome);
      await lancerPrise(chrome);
      const n = await chrome.ev(`Enregistreur.etat().n`);
      await dormir(3000);
      await chrome.ev(`window.__partage.getVideoTracks()[0].dispatchEvent(new Event("ended"))`);
      await attendre(() => chrome.visible("#revue-video"), 60_000, "la revue s'ouvre");
      const prise = (await serveur.prises()).find((p) => p.n === n);
      const encore = await chrome.ev(`Enregistreur.etat().enCours`);
      const lecteur = await chrome.ev(`document.querySelector("#rev-lecteur").getAttribute("src")`);
      const ecran = sonder(path.join(serveur.dossierPrise(n), "ecran.mp4"));
      await fermerRevue(chrome);
      const ok = prise.etat === "a_decider" && !encore && h264aac(ecran) && Math.abs(ecran.duree - 3) <= 1.5 && lecteur === `/media/${ANALYSE}/videos/${n}/ecran.mp4`;
      return { ok, detail: `état ${prise.etat}, enCours ${encore}, lecteur ${lecteur}, ecran ${arr(ecran.duree)} s` };
    });

    // (h) un Chrome sans appareils factices : le message d'erreur et Lancer grisé ; les trois messages par e.name
    await preuve("(h) Chrome sans appareils factices : message NotAllowed/NotFound et Lancer grisé", async () => {
      chromeSansAppareils = await Chrome.lancer(tmp, { factices: false });
      await accueil(chromeSansAppareils, serveur);
      await chromeSansAppareils.cliquer("#bouton-enregistrer");
      await attendre(() => chromeSansAppareils.visible("#enr-message"), 15_000, "un message d'erreur d'appareils");
      const message = (await chromeSansAppareils.texte("#enr-message")).trim();
      const grise = await chromeSansAppareils.ev(`document.querySelector("#enr-lancer").disabled`);
      await chromeSansAppareils.fermer();
      chromeSansAppareils = null;
      return { ok: (message === MSG.droit || message === MSG.absent) && grise, detail: `message « ${message} », Lancer grisé ${grise}` };
    });
    for (const [nom, attendu] of [["NotAllowedError", MSG.droit], ["NotReadableError", MSG.pris], ["NotFoundError", MSG.absent]]) {
      await preuve(`(h) ${nom} simulée : le message exact et Lancer grisé`, async () => {
        await accueil(chrome, serveur);
        await chrome.ev(`navigator.mediaDevices.getUserMedia = () => Promise.reject(new DOMException("simulée", ${JSON.stringify(nom)}))`);
        await chrome.cliquer("#bouton-enregistrer");
        await attendre(() => chrome.visible("#enr-message"), 10_000, "un message d'erreur d'appareils");
        const message = (await chrome.texte("#enr-message")).trim();
        const grise = await chrome.ev(`document.querySelector("#enr-lancer").disabled`);
        return { ok: message === attendu && grise, detail: `message « ${message} », Lancer grisé ${grise}` };
      });
    }

    // (i) « Garder » avec le titre « Essai » ; « Refaire » supprime la prise
    await preuve("(i) « Garder » avec le titre « Essai » passe la prise à gardee ; « Refaire » la supprime", async () => {
      await accueil(chrome, serveur);
      await panneauPret(chrome);
      await lancerPrise(chrome);
      const n1 = await chrome.ev(`Enregistreur.etat().n`);
      await dormir(2000);
      await arreterEtRevoir(chrome, serveur, n1);
      const avantTitre = await chrome.ev(`document.querySelector("#rev-titre").value`);
      await chrome.ev(`(() => { const t = document.querySelector("#rev-titre"); t.value = "Essai"; t.dispatchEvent(new Event("input", { bubbles: true })); })()`);
      await chrome.cliquer("#rev-garder");
      await attendre(async () => !(await chrome.visible("#revue-video")), 15_000, "la revue se ferme après Garder");
      const gardee = (await serveur.prises()).find((p) => p.n === n1);

      await panneauPret(chrome);
      await lancerPrise(chrome);
      const n2 = await chrome.ev(`Enregistreur.etat().n`);
      await dormir(2000);
      await arreterEtRevoir(chrome, serveur, n2);
      await chrome.cliquer("#rev-refaire");     // « Refaire » demande « Confirmer ? » : un second clic, au moins 700 ms après
      await dormir(800);
      await chrome.cliquer("#rev-refaire");
      await attendre(() => chrome.visible("#panneau-enregistrer"), 15_000, "le panneau de départ se rouvre après Refaire");
      const reste = (await serveur.prises()).find((p) => p.n === n2);
      const dossier = fs.existsSync(serveur.dossierPrise(n2));
      await chrome.cliquer("#enr-fermer");
      const ok = gardee && gardee.etat === "gardee" && gardee.titre === "Essai" && !reste && !dossier && !!avantTitre;
      return { ok, detail: `titre proposé « ${avantTitre} », prise ${n1} : ${gardee && gardee.etat} / « ${gardee && gardee.titre} » ; prise ${n2} après Refaire : ${reste ? "encore listée" : "supprimée"}, dossier ${dossier ? "présent" : "effacé"}` };
    });

    await preuve("(i2) création refusée (une prise tourne déjà) : le message du serveur, rien ne démarre, tout est fermé", async () => {
      await accueil(chrome, serveur);
      await panneauPret(chrome);
      const autre = (await serveur.json(`/api/analyses/${ANALYSE}/videos`, { method: "POST", headers: JSON_ENTETES, body: JSON.stringify({ mode: "onglet", pistes: ["ecran"] }) })).video;
      const avant = (await serveur.prises()).length;
      await chrome.cliquer("#enr-lancer");
      await attendre(() => chrome.visible("#enr-message"), 20_000, "le message du serveur");
      await attendre(() => chrome.ev(`!document.querySelector("#enr-lancer").disabled`), 10_000, "Lancer redevient actif");
      const message = (await chrome.texte("#enr-message")).trim();
      const apres = (await serveur.prises()).length;
      const etat = await chrome.ev(`({ enCours: Enregistreur.etat().enCours, partage: window.__partage.getVideoTracks()[0].readyState, pip: ${FENETRE}, panneau: !document.querySelector("#panneau-enregistrer").hidden })`);
      await serveur.json(`/api/analyses/${ANALYSE}/videos/${autre.n}/finir`, { method: "POST" });
      await serveur.json(`/api/analyses/${ANALYSE}/videos/${autre.n}`, { method: "DELETE" });
      await chrome.cliquer("#enr-fermer");
      const ok = message === MSG.occupe && apres === avant && !etat.enCours && etat.partage === "ended" && !etat.pip && etat.panneau;
      return { ok, detail: `message « ${message} », prises ${avant} → ${apres}, ${JSON.stringify(etat)}` };
    });
    await preuve("(i3) le serveur refuse un morceau (409, prise finie ailleurs) : la prise s'arrête, le message du serveur s'affiche, tout est fermé", async () => {
      await accueil(chrome, serveur);
      await panneauPret(chrome);
      await lancerPrise(chrome);
      const n = await chrome.ev(`Enregistreur.etat().n`);
      // Le serveur finit la prise une fois trois morceaux reçus : le premier n'est que l'en-tête du MP4, et une prise finie
      // sans image finit « Interrompue » (une attente fixe de 2,5 s ne suffit pas quand la machine est chargée).
      await attendre(async () => ((await serveur.prises()).find((p) => p.n === n)?.pistes?.ecran?.morceaux || 0) >= 3, 20_000, "le serveur a reçu trois morceaux");
      await serveur.json(`/api/analyses/${ANALYSE}/videos/${n}/finir`, { method: "POST" });
      await attendre(() => chrome.ev(`!Enregistreur.etat().enCours`), 15_000, "la prise s'arrête d'elle-même");
      const toast = (await chrome.texte("#toast")).trim();
      const etat = await chrome.ev(`({ partage: window.__partage.getVideoTracks()[0].readyState, pip: ${FENETRE}, barre: !!document.querySelector("#barre-enregistrement"), bulle: !!document.querySelector(".bulle-camera"), revue: !document.querySelector("#revue-video").hidden })`);
      const prise = (await serveur.prises()).find((p) => p.n === n);
      const ok = /^Cet enregistrement s'est arrêté/.test(toast) && etat.partage === "ended" && !etat.pip && !etat.barre && !etat.bulle && !etat.revue && prise.etat === "a_decider";
      return { ok, detail: `toast « ${toast} », ${JSON.stringify(etat)}, prise ${prise.etat}` };
    });
    await preuve("(i4) prise rendue avec une erreur : le message à la place du lecteur, seulement « Refaire »", async () => {
      await accueil(chrome, serveur);
      await chrome.ev(`Enregistreur.revoir(${JSON.stringify(ANALYSE)}, { n: 99, etat: "interrompue", erreur: "Aucune image reçue : supprime-la.", titre: "x", principale: "ecran", dans_swipe: true })`);
      const v = await chrome.ev(`(() => { const vis = (s) => { const e = document.querySelector(s); return !e.hidden && e.getBoundingClientRect().width > 0; };
        return { lecteur: vis("#rev-lecteur"), erreur: vis("#rev-erreur") && document.querySelector("#rev-erreur").textContent, garder: vis("#rev-garder"), champs: vis("#rev-champs"), refaire: vis("#rev-refaire") }; })()`);
      await fermerRevue(chrome);
      // Irréparable mais avec des images reçues : le fichier brut est dans le dossier, le message dit de ne pas la supprimer,
      // et « Refaire » (qui efface la prise) n'est donc pas proposé.
      const irreparable = "La vidéo n'a pas pu être réparée : ne la supprime pas, le fichier brut est dans le dossier (bouton « Ouvrir le dossier »).";
      await chrome.ev(`Enregistreur.revoir(${JSON.stringify(ANALYSE)}, { n: 99, etat: "interrompue", erreur: ${JSON.stringify(irreparable)}, titre: "x", principale: "ecran", dans_swipe: true, pistes: { ecran: { morceaux: 12, octets: 9000 } } })`);
      const w = await chrome.ev(`(() => { const vis = (s) => { const e = document.querySelector(s); return !e.hidden && e.getBoundingClientRect().width > 0; };
        return { lecteur: vis("#rev-lecteur"), erreur: vis("#rev-erreur") && document.querySelector("#rev-erreur").textContent, garder: vis("#rev-garder"), champs: vis("#rev-champs"), refaire: vis("#rev-refaire") }; })()`);
      await fermerRevue(chrome);
      const ok = !v.lecteur && v.erreur === "Aucune image reçue : supprime-la." && !v.garder && !v.champs && v.refaire
        && !w.lecteur && w.erreur === irreparable && !w.garder && !w.champs && !w.refaire;
      return { ok, detail: `aucune image : ${JSON.stringify(v)} ; irréparable avec images : ${JSON.stringify(w)}` };
    });

    // (i5) la VSL de l'analyse ne joue pas sous la revue, et Espace dans la revue ne la relance pas
    await preuve("(i5) la VSL joue, la revue s'ouvre : la VSL est en pause, et Espace dans la revue ne la relance pas", async () => {
      await viderPrises(serveur);
      const n = await fabriquerPrise(serveur, morceau);
      await accueil(chrome, serveur);                                // la VSL se lit, en boucle
      await ouvrirMesVideos(chrome, 1);
      const etatVsl = () => chrome.ev(`(() => { const v = document.querySelector("#video"); return { pause: v.paused, t: Math.round(v.currentTime * 10) / 10 }; })()`);
      await attendre(async () => { const e = await etatVsl(); return !e.pause && e.t > 0.3; }, 10_000, "la VSL joue avant la revue");
      await chrome.cliquer(bouton(n, "lire"));
      await attendre(() => chrome.visible("#revue-video"), 8000, "la revue s'ouvre");
      const ouverte = await etatVsl();
      // Le focus quitte le bouton « Lire » (derrière la fenêtre) : Espace va à la page, comme quand Marie ne touche rien.
      await chrome.ev(`document.activeElement && document.activeElement.blur()`);
      await taper(chrome, " ", "Space", 32);
      await dormir(600);
      const apresEspace = await etatVsl();
      await dormir(600);
      const plusTard = await etatVsl();
      const revueOuverte = await chrome.visible("#revue-video");
      await fermerRevue(chrome);
      const ok = ouverte.pause && apresEspace.pause && plusTard.pause && plusTard.t === apresEspace.t && revueOuverte;
      return { ok, detail: `à l'ouverture de la revue : ${JSON.stringify(ouverte)}, après Espace : ${JSON.stringify(apresEspace)}, 0,6 s plus tard : ${JSON.stringify(plusTard)}` };
    });

    // (i6) un message d'erreur passe au-dessus de la revue : il se voit
    await preuve("(i6) un refus du serveur pendant la revue : le message s'affiche au-dessus de la fenêtre, pas dessous", async () => {
      await viderPrises(serveur);
      const n = await fabriquerPrise(serveur, morceau);
      await accueil(chrome, serveur);
      await ouvrirMesVideos(chrome, 1);
      await chrome.cliquer(bouton(n, "lire"));
      await attendre(() => chrome.visible("#revue-video"), 8000, "la revue s'ouvre");
      await chrome.ev(`(() => { const vrai = window.fetch.bind(window); window.__vrai = vrai;
        window.fetch = (u, o) => (o && o.method === "PUT" && String(u).endsWith("/videos/${n}")) ? Promise.resolve(new Response(JSON.stringify({ erreur: "Le rangement tourne déjà : attends qu'il finisse." }),
          { status: 409, headers: { "Content-Type": "application/json" } })) : vrai(u, o); })()`);
      await chrome.cliquer("#rev-garder");
      await attendre(async () => (await chrome.texte("#toast")).includes("Le rangement tourne déjà"), 5000, "le message s'affiche");
      const vue = await chrome.ev(`(() => { const t = document.querySelector("#toast"), b = t.getBoundingClientRect();
        const e = document.elementFromPoint(b.x + b.width / 2, b.y + b.height / 2);
        return { visible: !t.hidden && b.width > 0, dessus: !!e && (e === t || t.contains(e)), zToast: getComputedStyle(t).zIndex, zRevue: getComputedStyle(document.querySelector("#revue-video")).zIndex }; })()`);
      await chrome.ev(`window.fetch = window.__vrai`);
      await fermerRevue(chrome);
      return { ok: vue.visible && vue.dessus, detail: `${JSON.stringify(vue)}` };
    });

    // ------------------------------------------------------------------ la liste « Mes vidéos » (tâche 4)
    await preuve("(j) deux prises (une gardée, une à décider) : l'onglet « Mes vidéos » compte 2, chaque carte dit son état et ses actions", async () => {
      await viderPrises(serveur);
      const n1 = await fabriquerPrise(serveur, morceau, { garder: true, titre: "Prise gardée" });
      const n2 = await fabriquerPrise(serveur, morceau);
      await accueil(chrome, serveur);
      await attendre(() => chrome.ev(`document.querySelector("#n-videos").textContent === "2"`), 10_000, "la pastille de l'onglet compte 2");
      const ongletTexte = (await chrome.texte('.onglet[data-onglet="videos"]')).replace(/\s+/g, " ").trim();
      const fermeAvant = await chrome.ev(`document.querySelector("#panneau-videos").hidden`);
      await ouvrirMesVideos(chrome, 2);
      const liste = await cartes(chrome);
      const c1 = liste.find((x) => x.n === n1), c2 = liste.find((x) => x.n === n2);
      const videVisible = await chrome.visible("#vide-videos");
      const communes = ["lire", "renommer", "dossier", "supprimer", "swipe"];
      const format = /^\d+ min \d{2} · (?:< 0,1|\d+,\d) Mo · \S/;
      const ok = ongletTexte === "Mes vidéos 2" && fermeAvant && !videVisible && !!c1 && !!c2
        && c2.badge === "À décider" && c1.badge === "Gardée" && c1.titre === "Prise gardée"
        && communes.every((a) => c1.actes.includes(a) && c2.actes.includes(a)) && c2.actes.includes("garder") && !c1.actes.includes("garder")
        && c1.swipe === true && c2.swipe === true && format.test(c1.meta) && format.test(c2.meta) && c1.image && c2.image;
      return { ok, detail: `onglet « ${ongletTexte} », panneau fermé d'abord ${fermeAvant}, message de liste vide ${videVisible ? "visible" : "caché"} ; gardée : ${JSON.stringify(c1)} ; à décider : ${JSON.stringify(c2)}` };
    });

    await preuve("(j2) actions d'une carte : Ouvrir le dossier appelle la bonne adresse, Garder passe la prise à Gardée, Lire ouvre la revue sans Garder ni Refaire", async () => {
      await viderPrises(serveur);
      const n = await fabriquerPrise(serveur, morceau);
      await accueil(chrome, serveur);
      await ouvrirMesVideos(chrome, 1);
      // Le clic « Ouvrir le dossier » ne doit pas ouvrir le Finder du Mac pendant l'essai : la page ne l'envoie pas, elle le note.
      await chrome.ev(`(() => { const vrai = window.fetch.bind(window); window.__dossiers = [];
        window.fetch = (u, o) => String(u).endsWith("/dossier") ? (window.__dossiers.push(String(u)),
          Promise.resolve(new Response('{"ok":true}', { status: 200, headers: { "Content-Type": "application/json" } }))) : vrai(u, o); })()`);
      await chrome.cliquer(bouton(n, "dossier"));
      await attendre(() => chrome.ev(`window.__dossiers.length === 1`), 5000, "la page appelle /dossier");
      const dossiers = await chrome.ev(`window.__dossiers.slice()`);
      await chrome.cliquer(bouton(n, "garder"));
      await attendre(async () => (await cartes(chrome)).find((x) => x.n === n)?.badge === "Gardée", 10_000, "la carte passe à Gardée");
      const apres = (await cartes(chrome)).find((x) => x.n === n);
      const surServeur = (await serveur.prises()).find((p) => p.n === n);
      await chrome.cliquer(bouton(n, "lire"));
      await attendre(() => chrome.visible("#revue-video"), 8000, "la revue s'ouvre");
      const revue = await chrome.ev(`({ src: document.querySelector("#rev-lecteur").getAttribute("src"), garder: !document.querySelector("#rev-garder").hidden,
        refaire: !document.querySelector("#rev-refaire").hidden, champs: !document.querySelector("#rev-champs").hidden })`);
      await fermerRevue(chrome);
      const ok = dossiers.length === 1 && dossiers[0] === `${URL_VIDEOS}/${n}/dossier` && apres.badge === "Gardée" && !apres.actes.includes("garder")
        && surServeur.etat === "gardee" && revue.src === `/media/${ANALYSE}/videos/${n}/ecran.mp4` && !revue.garder && !revue.refaire && !revue.champs;
      return { ok, detail: `adresse du dossier ${JSON.stringify(dossiers)}, carte après Garder « ${apres.badge} » (actions ${apres.actes}), serveur ${surServeur.etat}, revue ${JSON.stringify(revue)}` };
    });

    await preuve("(j3) caméra à part irréparable (40 octets) : la prise est « À décider », sans camera.mp4, lisible et gardable depuis la liste", async () => {
      await viderPrises(serveur);
      const { video, erreur } = await serveur.json(URL_VIDEOS, { method: "POST", headers: JSON_ENTETES, body: JSON.stringify({ mode: "onglet", pistes: ["ecran", "camera"] }) });
      if (!video) throw new Error(`création refusée : ${erreur}`);
      const n = video.n;
      const envoyer = (piste, octets) => fetch(`${serveur.url}${URL_VIDEOS}/${n}/${piste}?i=0`, { method: "PUT", body: octets });
      if (!(await envoyer("ecran", morceau)).ok || !(await envoyer("camera", Buffer.alloc(40))).ok) throw new Error("morceau refusé");
      const fin = (await serveur.json(`${URL_VIDEOS}/${n}/finir`, { method: "POST" })).video;
      const dossier = serveur.dossierPrise(n);
      const fichiers = fs.readdirSync(dossier).sort();
      await accueil(chrome, serveur);
      await ouvrirMesVideos(chrome, 1);
      const carte = (await cartes(chrome))[0];
      await chrome.cliquer(bouton(n, "lire"));
      await attendre(() => chrome.visible("#revue-video"), 8000, "la revue s'ouvre");
      const revue = await attendre(async () => { const r = await chrome.ev(`(() => { const l = document.querySelector("#rev-lecteur");
        return { src: l.getAttribute("src"), pret: l.readyState >= 1 && l.duration > 1, visible: !l.hidden, erreur: !document.querySelector("#rev-erreur").hidden }; })()`); return r.pret ? r : null; },
        10_000, "la revue lit ecran.mp4");
      await fermerRevue(chrome);
      await chrome.cliquer(bouton(n, "garder"));
      await attendre(async () => (await cartes(chrome))[0]?.badge === "Gardée", 10_000, "la carte passe à Gardée");
      const gardee = (await serveur.prises()).find((x) => x.n === n);
      const ok = fin.etat === "a_decider" && fin.erreur === "" && Object.keys(fin.pistes).join() === "ecran" && fichiers.includes("camera.part") && !fichiers.includes("camera.mp4")
        && carte.badge === "À décider" && carte.actes.includes("lire") && carte.actes.includes("garder") && !carte.erreur
        && revue.src === `/media/${ANALYSE}/videos/${n}/ecran.mp4` && revue.visible && !revue.erreur && gardee.etat === "gardee";
      return { ok, detail: `après finir : ${fin.etat}, pistes ${Object.keys(fin.pistes)}, dossier ${fichiers} ; carte « ${carte.badge} » (actions ${carte.actes}) ; revue ${JSON.stringify(revue)} ; après Garder : ${gardee.etat}` };
    });

    await preuve("(k) Renommer en « Nouveau titre » (Échap annule), puis recharger la page : le titre est gardé", async () => {
      await viderPrises(serveur);
      const n = await fabriquerPrise(serveur, morceau);
      await accueil(chrome, serveur);
      await ouvrirMesVideos(chrome, 1);
      const champ = `#liste-videos .mv-carte[data-n="${n}"] input.mv-edition`;
      const taper = (texte, touche) => chrome.ev(`(() => { const c = document.querySelector(${JSON.stringify(champ)}); c.value = ${JSON.stringify(texte)};
        c.dispatchEvent(new KeyboardEvent("keydown", { key: ${JSON.stringify(touche)}, bubbles: true })); })()`);
      await chrome.cliquer(bouton(n, "renommer"));
      await attendre(() => chrome.ev(`!!document.querySelector(${JSON.stringify(champ)})`), 5000, "le champ du titre s'ouvre");
      const propose = await chrome.ev(`document.querySelector(${JSON.stringify(champ)}).value`);
      await taper("Annulé", "Escape");
      await attendre(() => chrome.ev(`!document.querySelector(${JSON.stringify(champ)})`), 5000, "Échap referme le champ");
      const apresEchap = (await serveur.prises()).find((p) => p.n === n).titre;
      await chrome.cliquer(bouton(n, "renommer"));
      await attendre(() => chrome.ev(`!!document.querySelector(${JSON.stringify(champ)})`), 5000, "le champ du titre se rouvre");
      await taper("Nouveau titre", "Enter");
      await attendre(async () => (await serveur.prises()).find((p) => p.n === n)?.titre === "Nouveau titre", 8000, "le serveur a le nouveau titre");
      await accueil(chrome, serveur);
      await ouvrirMesVideos(chrome, 1);
      const apres = (await cartes(chrome))[0];
      return { ok: !!propose && apresEchap === propose && apres.titre === "Nouveau titre", detail: `titre proposé « ${propose} », après Échap « ${apresEchap} », après rechargement la carte dit « ${apres.titre} »` };
    });

    await preuve("(l) décocher « Dans le swipe », puis recharger la page : la case reste décochée", async () => {
      await viderPrises(serveur);
      const n = await fabriquerPrise(serveur, morceau);
      await accueil(chrome, serveur);
      await ouvrirMesVideos(chrome, 1);
      const avant = (await cartes(chrome))[0].swipe;
      await chrome.cliquer(`#liste-videos .mv-carte[data-n="${n}"] .bascule`);
      await attendre(async () => (await serveur.prises()).find((p) => p.n === n)?.dans_swipe === false, 8000, "le serveur a dans_swipe = false");
      await accueil(chrome, serveur);
      await ouvrirMesVideos(chrome, 1);
      const apres = (await cartes(chrome))[0].swipe;
      return { ok: avant === true && apres === false, detail: `case avant ${avant}, après le clic et le rechargement ${apres}` };
    });

    const ETAT_PAGE = `({ chemin: location.pathname, analyse: !document.querySelector("#vue-analyse").hidden, biblio: !document.querySelector("#vue-biblio").hidden,
      toast: document.querySelector("#toast").hidden ? "" : document.querySelector("#toast").textContent })`;
    await preuve("(m) pendant une prise : « Analyses » et le retour du navigateur laissent l'adresse et la vue (toast), fermer la page demande confirmation, la prise vue en liste « En cours » sans Supprimer ni Garder", async () => {
      await viderPrises(serveur);
      await accueil(chrome, serveur);
      // Le trajet de Marie : la bibliothèque, puis l'analyse. L'historique a ainsi une entrée avant celle de l'analyse.
      await chrome.cliquer("#retour");
      await attendre(() => chrome.visible("#vue-biblio"), 10_000, "la bibliothèque s'ouvre");
      await attendre(() => chrome.visible(`#liste .carte[data-id="${ANALYSE}"]`), 10_000, "la carte de l'analyse");
      await chrome.cliquer(`#liste .carte[data-id="${ANALYSE}"] .carte-titre`);
      await attendre(() => chrome.visible("#a-espace"), 15_000, "l'analyse se rouvre");
      await panneauPret(chrome);
      await lancerPrise(chrome);
      const n = await chrome.ev(`Enregistreur.etat().n`);
      const message = "Arrête l'enregistrement d'abord.";
      // 1. Le bouton « Analyses ».
      await chrome.ev(`document.querySelector("#toast").hidden = true`);
      await chrome.cliquer("#retour");
      await dormir(600);
      const clic = await chrome.ev(ETAT_PAGE);
      // 2. Le bouton retour du navigateur : l'adresse précédente (« / ») est remplacée par celle de l'analyse.
      await chrome.ev(`document.querySelector("#toast").hidden = true`);
      const retour = await chrome.ev(`new Promise((res) => { addEventListener("popstate", () => setTimeout(() => res(${ETAT_PAGE}), 400), { once: true }); history.back(); })`);
      // 3. Fermer ou recharger la page : le navigateur demande confirmation.
      const quitter = await chrome.ev(`(() => { const e = new Event("beforeunload", { cancelable: true }); window.dispatchEvent(e); return e.defaultPrevented; })()`);
      // 4. La liste montre la prise qui tourne, sans lui laisser de quoi la supprimer ou la garder.
      await ouvrirMesVideos(chrome, 1);
      const enCours = (await cartes(chrome))[0];
      // 5. La prise finie, « Analyses » marche de nouveau.
      await dormir(1200);
      const prise = await arreterEtRevoir(chrome, serveur, n);
      await fermerRevue(chrome);
      await chrome.cliquer("#retour");
      await attendre(() => chrome.visible("#vue-biblio"), 10_000, "« Analyses » marche de nouveau");
      const fini = await chrome.ev(ETAT_PAGE);
      const ok = clic.chemin === `/vsl/${ANALYSE}` && clic.analyse && !clic.biblio && clic.toast === message
        && retour.chemin === `/vsl/${ANALYSE}` && retour.analyse && !retour.biblio && retour.toast === message && quitter === true
        && enCours && enCours.n === n && enCours.badge === "En cours" && !enCours.actes.includes("supprimer") && !enCours.actes.includes("garder")
        && prise.etat === "a_decider" && fini.chemin === "/" && fini.biblio && !fini.analyse;
      return { ok, detail: `clic sur Analyses : ${JSON.stringify(clic)} ; touche retour : ${JSON.stringify(retour)} ; fermeture de la page empêchée ${quitter} ; carte pendant la prise : ${JSON.stringify(enCours && { badge: enCours.badge, actes: enCours.actes })} ; après l'arrêt : ${JSON.stringify(fini)}` };
    });

    await preuve("(n) prise sans signe de vie depuis 61 s : « Interrompue » au rechargement (avec Garder) ; sans aucune image : le message du serveur, ni Garder ni Lire", async () => {
      await viderPrises(serveur);
      const n1 = await ouvrirPrise(serveur, morceau);
      reculerVu(serveur, n1, 61);
      await accueil(chrome, serveur);
      await ouvrirMesVideos(chrome, 1);
      const a = (await cartes(chrome)).find((x) => x.n === n1);
      const surServeur = (await serveur.prises()).find((p) => p.n === n1);
      const n2 = await ouvrirPrise(serveur, morceau, { avecMorceau: false });
      reculerVu(serveur, n2, 61);
      await accueil(chrome, serveur);
      await ouvrirMesVideos(chrome, 2);
      const b = (await cartes(chrome)).find((x) => x.n === n2);
      const ok = !!a && a.badge === "Interrompue" && a.erreur === "" && a.actes.includes("garder") && a.actes.includes("lire") && surServeur.etat === "interrompue"
        && !!b && b.badge === "Interrompue" && b.erreur === "Aucune image reçue : supprime-la." && !b.actes.includes("garder") && !b.actes.includes("lire") && b.actes.includes("supprimer");
      return { ok, detail: `avec une image : ${JSON.stringify(a && { badge: a.badge, erreur: a.erreur, actes: a.actes })}, serveur ${surServeur.etat} ; sans image : ${JSON.stringify(b && { badge: b.badge, erreur: b.erreur, actes: b.actes })}` };
    });

    await preuve("(o) bibliothèque : le 1er clic « Supprimer » d'une analyse avec 2 vidéos dit « Supprimer aussi 2 vidéos (… min) ? », sans vidéo « Confirmer ? »", async () => {
      await viderPrises(serveur);
      await fabriquerPrise(serveur, morceau);
      await fabriquerPrise(serveur, morceau, { garder: true });
      const sans = path.join(serveur.data, "sans-video");
      fs.mkdirSync(sans, { recursive: true });
      fs.writeFileSync(path.join(sans, "meta.json"), JSON.stringify({ id: "sans-video", url: "https://example.org/vide", titre: "Analyse sans vidéo", etape: "pret", detail: "", cree: "2026-11-20T10:00:00", duree: 10, auteur: "Essai" }));
      try {
        await chrome.aller(`${serveur.url}/`, "#liste .carte");
        await attendre(() => chrome.ev(`document.querySelectorAll("#liste .carte").length === 2`), 10_000, "les deux analyses sont listées");
        const bouton1 = (id) => `#liste .carte[data-id="${id}"] .carte-suppr`;
        const lire = (id) => chrome.ev(`(() => { const b = document.querySelector(${JSON.stringify(bouton1(id))}), c = b.closest(".carte"), rb = b.getBoundingClientRect(), rc = c.getBoundingClientRect();
          return { texte: b.textContent, confirmer: b.classList.contains("confirmer"), dedans: rb.left >= rc.left && rb.right <= rc.right && rb.height < 60 }; })()`);
        await chrome.cliquer(bouton1(ANALYSE));
        const avec = await lire(ANALYSE);
        await chrome.cliquer(bouton1("sans-video"));
        const sansVideo = await lire("sans-video");
        const encore = await chrome.ev(`document.querySelectorAll("#liste .carte").length`);
        const ok = /^Supprimer aussi (\d+ commentaires? et )?2 vidéos \(\d+ min\) \?$/.test(avec.texte) && avec.confirmer && avec.dedans && sansVideo.texte === "Confirmer ?" && sansVideo.confirmer && encore === 2;
        return { ok, detail: `avec 2 vidéos : ${JSON.stringify(avec)} ; sans vidéo : ${JSON.stringify(sansVideo)} ; analyses encore listées ${encore}` };
      } finally { fs.rmSync(sans, { recursive: true, force: true }); }
    });

    await preuve("(p) Supprimer en deux clics retire la carte et le dossier de la prise ; le bouton redevient « Supprimer » après 3 s ; un refus du serveur (409) s'affiche en toast", async () => {
      await viderPrises(serveur);
      const n1 = await fabriquerPrise(serveur, morceau);
      const n2 = await fabriquerPrise(serveur, morceau);
      await accueil(chrome, serveur);
      await ouvrirMesVideos(chrome, 2);
      const texte = (n) => chrome.texte(bouton(n, "supprimer"));
      const nombre = () => chrome.ev(`document.querySelectorAll("#liste-videos .mv-carte").length`);
      // 1. Un seul clic ne supprime rien, et le bouton se remet tout seul après 3 s.
      await chrome.cliquer(bouton(n1, "supprimer"));
      const premier = (await texte(n1)).trim();
      const cartesApres1 = await nombre();
      await attendre(async () => (await texte(n1)).trim() === "Supprimer", 6000, "le bouton redevient « Supprimer » après 3 s");
      // 2. Le serveur refuse (409, un rangement tourne) : le message en toast, la carte reste, le bouton redevient utilisable.
      await chrome.ev(`(() => { window.__vrai = window.fetch.bind(window);
        window.fetch = (u, o) => (o && o.method === "DELETE" && String(u).includes("/videos/")) ? Promise.resolve(new Response(JSON.stringify({ erreur: "Le rangement tourne déjà : attends sa fin." }),
          { status: 409, headers: { "Content-Type": "application/json" } })) : window.__vrai(u, o); })()`);
      await chrome.cliquer(bouton(n1, "supprimer"));
      await dormir(800);    // un second clic avant 700 ms est un double clic de la main : ignoré
      await chrome.cliquer(bouton(n1, "supprimer"));
      await attendre(async () => (await chrome.texte("#toast")).includes("Le rangement tourne déjà"), 5000, "le toast du refus");
      const toast409 = (await chrome.texte("#toast")).trim();
      const cartesApres409 = await nombre();
      const boutonApres409 = (await texte(n1)).trim();
      await chrome.ev(`window.fetch = window.__vrai`);
      // 3. Deux clics : la carte et le dossier de la prise disparaissent, l'autre prise reste.
      await chrome.cliquer(bouton(n1, "supprimer"));
      await dormir(800);
      await chrome.cliquer(bouton(n1, "supprimer"));
      await attendre(async () => (await nombre()) === 1, 8000, "la carte disparaît");
      const pastille = (await chrome.texte("#n-videos")).trim();
      const surServeur = (await serveur.prises()).map((p) => p.n);
      const dossier1 = fs.existsSync(serveur.dossierPrise(n1)), dossier2 = fs.existsSync(serveur.dossierPrise(n2));
      const ok = premier === "Confirmer ?" && cartesApres1 === 2 && toast409 === "Le rangement tourne déjà : attends sa fin." && cartesApres409 === 2 && boutonApres409 === "Supprimer"
        && pastille === "1" && surServeur.join() === String(n2) && !dossier1 && dossier2;
      return { ok, detail: `1er clic « ${premier} » (${cartesApres1} cartes), refus 409 : toast « ${toast409} », ${cartesApres409} cartes, bouton « ${boutonApres409} » ; après deux clics : pastille ${pastille}, prises du serveur [${surServeur}], dossier ${n1} ${dossier1 ? "présent" : "effacé"}, dossier ${n2} ${dossier2 ? "présent" : "effacé"}` };
    });

    const enCours = (await serveur.prises()).filter((p) => p.etat === "enregistrement");
    await preuve("(fin) aucune prise ne reste « en cours » côté serveur", async () => ({ ok: enCours.length === 0, detail: `${enCours.length} prise(s) en cours` }));
    if (chrome.erreursJs.length) console.log(`Erreurs JS vues dans la page (${chrome.erreursJs.length}) :\n  - ${[...new Set(chrome.erreursJs)].slice(0, 8).join("\n  - ")}`);
  } finally {
    if (chromeSansAppareils) await chromeSansAppareils.fermer();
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
