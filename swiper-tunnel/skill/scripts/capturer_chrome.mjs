// Photographie une page entière avec Chrome sans fenêtre, et relève chaque ligne de texte dans l'ordre de lecture.
// Lancé par capturer_page.py (qui range le résultat dans ton OS) ; à la main :
//
//     node capturer_chrome.mjs <url> <dossier>
//
// Écrit <dossier>/1.jpg, 2.jpg… (la page coupée en tranches, sans couper une ligne de texte) et <dossier>/page.json :
//     { url, titre, largeur, tronquee, pages: [{ h }], textes: [{ page, x, y, l, h, texte }] }
// Les mesures sont en pixels de la page web (largeur 1280), l'origine de chaque texte est le haut de SON image.
// Aucune dépendance : node 22 ou plus et Google Chrome suffisent.
import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

// Chrome est dans /Applications, ou dans ~/Applications quand le Mac n'a pas laissé l'installer pour tous
// (SWIPER_TUNNEL_APPLICATIONS, des dossiers séparés par « : », ne sert qu'aux essais).
const CHROME_RELATIF = "Google Chrome.app/Contents/MacOS/Google Chrome";
const APPLICATIONS = (process.env.SWIPER_TUNNEL_APPLICATIONS || `/Applications:${path.join(os.homedir(), "Applications")}`).split(":");
const CHROME = process.env.CHROME
  || APPLICATIONS.map((d) => path.join(d, CHROME_RELATIF)).find((p) => fs.existsSync(p))
  || path.join(APPLICATIONS[0], CHROME_RELATIF);   // introuvable : le message d'erreur de plus bas le dit
const LARGEUR = 1280, HAUTEUR = 900, NETTETE = 1.5;
const HAUTEUR_PAGE = 1815;      // la hauteur d'une tranche, en pixels de la page web
const MAX_PAGES = 60;
const DELAI_TOTAL = 150_000;    // tout compris : après, Chrome est tué
const AGENT = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/141.0.0.0 Safari/537.36";

const [url, dossier] = process.argv.slice(2);
if (!/^https?:\/\//.test(url || "") || !dossier) { console.error("Usage : node capturer_chrome.mjs <url> <dossier>"); process.exit(2); }

const dormir = (ms) => new Promise((r) => setTimeout(r, ms));
const profil = fs.mkdtempSync(path.join(os.tmpdir(), "chrome-tunnel-"));
const chrome = spawn(CHROME, ["--headless=new", "--remote-debugging-port=0", `--user-data-dir=${profil}`, "--no-first-run",
  "--no-default-browser-check", "--hide-scrollbars", "--mute-audio", "--deny-permission-prompts", `--user-agent=${AGENT}`,
  `--window-size=${LARGEUR},${HAUTEUR}`, "about:blank"], { stdio: "ignore" });

async function finir(code, message) {
  if (message) console.error(message);
  chrome.kill("SIGKILL");
  await Promise.race([new Promise((r) => (chrome.exitCode !== null || chrome.signalCode ? r() : chrome.once("exit", r))), dormir(3000)]);
  try { fs.rmSync(profil, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 }); } catch { /* le système videra son dossier temporaire */ }
  process.exit(code);
}
setTimeout(() => finir(1, "la page met trop longtemps à se charger (2 min 30)"), DELAI_TOTAL);
for (const s of ["SIGTERM", "SIGINT"]) process.on(s, () => finir(1, "capture arrêtée"));
chrome.once("error", () => finir(1, "Google Chrome est introuvable : il sert à capturer la page"));

// ---------------------------------------------------------------- ce qui s'exécute dans la page

