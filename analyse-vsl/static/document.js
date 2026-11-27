/* Le transcript mis en pages, comme un PDF, et ses annotations peintes dessus.
 *
 * Servi à deux endroits : l'app (où l'on annote) et la fiche PDF (où l'on imprime).
 * Les deux appellent le même code, donc une annotation tombe au même endroit dans les deux.
 *
 * Une annotation posée sur la page (trait, forme, texte, note) est accrochée au BLOC de
 * transcript le plus proche au-dessus d'elle, pas à un numéro de page : si la mise en page
 * bouge (traduction arrivée plus tard, titre plus long), le dessin suit son passage.
 */
(function () {
  const PAGE_L = 794, PAGE_H = 1123;          // A4 à 96 points par pouce
  const MARGE_BAS = 70;

  const COULEURS_SURL = {
    jaune: "rgba(255, 208, 40, .42)", vert: "rgba(80, 220, 120, .34)", bleu: "rgba(70, 160, 255, .30)",
    rose: "rgba(255, 105, 170, .30)", orange: "rgba(255, 150, 40, .36)",
  };
  const COULEURS_PLEINES = {
    jaune: "#f5c400", vert: "#2fb344", bleu: "#2b8aef", rose: "#ec4f94", orange: "#f08c00",
  };

  const echapper = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[c]);

  function tc(t) {
    t = Math.max(0, Math.floor(t || 0));
    const h = Math.floor(t / 3600), m = Math.floor((t % 3600) / 60), s = t % 60;
    const mm = String(m).padStart(2, "0"), ss = String(s).padStart(2, "0");
    return h ? `${h}:${mm}:${ss}` : `${mm}:${ss}`;
  }

  const langue = (code) => (code || "?").toUpperCase();

  /* ------------------------------------------------------------- mise en pages */

  function creerPage(index, meta, transcript) {
    const page = document.createElement("div");
    page.className = "page";
    page.dataset.page = index;
    const titre = meta.titre || "VSL";
    page.innerHTML = `
      <div class="page-tete"><span class="page-tete-titre">${echapper(titre)}</span><span class="page-num"></span></div>
      ${index === 0 ? `
        <div class="page-titre">
          <div class="page-sur">Transcript de VSL${meta.auteur ? " · " + echapper(meta.auteur) : ""}</div>
          <h1>${echapper(titre)}</h1>
          <div class="page-infos">${meta.duree ? "Durée " + tc(meta.duree) + " · " : ""}${echapper(meta.url || "")}</div>
        </div>` : ""}
      <div class="entetes-col"><span></span>
        <span>Original · ${langue(transcript.langue)}</span>
        <span>Traduction · ${transcript.langue_traduction ? langue(transcript.langue_traduction) : "—"}</span>
      </div>`;
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("class", "calque-dessin");
    svg.setAttribute("viewBox", `0 0 ${PAGE_L} ${PAGE_H}`);
    const objets = document.createElement("div");
    objets.className = "calque-objets";
    page.append(svg, objets);
    return page;
  }

  function creerLigne(p) {
    const ligne = document.createElement("div");
    ligne.className = "ligne";
    ligne.dataset.p = p.id;
    ligne.dataset.debut = p.debut;
    ligne.innerHTML = `<button class="tc" data-t="${p.debut}" title="Aller à ce moment de la vidéo">${tc(p.debut)}</button>
      <div class="cellule" data-c="${p.id}:o"></div><div class="cellule trad" data-c="${p.id}:t"></div>`;
    ligne.children[1].textContent = p.texte;
    ligne.children[2].textContent = p.traduction || "";
    return ligne;
  }

  /* Remplit les pages bloc par bloc ; un bloc qui déborde part sur la page suivante.
   * Les pages doivent être dans le document (même invisibles) pour être mesurées. */
  function construire({ transcript, meta, conteneur, envelopper }) {
    conteneur.innerHTML = "";
    const pages = [];
    const lignes = new Map();   // id du bloc -> { el, page }
    const ordre = [];            // ids des blocs dans l'ordre
    let page = null;

    const nouvellePage = () => {
      page = creerPage(pages.length, meta, transcript);
      conteneur.appendChild(envelopper ? envelopper(page) : page);
      pages.push(page);
      return page;
    };
    nouvellePage();
    for (const p of transcript.paragraphes) {
      let ligne = creerLigne(p);
      page.insertBefore(ligne, page.querySelector(".calque-dessin"));
      if (ligne.offsetTop + ligne.offsetHeight > PAGE_H - MARGE_BAS && page.querySelectorAll(".ligne").length > 1) {
        ligne.remove();
        nouvellePage();
        page.insertBefore(ligne, page.querySelector(".calque-dessin"));
      }
      lignes.set(p.id, { el: ligne, page: pages.length - 1, para: p });
      ordre.push(p.id);
    }
    pages.forEach((pg, i) => {
      pg.querySelector(".page-num").textContent = `${i + 1} / ${pages.length}`;
    });
    return { pages, lignes, ordre, conteneur };
  }

  /* ------------------------------------------------------------- la landing : des images, et leur texte par-dessus */

  // La place de l'image dans la page. HAUTEUR_PAGE de capturer_landing.mjs en dépend (1815 px de web = 1058 ici).
  const PLACE_LANDING = { x: 24, y: 44, l: 746 };

  // Un emoji en texte invisible fait planter l'export PDF de Chrome : à l'impression, le calque porte un signe de même
  // longueur (les positions des surlignages ne bougent pas). L'image, elle, montre le vrai emoji.
  const EMOJI = /[\p{Extended_Pictographic}\p{Regional_Indicator}\p{Emoji_Modifier}\uFE0F\u200D\u20E3]/gu;
  const sansEmoji = (texte) => texte.replace(EMOJI, (c) => "n".repeat(c.length));

  /* Ajoute les pages de la landing à la suite de celles du transcript, dans le même document : les mêmes outils, la
   * même numérotation. Chaque ligne de texte est un calque invisible posé sur l'image, qu'on sélectionne et surligne.
   * Les identifiants : « lp3 » = le haut de la page 3, « lt12 » = la ligne de texte 12. */
  function ajouterLanding(doc, { landing, meta, id, conteneur, envelopper, impression }) {
    const k = PLACE_LANDING.l / landing.largeur, total = landing.pages.length;
    const calques = [];
    landing.pages.forEach((p, i) => {
      const page = document.createElement("div");
      page.className = "page page-landing";
      page.dataset.page = doc.pages.length;
      page.innerHTML = `
        <div class="page-tete"><span class="page-tete-titre">Landing · ${echapper(meta.titre || landing.titre || "")}</span><span class="page-num">${i + 1} / ${total}</span></div>
        <div class="ligne ancre-landing" data-p="lp${i + 1}"></div>
        <img class="landing-image" alt="" draggable="false" src="/media/${id}/landing/${i + 1}.jpg" style="left:${PLACE_LANDING.x}px;top:${PLACE_LANDING.y}px;width:${PLACE_LANDING.l}px;height:${p.h * k}px">
        <div class="landing-textes"></div>`;
      const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
      svg.setAttribute("class", "calque-dessin");
      svg.setAttribute("viewBox", `0 0 ${PAGE_L} ${PAGE_H}`);
      const objets = document.createElement("div");
      objets.className = "calque-objets";
      page.append(svg, objets);
      conteneur.appendChild(envelopper ? envelopper(page) : page);
      calques.push(page.querySelector(".landing-textes"));
      doc.lignes.set(`lp${i + 1}`, { el: page.querySelector(".ancre-landing"), page: doc.pages.length, para: { id: `lp${i + 1}`, texte: "", traduction: "", landing: i + 1 } });
      doc.pages.push(page);
    });
    const premiere = doc.pages.length - total;
    const poses = landing.textes.map((t, i) => {
      const lid = `lt${i}`, el = document.createElement("div"), affiche = impression ? sansEmoji(t.texte) : t.texte;
      el.className = "texte-landing";
      el.dataset.p = lid;
      // Interligne plus grand que le texte : sans trou entre deux lignes, la sélection à la souris ne saute pas.
      el.style.cssText = `left:${PLACE_LANDING.x + t.x * k}px;top:${PLACE_LANDING.y + (t.y - t.h * 0.2) * k}px;font-size:${t.h * k * 0.82}px;line-height:${t.h * k * 1.4}px`;
      el.innerHTML = `<span class="cellule" data-c="${lid}:o"></span>`;
      el.firstChild.textContent = affiche;
      calques[t.page].appendChild(el);
      doc.lignes.set(lid, { el, page: premiere + t.page, para: { id: lid, texte: t.texte, affiche, traduction: "", landing: t.page + 1 } });
      return { lid, t, el };
    });
    // Le texte invisible prend exactement la largeur de celui de l'image (toutes les mesures, puis toutes les écritures).
    const largeurs = poses.map(({ el }) => el.offsetWidth);
    poses.forEach(({ t, el }, i) => { if (largeurs[i]) el.style.transform = `scaleX(${(t.l * k / largeurs[i]).toFixed(4)})`; });
    // L'ordre de lecture : le haut de chaque page, puis ses lignes.
    for (let i = 0; i < total; i++) {
      doc.ordre.push(`lp${i + 1}`);
      for (const { lid, t } of poses) if (t.page === i) doc.ordre.push(lid);
    }
  }

  /* ------------------------------------------------------------- surlignages */

  /* Numérote les notes dans l'ordre de lecture : même numéro dans l'app et la fiche. */
  function numeroter(doc, notes) {
    const rang = new Map(doc.ordre.map((id, i) => [id, i]));
    const items = [];
    const groupes = new Map();
    for (const s of notes.surlignages) {
      const [pid, col] = s.cellule.split(":");
      const g = s.groupe || s.id;
      const cle = [rang.get(pid) ?? 1e9, col === "o" ? 0 : 1, s.debut];
      if (!groupes.has(g) || comparer(cle, groupes.get(g).cle) < 0) groupes.set(g, { cle, s });
    }
    for (const [g, { cle, s }] of groupes) if ((s.note || "").trim()) items.push({ type: "surl", cle, cle_id: g });
    for (const o of notes.objets) {
      if (o.type === "note") items.push({ type: "note", cle: [rang.get(o.ancre) ?? 1e9, 2, o.dy || 0], cle_id: o.id });
    }
    items.sort((a, b) => comparer(a.cle, b.cle));
    const numeros = new Map();
    items.forEach((it, i) => numeros.set(it.cle_id, i + 1));
    return numeros;
  }
  function comparer(a, b) {
    for (let i = 0; i < a.length; i++) if (a[i] !== b[i]) return a[i] < b[i] ? -1 : 1;
    return 0;
  }

  function peindreCellule(el, texte, surls, numeros) {
    if (!surls.length) { el.textContent = texte; return; }
    const bornes = new Set([0, texte.length]);
    for (const s of surls) { bornes.add(Math.max(0, Math.min(texte.length, s.debut))); bornes.add(Math.max(0, Math.min(texte.length, s.fin))); }
    const b = [...bornes].sort((x, y) => x - y);
    // dernier morceau de chaque groupe : c'est lui qui porte le numéro de la note
    const dernier = new Map();
    for (const s of surls) {
      const g = s.groupe || s.id;
      if (!dernier.has(g) || s.fin > dernier.get(g)) dernier.set(g, s.fin);
    }
    let html = "";
    for (let i = 0; i < b.length - 1; i++) {
      const a = b[i], z = b[i + 1];
      if (a === z) continue;
      const morceau = echapper(texte.slice(a, z));
      const couvrants = surls.filter((s) => s.debut <= a && s.fin >= z);
      if (!couvrants.length) { html += morceau; continue; }
      const s = couvrants[couvrants.length - 1];
      const g = s.groupe || s.id;
      const n = numeros && dernier.get(g) === z && s.fin === z ? numeros.get(g) : null;
      const style = s.style || "surligne";
      const fond = style === "surligne" ? `background:${COULEURS_SURL[s.couleur] || COULEURS_SURL.jaune};` : "";
      const trait = style !== "surligne" ? `--trait:${COULEURS_PLEINES[s.couleur] || COULEURS_PLEINES.jaune};` : "";
      html += `<mark class="surl s-${style}${s.note ? " avec-note" : ""}" data-id="${s.id}" data-g="${echapper(g)}"${n ? ` data-n="${n}"` : ""} style="${fond}${trait}">${morceau}</mark>`;
    }
    el.innerHTML = html;
  }

  function peindreSurlignages(doc, notes, numeros) {
    const parCellule = new Map();
    for (const s of notes.surlignages) {
      if (!parCellule.has(s.cellule)) parCellule.set(s.cellule, []);
      parCellule.get(s.cellule).push(s);
    }
    for (const [id, { el, para }] of doc.lignes) {
      const [original, traduction] = el.querySelectorAll(".cellule");
      if (original) peindreCellule(original, para.affiche ?? para.texte, parCellule.get(id + ":o") || [], numeros);
      if (traduction) peindreCellule(traduction, para.traduction || "", parCellule.get(id + ":t") || [], numeros);
    }
  }

  /* ------------------------------------------------------------- objets posés sur la page */

  function ancrer(doc, indexPage, y) {
    const lignes = [...doc.pages[indexPage].querySelectorAll(".ligne, .texte-landing")];
    let choisie = lignes[0];   // sur la landing, l'ordre du document n'est pas toujours de haut en bas (colonnes)
    for (const l of lignes) if (l.offsetTop <= y && l.offsetTop >= choisie.offsetTop) choisie = l;
    return { ancre: choisie.dataset.p, base: choisie.offsetTop };
  }

  function position(doc, obj) {
    const l = doc.lignes.get(obj.ancre);
    if (!l) return null;
    return { page: l.page, base: l.el.offsetTop };
  }

  function cheminLisse(points, base) {
    if (!points.length) return "";
    const P = points.map(([x, y]) => [x, y + base]);
    if (P.length < 3) return `M${P[0][0]},${P[0][1]} ` + P.slice(1).map(([x, y]) => `L${x},${y}`).join(" ") + (P.length === 1 ? ` l0.01,0` : "");
    let d = `M${P[0][0]},${P[0][1]}`;
    for (let i = 1; i < P.length - 1; i++) {
      const mx = (P[i][0] + P[i + 1][0]) / 2, my = (P[i][1] + P[i + 1][1]) / 2;
      d += ` Q${P[i][0]},${P[i][1]} ${mx.toFixed(1)},${my.toFixed(1)}`;
    }
    const z = P[P.length - 1];
    return d + ` L${z[0]},${z[1]}`;
  }

  function svgForme(o, base) {
    const c = o.couleur || "#e03131", e = o.epaisseur || 3;
    const x1 = o.x1, y1 = o.y1 + base, x2 = o.x2, y2 = o.y2 + base;
    const attrs = `stroke="${c}" stroke-width="${e}" fill="none" stroke-linecap="round" stroke-linejoin="round"`;
    if (o.forme === "rect") {
      return `<rect x="${Math.min(x1, x2)}" y="${Math.min(y1, y2)}" width="${Math.abs(x2 - x1)}" height="${Math.abs(y2 - y1)}" rx="3" ${attrs}/>`;
    }
    if (o.forme === "ellipse") {
      return `<ellipse cx="${(x1 + x2) / 2}" cy="${(y1 + y2) / 2}" rx="${Math.abs(x2 - x1) / 2}" ry="${Math.abs(y2 - y1) / 2}" ${attrs}/>`;
    }
    // flèche : la pointe grandit avec l'épaisseur
    const ang = Math.atan2(y2 - y1, x2 - x1), L = 10 + e * 2.2;
    const a1 = [x2 - L * Math.cos(ang - 0.45), y2 - L * Math.sin(ang - 0.45)];
    const a2 = [x2 - L * Math.cos(ang + 0.45), y2 - L * Math.sin(ang + 0.45)];
    return `<path d="M${x1},${y1} L${x2},${y2} M${a1[0]},${a1[1]} L${x2},${y2} L${a2[0]},${a2[1]}" ${attrs}/>`;
  }

  function peindreObjets(doc, notes, numeros, options = {}) {
    for (const p of doc.pages) {
      p.querySelector(".calque-dessin").innerHTML = "";
      p.querySelector(".calque-objets").innerHTML = "";
    }
    for (const o of notes.objets) {
      const pos = position(doc, o);
      if (!pos) continue;
      const page = doc.pages[pos.page];
      const svg = page.querySelector(".calque-dessin");
      const calque = page.querySelector(".calque-objets");
      if (o.type === "trait") {
        const opacite = o.marqueur ? 0.38 : 1;
        svg.insertAdjacentHTML("beforeend",
          `<path data-id="${o.id}" d="${cheminLisse(o.points, pos.base)}" stroke="${o.couleur}" stroke-width="${o.epaisseur}" stroke-opacity="${opacite}" fill="none" stroke-linecap="${o.marqueur ? "butt" : "round"}" stroke-linejoin="round"${o.marqueur ? ' style="mix-blend-mode:multiply"' : ""}/>`);
      } else if (o.type === "forme") {
        svg.insertAdjacentHTML("beforeend", `<g data-id="${o.id}">${svgForme(o, pos.base)}</g>`);
      } else if (o.type === "texte") {
        const div = document.createElement("div");
        div.className = "obj obj-texte";
        div.dataset.id = o.id;
        div.style.left = o.x + "px";
        div.style.top = (o.dy + pos.base) + "px";
        div.style.color = o.couleur || "#e03131";
        div.style.fontSize = (o.taille || 15) + "px";
        if (o.largeur) div.style.width = o.largeur + "px";
        div.textContent = o.texte || "";
        calque.appendChild(div);
      } else if (o.type === "note") {
        const div = document.createElement("div");
        div.className = "obj obj-note";
        div.dataset.id = o.id;
        div.style.left = o.x + "px";
        div.style.top = (o.dy + pos.base) + "px";
        div.style.setProperty("--fond", COULEURS_PLEINES[o.couleur] || COULEURS_PLEINES.jaune);
        const n = numeros?.get(o.id);
        div.innerHTML = `<svg viewBox="0 0 24 24" width="15" height="15"><path d="M5 4h14a1 1 0 0 1 1 1v10.5L15.5 20H5a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1z" fill="currentColor" opacity=".18"/><path d="M5 4h14a1 1 0 0 1 1 1v10.5L15.5 20H5a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1zM15 20v-4.5a1 1 0 0 1 1-1h4M8 9h8M8 12.5h5" stroke="currentColor" stroke-width="1.6" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg>${n ? `<span class="obj-note-n">${n}</span>` : ""}`;
        if (options.titresNotes) div.title = o.texte || "";
        calque.appendChild(div);
      }
    }
  }

  /* Points d'échantillonnage d'un objet, pour savoir si la gomme le touche. */
  function echantillons(o) {
    if (o.type === "trait") return o.points;
    if (o.type !== "forme") return [];
    const { x1, y1, x2, y2 } = o, pts = [];
    const ligne = (a, b, n = 24) => { for (let i = 0; i <= n; i++) pts.push([a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n]); };
    if (o.forme === "rect") {
      ligne([x1, y1], [x2, y1]); ligne([x2, y1], [x2, y2]); ligne([x2, y2], [x1, y2]); ligne([x1, y2], [x1, y1]);
    } else if (o.forme === "ellipse") {
      const cx = (x1 + x2) / 2, cy = (y1 + y2) / 2, rx = Math.abs(x2 - x1) / 2, ry = Math.abs(y2 - y1) / 2;
      for (let i = 0; i < 64; i++) pts.push([cx + rx * Math.cos(i / 64 * 2 * Math.PI), cy + ry * Math.sin(i / 64 * 2 * Math.PI)]);
    } else ligne([x1, y1], [x2, y2]);
    return pts;
  }

  /* Quelle page contient une annotation : sert à la fiche pour n'imprimer que les pages annotées. */
  function pagesAnnotees(doc, notes) {
    const set = new Set();
    for (const s of notes.surlignages) {
      const l = doc.lignes.get(s.cellule.split(":")[0]);
      if (l) set.add(l.page);
    }
    for (const o of notes.objets) {
      const l = doc.lignes.get(o.ancre);
      if (l) set.add(l.page);
    }
    return set;
  }

  window.DocVSL = {
    PAGE_L, PAGE_H, COULEURS_SURL, COULEURS_PLEINES, echapper, tc,
    construire, ajouterLanding, numeroter, peindreSurlignages, peindreObjets, ancrer, position, echantillons, pagesAnnotees, cheminLisse, svgForme,
  };
})();
