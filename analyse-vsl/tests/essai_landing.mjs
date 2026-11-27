// Essai de la landing annotable dans un vrai Chrome sans fenêtre : capture, onglet, surlignage à la souris, stylo, note,
// PDF, refus de refaire une capture annotée. Serveur et données jetables (jamais le port 8777 ni le vrai data/), tout
// est arrêté et effacé à la fin.
//
//     node tests/essai_landing.mjs [--url https://une-page] [--images dossier]
import { spawn } from "node:child_process";
import fs from "node:fs";
import http from "node:http";
import net from "node:net";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const AV = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const ID = "essai-landing";
const option = (n) => { const i = process.argv.indexOf(n); return i > 0 ? process.argv[i + 1] : null; };
const IMAGES = option("--images");
const dormir = (ms) => new Promise((r) => setTimeout(r, ms));
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "essai-landing-"));
const enfants = [];
let rates = 0;

async function finir(code) {
  for (const e of enfants) e.kill("SIGKILL");
  await dormir(400);
  fs.rmSync(tmp, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 });
  process.exit(code);
}
setTimeout(() => { console.log("KO  l'essai dépasse 4 min"); finir(1); }, 240_000);
function verifier(nom, ok, detail = "") { if (!ok) rates++; console.log(`${ok ? "ok " : "KO "} ${nom}${ok && !detail ? "" : "  " + detail}`); }
async function attendre(f, ms, quoi) {
  for (const fin = Date.now() + ms; Date.now() < fin; await dormir(200)) { const v = await f(); if (v) return v; }
  throw new Error("trop long : " + quoi);
}
const portLibre = () => new Promise((r) => { const s = net.createServer(); s.listen(0, "127.0.0.1", () => { const p = s.address().port; s.close(() => r(p)); }); });

// Une page de vente d'essai : barre du bas, cookies, offre cachée jusqu'au pitch, FAQ repliée, deux colonnes, fond sombre.
const PAGE = `<!doctype html><meta charset="utf-8"><title>Page d'essai</title><style>body{margin:0;font:20px/1.5 Arial}section{padding:60px 200px}
.esconder{display:none}.barre{position:fixed;bottom:0;left:0;right:0;background:#222;color:#fff;padding:20px}
#cookie-box{position:fixed;bottom:100px;right:20px;background:#eee;padding:20px}.col{display:grid;grid-template-columns:1fr 1fr;gap:40px}</style>
<section><h1>Le titre de la page</h1><p>Une <b>première</b> phrase qui tient sur une ligne.</p></section>
<section class="col"><p>${"Colonne de gauche. ".repeat(20)}</p><p>${"Colonne de droite. ".repeat(20)}</p></section>
<section style="background:#111;color:#fff"><h2>Section sombre</h2><p>${"Texte clair sur fond sombre. ".repeat(80)}</p></section>
<section class="esconder"><h2>Offre cachée</h2></section><section><details><summary>Question</summary>Réponse repliée</details></section>
<section style="height:1500px"></section><section><p>Dernière phrase.</p></section>
<div class="barre">Les portes ferment</div><div id="cookie-box">On utilise des cookies</div>`;