// Avant la photo : montrer ce que la page garde caché (offre révélée au pitch, FAQ repliée), enlever ce qui la couvre.
function preparer() {
  const selecteurs = new Set([".esconder"]);
  for (const s of document.scripts) {
    for (const m of s.textContent.matchAll(/displayHiddenElements\([^[)]*\[([^\]]+)\]/g)) {
      for (const q of m[1].matchAll(/["'`]([^"'`]+)["'`]/g)) selecteurs.add(q[1]);
    }
  }
  for (const s of selecteurs) {
    try { document.querySelectorAll(s).forEach((e) => { if (getComputedStyle(e).display === "none") e.style.setProperty("display", "block", "important"); }); } catch { /* sélecteur illisible */ }
  }
  document.querySelectorAll("details").forEach((d) => { d.open = true; });
  document.querySelectorAll("img[loading=lazy]").forEach((i) => { i.loading = "eager"; });
  const style = document.createElement("style");
  style.textContent = "*,*::before,*::after{animation-duration:0s!important;animation-delay:0s!important;transition-duration:0s!important;transition-delay:0s!important;scroll-behavior:auto!important}";
  document.head.appendChild(style);
}

async function derouler() {
  const pause = (ms) => new Promise((r) => setTimeout(r, ms));
  const debut = Date.now();
  for (let y = 0; y < document.documentElement.scrollHeight && Date.now() - debut < 40_000; y += 650) {
    window.scrollTo(0, y);
    await pause(180);
  }
  window.scrollTo(0, 0);
  const images = [...document.images].filter((i) => !i.complete);
  await Promise.race([Promise.all(images.map((i) => new Promise((r) => { i.onload = i.onerror = r; }))), pause(8000)]);
  await pause(800);
}

// Les bandeaux de cookies, bulles de discussion et fenêtres qui s'ouvrent par-dessus la page.
function degager() {
  const aire = innerWidth * innerHeight, barres = [];
  for (const e of document.querySelectorAll("body *")) {
    if (getComputedStyle(e).position !== "fixed") continue;
    const r = e.getBoundingClientRect();
    const nom = `${e.id} ${typeof e.className === "string" ? e.className : ""} ${e.getAttribute("aria-label") || ""}`;
    if (r.width * r.height > aire * 0.35 || /cookie|consent|gdpr|onetrust|didomi|axeptio|intercom|crisp|drift|tawk|messenger|chat-?widget/i.test(nom)) {
      e.style.setProperty("display", "none", "important");
    } else if (r.width > innerWidth * 0.5 && r.top > innerHeight * 0.5 && r.height > 0) {
      barres.push(e);   // une barre collée en bas de l'écran couvrirait la page : elle passe tout à la fin
    }
  }
  for (const e of barres) {
    const fin = document.documentElement.scrollHeight;
    for (const [k, v] of [["position", "absolute"], ["bottom", "auto"], ["top", `${fin}px`]]) e.style.setProperty(k, v, "important");
    const ecart = fin - (e.getBoundingClientRect().top + scrollY);   // un parent positionné décale l'origine
    if (Math.abs(ecart) > 1) e.style.setProperty("top", `${fin + ecart}px`, "important");
  }
  document.documentElement.style.setProperty("overflow", "visible", "important");
  document.body.style.setProperty("overflow", "visible", "important");
}

// Chaque ligne de texte visible : sa place et ses mots, dans l'ordre du document (l'ordre de lecture).
function releverTextes(largeur) {
  const lignes = [], cadres = [];
  const vus = new Map();
  const infos = (el) => {
    if (vus.has(el)) return vus.get(el);
    let ok = !["SCRIPT", "STYLE", "NOSCRIPT", "TEMPLATE", "OPTION", "TEXTAREA"].includes(el.tagName)
      && el.checkVisibility({ opacityProperty: true, visibilityProperty: true, contentVisibilityAuto: true });
    let bloc = el;
    while (bloc.parentElement && getComputedStyle(bloc).display.startsWith("inline") && bloc !== document.body) bloc = bloc.parentElement;
    const coupe = { g: 0, h: 0, d: largeur, b: document.documentElement.scrollHeight };
    for (let a = el; ok && a && a !== document.body && a !== document.documentElement; a = a.parentElement) {
      const s = getComputedStyle(a);
      if (s.overflowX === "visible" && s.overflowY === "visible") continue;
      const r = a.getBoundingClientRect();
      if (s.overflowX !== "visible") { coupe.g = Math.max(coupe.g, r.left); coupe.d = Math.min(coupe.d, r.right); }
      if (s.overflowY !== "visible") { coupe.h = Math.max(coupe.h, r.top); coupe.b = Math.min(coupe.b, r.bottom); }
    }
    const v = { ok, bloc, coupe };
    vus.set(el, v);
    return v;
  };
  const marcheur = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  const plage = document.createRange();
  let courante = null;
  for (let n = marcheur.nextNode(); n; n = marcheur.nextNode()) {
    if (!n.data.trim() || !n.parentElement) continue;
    const { ok, bloc, coupe } = infos(n.parentElement);
    if (!ok) continue;
    for (const m of n.data.matchAll(/\S+/g)) {
      plage.setStart(n, m.index);
      plage.setEnd(n, m.index + m[0].length);
      const r = plage.getClientRects()[0];
      if (!r || r.width < 1 || r.height < 4) continue;
      const cx = r.left + r.width / 2, cy = r.top + r.height / 2;
      if (cx < coupe.g || cx > coupe.d || cy < coupe.h || cy > coupe.b) continue;
      const suite = courante && courante.bloc === bloc && Math.abs(cy - courante.cy) < Math.min(r.height, courante.h) * 0.5
        && r.left > courante.x + courante.l - 3 && r.left - (courante.x + courante.l) < r.height * 1.5;
      if (suite) {
        const colle = m.index === 0 && !/^\s/.test(n.data) && r.left - (courante.x + courante.l) < 1;
        courante.texte += (colle ? "" : " ") + m[0];
        const haut = Math.min(courante.y, r.top);
        courante.h = Math.max(courante.y + courante.h, r.bottom) - haut;
        courante.y = haut;
        courante.l = r.right - courante.x;
      } else {
        courante = { bloc, cy, x: r.left, y: r.top, l: r.width, h: r.height, texte: m[0] };
        lignes.push(courante);
      }
    }
  }
  for (const e of document.querySelectorAll("img, video, iframe, button, svg, canvas, input")) {
    const r = e.getBoundingClientRect();
    if (r.width > 8 && r.height > 8 && e.checkVisibility()) cadres.push([r.top, r.bottom]);
  }
  return {
    titre: document.title, hauteur: Math.ceil(Math.max(document.documentElement.scrollHeight, document.body.scrollHeight)),
    textes: lignes.map(({ x, y, l, h, texte }) => ({ x, y, l, h, texte })), cadres,
  };
}

// ---------------------------------------------------------------- découpe en pages

// Coupe le plus bas possible, sans couper une ligne de texte ni (si ça se peut) une image ou un bouton.
export function decouper(hauteur, textes, cadres, max = HAUTEUR_PAGE) {
  const coupes = [0];
  while (hauteur - coupes.at(-1) > max && coupes.length < MAX_PAGES) {
    const haut = coupes.at(-1), bas = haut + max;
    const proches = (l) => l.filter(([a, b]) => b > haut + max * 0.6 && a < bas);
    const t = proches(textes.map((x) => [x.y, x.y + x.h])), c = proches(cadres.filter(([a, b]) => b - a < max * 0.6));
    const libre = (y, l) => !l.some(([a, b]) => a < y - 0.5 && b > y + 0.5);
    const chercher = (mini, l) => { for (let y = bas; y > haut + max * mini; y -= 2) if (libre(y, l)) return y; return null; };
    coupes.push(Math.round(chercher(0.7, [...t, ...c]) ?? chercher(0.7, t) ?? bas));
  }
  const fin = Math.min(hauteur, coupes.at(-1) + max);
  return { coupes: [...coupes, fin], tronquee: fin < hauteur };
}

// ---------------------------------------------------------------- le pilotage de Chrome

async function principal() {
  let port = null;
  for (let i = 0; i < 100 && !port; i++) {
    try { port = fs.readFileSync(path.join(profil, "DevToolsActivePort"), "utf8").split("\n")[0].trim(); } catch { await dormir(150); }
  }
  if (!port) throw new Error("Chrome ne démarre pas");
  let cible = null;
  for (let i = 0; i < 40 && !cible; i++) {
    cible = (await (await fetch(`http://127.0.0.1:${port}/json/list`)).json()).find((t) => t.type === "page");
    if (!cible) await dormir(150);
  }
  const ws = new WebSocket(cible.webSocketDebuggerUrl);
  await new Promise((r, ko) => { ws.onopen = r; ws.onerror = () => ko(new Error("Chrome ne répond pas")); });
  let n = 0, chargee = null;
  const attentes = new Map();
  ws.onmessage = (m) => {
    const d = JSON.parse(m.data);
    if (d.id) { attentes.get(d.id)?.(d); attentes.delete(d.id); }
    else if (d.method === "Page.loadEventFired") chargee?.();
    else if (d.method === "Page.javascriptDialogOpening") ws.send(JSON.stringify({ id: ++n, method: "Page.handleJavaScriptDialog", params: { accept: false } }));
  };
  const cdp = (method, params = {}) => new Promise((res, rej) => {
    const id = ++n;
    attentes.set(id, (d) => (d.error ? rej(new Error(`${method} : ${d.error.message}`)) : res(d.result)));
    ws.send(JSON.stringify({ id, method, params }));
  });
  const dansLaPage = async (f, ...args) => {
    const r = await cdp("Runtime.evaluate", { expression: `(${f})(${args.map((a) => JSON.stringify(a)).join(",")})`, awaitPromise: true, returnByValue: true });
    if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description?.split("\n")[0] || "erreur dans la page");
    return r.result.value;
  };

  await cdp("Page.enable");
  await cdp("Emulation.setDeviceMetricsOverride", { width: LARGEUR, height: HAUTEUR, deviceScaleFactor: NETTETE, mobile: false });
  await cdp("Emulation.setEmulatedMedia", { features: [{ name: "prefers-reduced-motion", value: "reduce" }] });
  const chargement = new Promise((r) => { chargee = r; });
  const nav = await cdp("Page.navigate", { url });
  if (nav.errorText) throw new Error(`la page ne s'ouvre pas (${nav.errorText})`);
  await Promise.race([chargement, dormir(40_000)]);   // une page qui ne finit jamais de charger se capture quand même
  await cdp("Input.dispatchMouseEvent", { type: "mouseMoved", x: 300, y: 300 });   // réveille les scripts différés
  await dormir(2500);
  await dansLaPage(preparer);
  await dansLaPage(derouler);
  await dansLaPage(preparer);     // ce qui est arrivé pendant le défilement
  await dansLaPage(degager);
  await dormir(500);
  const { titre, hauteur, textes, cadres } = await dansLaPage(releverTextes, LARGEUR);
  const mots = textes.reduce((s, t) => s + t.texte.split(" ").length, 0);
  if (/just a moment|un instant|attention required|access denied/i.test(titre) && mots < 120) {
    throw new Error("le site bloque la capture automatique (contrôle anti-robot)");
  }

  const { coupes, tronquee } = decouper(hauteur, textes, cadres);
  fs.mkdirSync(dossier, { recursive: true });
  const pages = [];
  for (let i = 0; i + 1 < coupes.length; i++) {
    const h = coupes[i + 1] - coupes[i];
    const { data } = await cdp("Page.captureScreenshot", {
      format: "jpeg", quality: 82, captureBeyondViewport: true, clip: { x: 0, y: coupes[i], width: LARGEUR, height: h, scale: 1 },
    });
    fs.writeFileSync(path.join(dossier, `${i + 1}.jpg`), Buffer.from(data, "base64"));
    pages.push({ h });
    console.log(`PROGRES ${i + 1}/${coupes.length - 1}`);
  }
  const arrondi = (v) => Math.round(v * 10) / 10;
  const places = [];
  for (const t of textes) {
    const page = coupes.findLastIndex((y, i) => i + 1 < coupes.length && t.y + t.h / 2 >= y);
    if (page < 0 || t.y + t.h / 2 > coupes.at(-1)) continue;
    places.push({ page, x: arrondi(t.x), y: arrondi(t.y - coupes[page]), l: arrondi(t.l), h: arrondi(t.h), texte: t.texte });
  }
  fs.writeFileSync(path.join(dossier, "page.json"), JSON.stringify({ url, titre, largeur: LARGEUR, tronquee, pages, textes: places }));
}

principal().then(() => finir(0), (e) => finir(1, e.message));
