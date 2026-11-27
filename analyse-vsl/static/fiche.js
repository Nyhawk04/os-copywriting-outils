/* La fiche récap : synthèse des notes, puis les pages du transcript qui portent une annotation. */
(async () => {
  const D = window.DocVSL, esc = D.echapper;
  const id = location.pathname.split("/")[2];
  const lire = (u) => fetch(u).then((r) => r.json());
  const [{ meta, transcript, landing }, notes] = await Promise.all([lire(`/api/analyses/${id}`), lire(`/api/analyses/${id}/notes`)]);
  notes.objets = (notes.objets || []).filter((o) => o.type !== "texte" || (o.texte || "").trim());
  document.title = `Fiche VSL – ${meta.titre || id}`;

  // Les pages d'abord : la numérotation des notes et les pages annotées en dépendent.
  const doc = D.construire({ transcript, meta, conteneur: document.getElementById("pages") });
  if (landing) D.ajouterLanding(doc, { landing, meta, id, conteneur: document.getElementById("pages"), impression: true });
  const numeros = D.numeroter(doc, notes);
  D.peindreSurlignages(doc, notes, numeros);
  D.peindreObjets(doc, notes, numeros);
  const annotees = D.pagesAnnotees(doc, notes);
  const imagesPretes = () => Promise.all([...document.images].map((img) => img.complete ? null : new Promise((ok) => { img.onload = img.onerror = ok; })));
  const estLanding = (i) => doc.pages[i].classList.contains("page-landing");

  // « Landing en PDF » : toutes les pages de la landing, annotées, et rien d'autre.
  if (new URLSearchParams(location.search).get("doc") === "landing") {
    document.getElementById("fiche").remove();
    doc.pages.forEach((p, i) => { if (!estLanding(i)) p.remove(); });
    document.title = `Landing – ${meta.titre || id}`;
    await imagesPretes();
    document.body.dataset.pret = "1";
    return;
  }

  const rang = new Map(doc.ordre.map((x, i) => [x, i]));
  const cmp = (a, b) => { for (let i = 0; i < a.length; i++) if (a[i] !== b[i]) return a[i] < b[i] ? -1 : 1; return 0; };
  const para = (pid) => doc.lignes.get(pid)?.para;
  const texteCellule = (c) => { const [pid, col] = c.split(":"); const p = para(pid); return p ? (col === "o" ? p.texte : p.traduction || "") : ""; };

  function phraseA(t) {
    let m = null;
    for (const p of transcript.paragraphes) for (const s of p.segments || []) { if (s.debut <= t + 0.2) m = s; else return m?.texte || ""; }
    return m?.texte || "";
  }

  /* --- passages annotés, regroupés comme dans l'app */
  const groupes = new Map();
  for (const s of notes.surlignages) {
    const g = s.groupe || s.id;
    if (!groupes.has(g)) groupes.set(g, []);
    groupes.get(g).push(s);
  }
  const cle = (s) => { const [pid, col] = s.cellule.split(":"); return [rang.get(pid) ?? 1e9, col === "o" ? 0 : 1, s.debut]; };
  const passages = [...groupes].map(([g, m]) => { m.sort((a, b) => cmp(cle(a), cle(b))); return { g, m, cle: cle(m[0]) }; }).sort((a, b) => cmp(a.cle, b.cle));
  const STYLE = { surligne: "Surligné", souligne: "Souligné", barre: "Barré" };

  const lieu = (p) => (p?.landing ? `Landing, page ${p.landing}` : D.tc(p?.debut));
  const htmlPassage = ({ g, m }) => {
    const s = m[0];
    const pid = s.cellule.split(":")[0], p = para(pid);
    const enOriginal = s.cellule.endsWith(":o");
    const citation = m.map((x) => esc(texteCellule(x.cellule).slice(x.debut, x.fin))).join(" … ");
    const autre = enOriginal ? (p?.traduction || "") : (p?.texte || "");
    const autreLangue = (enOriginal ? transcript.langue_traduction : transcript.langue || "").toUpperCase();
    const n = numeros.get(g);
    return `<div class="pass">
      <div class="pass-tete">${n ? `<span class="n">${n}</span>` : ""}<span class="tc">${lieu(p)}</span><span>${STYLE[s.style || "surligne"]}${p?.landing ? "" : enOriginal ? " · original" : " · traduction"}</span></div>
      <blockquote style="--c:${D.COULEURS_PLEINES[s.couleur] || "#f5c400"};--fond:${(s.style || "surligne") === "surligne" ? D.COULEURS_SURL[s.couleur] : "transparent"}"><mark>${citation}</mark></blockquote>
      ${autre ? `<div class="pass-trad"><b>${autreLangue}</b>${esc(autre)}</div>` : ""}
      ${(s.note || "").trim() ? `<p class="pass-note">${esc(s.note.trim())}</p>` : ""}
    </div>`;
  };

  /* --- notes et textes posés sur la page */
  const poses = notes.objets.filter((o) => (o.type === "note" || o.type === "texte") && (o.texte || "").trim())
    .map((o) => ({ o, cle: [rang.get(o.ancre) ?? 1e9, o.dy || 0] })).sort((a, b) => cmp(a.cle, b.cle));
  const nbDessins = notes.objets.filter((o) => o.type === "trait" || o.type === "forme").length;

  const commentaires = [...notes.commentaires].sort((a, b) => a.t - b.t);
  const date = new Date().toLocaleDateString("fr-FR", { day: "numeric", month: "long", year: "numeric" });

  // Le transcript d'un côté, la landing de l'autre.
  const surLanding = (pid) => !!para(pid)?.landing;
  const passagesL = passages.filter(({ m }) => surLanding(m[0].cellule.split(":")[0]));
  const passagesT = passages.filter((x) => !passagesL.includes(x));
  const posesL = poses.filter(({ o }) => surLanding(o.ancre)), posesT = poses.filter((x) => !posesL.includes(x));
  const totalL = landing ? landing.pages.length : 0;
  const pagesL = [...annotees].filter(estLanding).length, pagesT = annotees.size - pagesL;
  const annexe = (n, quoi, total) => `${n > 1 ? `Les ${n} pages` : "La page"} ${quoi} qui porte${n > 1 ? "nt" : ""} une annotation (sur ${total}), telle${n > 1 ? "s" : ""} que tu ${n > 1 ? "les as annotées" : "l'as annotée"}.`;
  const htmlPose = ({ o }) => {
    const p = para(o.ancre), n = numeros.get(o.id);
    const page = p?.landing ? "" : ` · page ${(doc.lignes.get(o.ancre)?.page ?? 0) + 1}`;
    return `<div class="pass"><div class="pass-tete">${n ? `<span class="n">${n}</span>` : ""}<span class="tc">${lieu(p)}</span><span>${o.type === "note" ? "Note" : "Texte écrit sur la page"}${page}</span></div>
      <p class="pass-note" style="margin-left:0">${esc(o.texte.trim())}</p></div>`;
  };

  document.getElementById("fiche").innerHTML = `
    <div class="sur">Fiche d'analyse VSL · ${date}</div>
    <h1>${esc(meta.titre || "VSL")}</h1>
    <div class="infos">${[esc(meta.auteur || ""), meta.duree ? "Durée " + D.tc(meta.duree) : "", `<a href="${esc(meta.url)}">${esc(meta.url)}</a>`].filter(Boolean).join(" · ")}</div>
    <div class="chiffres">
      <div class="chiffre"><b>${commentaires.length}</b><span>commentaire${commentaires.length > 1 ? "s" : ""} vidéo</span></div>
      <div class="chiffre"><b>${passages.length}</b><span>passage${passages.length > 1 ? "s" : ""} annoté${passages.length > 1 ? "s" : ""}</span></div>
      <div class="chiffre"><b>${poses.length}</b><span>note${poses.length > 1 ? "s" : ""} posée${poses.length > 1 ? "s" : ""}</span></div>
      <div class="chiffre"><b>${nbDessins}</b><span>dessin${nbDessins > 1 ? "s" : ""}</span></div>
    </div>

    <h2>Commentaires sur la vidéo</h2>
    ${commentaires.length ? commentaires.map((c) => `
      <div class="com"><img src="/media/${id}/image/${Number(c.t).toFixed(2)}.jpg" alt="">
        <div><span class="tc">${D.tc(c.t)}</span><p class="com-texte">${esc(c.texte)}</p>
        <p class="dit">Dit à ce moment : « ${esc(phraseA(c.t))} »</p></div></div>`).join("")
      : `<p class="rien">Aucun commentaire sur la vidéo.</p>`}

    <h2>Passages annotés dans le transcript</h2>
    ${passagesT.length ? passagesT.map(htmlPassage).join("") : `<p class="rien">Aucun passage surligné.</p>`}

    ${posesT.length ? `<h2>Notes et textes posés sur le transcript</h2>${posesT.map(htmlPose).join("")}` : ""}

    ${passagesL.length ? `<h2>Passages annotés sur la landing</h2>${passagesL.map(htmlPassage).join("")}` : ""}

    ${posesL.length ? `<h2>Notes et textes posés sur la landing</h2>${posesL.map(htmlPose).join("")}` : ""}

    <h2>${landing ? "Le transcript et la landing annotés" : "Le transcript annoté"}</h2>
    <div class="annexe">${annotees.size
      ? `${pagesT ? `<p>${annexe(pagesT, "du transcript", doc.pages.length - totalL)}</p>` : ""}${pagesL ? `<p>${annexe(pagesL, "de la landing", totalL)}</p>` : ""}`
      : `<p class="rien">Aucune page annotée.</p>`}</div>`;

  // On n'imprime que les pages annotées (elles gardent leur numéro d'origine).
  doc.pages.forEach((p, i) => { if (!annotees.has(i)) p.remove(); });

  await imagesPretes();
  document.body.dataset.pret = "1";
})();