async function principal() {
  const site = http.createServer((_, r) => { r.setHeader("Content-Type", "text/html"); r.end(PAGE); });
  const portSite = await new Promise((r) => site.listen(0, "127.0.0.1", () => r(site.address().port)));
  const essai = !option("--url");
  const url = option("--url") || `http://127.0.0.1:${portSite}/`;
  const data = path.join(tmp, "data"), d = path.join(data, ID);
  fs.mkdirSync(d, { recursive: true });
  fs.writeFileSync(path.join(d, "meta.json"), JSON.stringify({ id: ID, url, titre: "Analyse d'essai", etape: "pret", detail: "", cree: "2026-11-25T10:00:00", duree: 20, auteur: "" }));
  fs.writeFileSync(path.join(d, "transcript.json"), JSON.stringify({ langue: "en", langue_traduction: "fr", paragraphes: [{ id: "p1", debut: 0, fin: 5, texte: "Hello there.", traduction: "Salut.", segments: [] }] }));
  const port = await portLibre(), base = `http://127.0.0.1:${port}`;
  enfants.push(spawn("python3", [path.join(AV, "tests", "serveur_essai.py"), String(port), data], { stdio: "ignore" }));
  await attendre(async () => (await fetch(base + "/api/disque").catch(() => null))?.ok, 20_000, "le serveur");
  const api = async (chemin, o) => { const r = await fetch(`${base}/api/analyses/${ID}${chemin}`, o); return { code: r.status, ...(await r.json()) }; };
  const poster = () => api("/landing", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });

  // ---------------------------------------------------------------- la capture
  verifier("la capture part", (await poster()).code === 200);
  verifier("une deuxième capture est refusée", (await poster()).code === 409);
  const meta = await attendre(async () => { const m = (await api("")).meta.landing; return m.etape !== "capture" && m; }, 170_000, "la capture");
  verifier("la capture est prête", meta.etape === "pret", JSON.stringify(meta));
  const { landing } = await api("");
  const tout = landing.textes.map((t) => t.texte).join(" ");
  if (essai) {
    for (const [nom, mot, la] of [["l'offre cachée est montrée", "Offre cachée", true], ["la FAQ est dépliée", "Réponse repliée", true],
      ["le bandeau de cookies est retiré", "cookies", false], ["la barre du bas est gardée", "Les portes ferment", true]]) verifier(nom, tout.includes(mot) === la);
    const barre = landing.textes.find((t) => t.texte.includes("portes")), fin = landing.textes.find((t) => t.texte.includes("Dernière"));
    verifier("la barre du bas passe à la fin", barre.page === landing.pages.length - 1 && (fin.page < barre.page || fin.y < barre.y));
    verifier("un mot en gras reste dans sa ligne", landing.textes.some((t) => t.texte === "Une première phrase qui tient sur une ligne."));
  }
  verifier("aucune ligne de texte n'est coupée entre deux pages", landing.textes.every((t) => t.y > -8 && t.y + t.h < landing.pages[t.page].h + 8));

  // ---------------------------------------------------------------- dans l'app
  const profil = path.join(tmp, "profil");
  enfants.push(spawn(CHROME, ["--headless=new", "--remote-debugging-port=0", `--user-data-dir=${profil}`, "--no-first-run", "--deny-permission-prompts", "--mute-audio", "about:blank"], { stdio: "ignore" }));
  const pc = await attendre(() => { try { return fs.readFileSync(path.join(profil, "DevToolsActivePort"), "utf8").split("\n")[0]; } catch { return null; } }, 20_000, "Chrome");
  const cible = await attendre(async () => (await (await fetch(`http://127.0.0.1:${pc}/json/list`)).json()).find((t) => t.type === "page"), 10_000, "une page");
  const ws = new WebSocket(cible.webSocketDebuggerUrl);
  await new Promise((r) => (ws.onopen = r));
  let n = 0; const attentes = new Map(), erreurs = [];
  ws.onmessage = (m) => { const x = JSON.parse(m.data); if (x.id) { attentes.get(x.id)?.(x); attentes.delete(x.id); } else if (x.method === "Runtime.exceptionThrown") erreurs.push(x.params.exceptionDetails.exception?.description || x.params.exceptionDetails.text); };
  const cdp = (method, params = {}) => new Promise((res, rej) => { const id = ++n; attentes.set(id, (x) => (x.error ? rej(new Error(x.error.message)) : res(x.result))); ws.send(JSON.stringify({ id, method, params })); });
  const ev = async (e) => { const r = await cdp("Runtime.evaluate", { expression: e, awaitPromise: true, returnByValue: true }); if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description); return r.result.value; };
  const souris = (type, x, y) => cdp("Input.dispatchMouseEvent", { type, x, y, button: type === "mouseMoved" ? "none" : "left", buttons: type === "mouseReleased" ? 0 : 1, clickCount: 1 });
  const glisser = async (a, b) => {
    await souris("mousePressed", ...a);
    for (let i = 1; i <= 8; i++) await cdp("Input.dispatchMouseEvent", { type: "mouseMoved", x: a[0] + (b[0] - a[0]) * i / 8, y: a[1] + (b[1] - a[1]) * i / 8, button: "left", buttons: 1 });
    await souris("mouseReleased", ...b);
    await dormir(250);
  };
  const photo = async (nom) => { if (!IMAGES) return; fs.mkdirSync(IMAGES, { recursive: true }); fs.writeFileSync(path.join(IMAGES, nom + ".png"), Buffer.from((await cdp("Page.captureScreenshot", { format: "png" })).data, "base64")); };
  const boite = (sel) => ev(`(() => { const r = document.querySelector(${JSON.stringify(sel)}).getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom]; })()`);
  const outil = (o) => ev(`document.querySelector('[data-outil="${o}"].outil').click()`);
  const notes = async () => { await dormir(900); return api("/notes"); };
  await cdp("Runtime.enable"); await cdp("Page.enable");
  await cdp("Emulation.setDeviceMetricsOverride", { width: 1500, height: 950, deviceScaleFactor: 1, mobile: false });
  await cdp("Page.navigate", { url: `${base}/vsl/${ID}` });
  await attendre(() => ev(`!!document.querySelector(".texte-landing")`), 15_000, "les pages de la landing");
  verifier("le transcript s'ouvre d'abord", await ev(`!document.querySelector("#pages-transcript").classList.contains("masque")`));
  await ev(`document.querySelector('#choix-doc [data-doc="landing"]').click()`);
  await dormir(700);
  verifier("toutes les pages sont là", await ev(`document.querySelectorAll(".page-landing").length`) === landing.pages.length);
  verifier("les images se chargent", await ev(`[...document.querySelectorAll(".landing-image")].every((i) => i.complete && i.naturalWidth > 500)`));
  verifier("le texte invisible a la largeur du texte de l'image", await ev(`(() => { const k = document.querySelector(".landing-image").getBoundingClientRect().width / 1280; const L = ${JSON.stringify(landing.textes.map((t) => t.l))}; return [...document.querySelectorAll(".texte-landing")].every((e) => Math.abs(e.getBoundingClientRect().width - L[+e.dataset.p.slice(2)] * k) < 3); })()`));
  await photo("1-landing");

  // surligner à la souris : deux lignes du premier titre ou paragraphe
  const i0 = landing.textes.findIndex((t) => t.page === 0 && t.texte.split(" ").length >= 5);
  const [x1, y1, x2, y2] = await boite(`[data-p="lt${i0}"]`);
  await outil("surligner");
  await glisser([x1 + 2, (y1 + y2) / 2], [x2 - 2, (y1 + y2) / 2]);
  let no = await notes();
  const s0 = no.surlignages[0];
  verifier("surligner une ligne à la souris", no.surlignages.length === 1 && s0.cellule === `lt${i0}:o`, JSON.stringify(no.surlignages));
  verifier("la ligne est prise en entier", s0 && landing.textes[i0].texte.length - (s0.fin - s0.debut) <= 2, s0 && `${s0.debut}-${s0.fin} / ${landing.textes[i0].texte.length}`);
  await ev(`document.querySelector('#options-outil [data-style="barre"]').click()`);
  const i1 = landing.textes.findIndex((t, i) => i > i0 && t.page === 0 && t.texte.split(" ").length >= 3 && t.y > landing.textes[i0].y + 20);
  const b1 = await boite(`[data-p="lt${i1}"]`);
  await glisser([b1[0] + 2, (b1[1] + b1[3]) / 2], [b1[2] - 2, (b1[1] + b1[3]) / 2]);
  no = await notes();
  verifier("barrer (raturer) du texte", no.surlignages.some((s) => s.style === "barre" && s.cellule === `lt${i1}:o`));
  await ev(`document.querySelector('#options-outil [data-style="surligne"]')?.click()`);

  await outil("stylo");
  const img = await boite(".landing-image");
  await glisser([img[0] + 60, img[1] + 260], [img[0] + 200, img[1] + 300]);
  await outil("forme");
  await glisser([img[0] + 250, img[1] + 260], [img[0] + 380, img[1] + 340]);
  await outil("note");
  await souris("mousePressed", img[0] + 30, img[1] + 200); await souris("mouseReleased", img[0] + 30, img[1] + 200);
  await dormir(200);
  await cdp("Input.insertText", { text: "Ma note sur la landing" });
  await ev(`document.querySelector("#popover [data-ok]").click()`);
  await outil("texte");
  await souris("mousePressed", img[0] + 400, img[1] + 200); await souris("mouseReleased", img[0] + 400, img[1] + 200);
  await dormir(200);
  await cdp("Input.insertText", { text: "Texte libre" });
  await outil("selection");
  await ev(`document.activeElement.blur()`);
  no = await notes();
  const types = no.objets.map((o) => o.type).sort().join();
  verifier("stylo, forme, note et texte posés", types === "forme,note,texte,trait", types);
  verifier("ils sont accrochés à la landing", no.objets.every((o) => /^l[pt]\d+$/.test(o.ancre)), no.objets.map((o) => o.ancre).join());
  await ev(`document.querySelector('.onglet[data-onglet="notes"]').click()`);
  await photo("2-annotee");
  verifier("la liste « Notes du texte » dit « Landing 1 »", (await ev(`document.querySelector("#liste-notes").innerText`)).includes("Landing 1"));

  // aller et retour, rechargement
  const avant = await ev(`[...document.querySelectorAll("#pages-landing .obj, #pages-landing .calque-dessin path, #pages-landing .calque-dessin g")].map((e) => Math.round(e.getBoundingClientRect().top - e.closest(".page").getBoundingClientRect().top)).join()`);
  await ev(`document.querySelector('#choix-doc [data-doc="transcript"]').click()`);
  verifier("le transcript revient", await ev(`document.querySelector(".page:not(.page-landing)").getBoundingClientRect().height > 300 && getComputedStyle(document.querySelector("#pages-landing")).visibility === "hidden"`));
  await photo("3-transcript");
  await ev("window.avantRechargement = true");
  await cdp("Page.reload");
  await attendre(() => ev(`!window.avantRechargement && !!document.querySelector(".texte-landing mark.surl")`).catch(() => false), 15_000, "le rechargement");
  await ev(`document.querySelector('.onglet[data-onglet="notes"]').click(); document.querySelector("#liste-notes .citation").click()`);
  await dormir(700);
  verifier("cliquer une note ouvre la landing au bon endroit", await ev(`!document.querySelector("#pages-landing").classList.contains("masque") && (() => { const r = document.querySelector("mark.surl").getBoundingClientRect(); return r.top > 0 && r.bottom < innerHeight; })()`));
  await ev(`document.querySelector("#visionneuse").scrollTop = 0`);
  const apres = await ev(`[...document.querySelectorAll("#pages-landing .obj, #pages-landing .calque-dessin path, #pages-landing .calque-dessin g")].map((e) => Math.round(e.getBoundingClientRect().top - e.closest(".page").getBoundingClientRect().top)).join()`);
  verifier("les annotations n'ont pas bougé", avant === apres, `${avant} / ${apres}`);
  verifier("« Refaire la capture » disparaît", await ev(`document.querySelector("#landing-refaire").hidden`));
  verifier("le serveur refuse aussi de la refaire", (await poster()).code === 409);

  // ---------------------------------------------------------------- les PDF
  for (const [nom, fichier] of [["fiche", "fiche.pdf"], ["landing", "landing.pdf"]]) {
    const r = await fetch(`${base}/api/analyses/${ID}/${fichier}`);
    const pdf = Buffer.from(await r.arrayBuffer());
    const pages = (pdf.toString("latin1").match(/\/Type\s*\/Page\b(?!s)/g) || []).length;
    verifier(`PDF ${nom}`, r.ok && pdf.subarray(0, 4).toString() === "%PDF" && (nom === "fiche" ? pages >= 2 : pages === landing.pages.length), `${pages} pages, ${(pdf.length / 1e6).toFixed(1)} Mo`);
    if (IMAGES) fs.writeFileSync(path.join(IMAGES, fichier), pdf);
  }
  verifier("aucune erreur JavaScript", erreurs.length === 0, erreurs.join(" | "));
  console.log(rates ? `${rates} raté(s)` : "Tout est bon");
}
principal().then(() => finir(rates ? 1 : 0), (e) => { console.log("KO  " + e.stack); finir(1); });
