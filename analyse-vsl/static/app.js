/* Analyse VSL : la bibliothèque, la vidéo commentée et le transcript annotable. */
(() => {
  const D = window.DocVSL;
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];
  const esc = D.echapper;
  const uid = () => Math.random().toString(36).slice(2, 9) + Date.now().toString(36).slice(-4);
  const Notes = window.NotesVSL;   // static/notes.js : fusion de deux onglets, suppressions annulables, double clic
  const Confort = window.Confort;  // static/confort.js : les décisions du confort (touches, suivi du texte, recherche, tri, fenêtres)
  const copie = (o) => JSON.parse(JSON.stringify(o));

  async function api(url, options) {
    const r = await fetch(url, options);
    const j = await r.json().catch(() => ({}));
    if (!r.ok) {
      const e = new Error(j.erreur || `Erreur ${r.status}`);
      e.statut = r.status;
      e.corps = j;   // le 409 des notes porte les notes que le disque a maintenant
      throw e;
    }
    return j;
  }
  // Le texte d'un toast quand un appel échoue : le message du serveur (409 « Le rangement tourne déjà »...), ou,
  // si la requête n'a même pas abouti (fetch lève un TypeError), la phrase « l'app ne répond plus ».
  const MSG_HORS_LIGNE = "L'app ne répond plus : double-clique sur l'icône Analyse VSL, puis rouvre l'analyse.";
  const phraseErreur = (e) => (e instanceof TypeError ? MSG_HORS_LIGNE : e.message);
  const MSG_NOTES_ABIMEES = "Tes notes étaient abîmées : j'ai repris la copie de secours.";
  const MSG_AUTRE_ONGLET = "Notes mises à jour depuis un autre onglet";
  const MSG_ANALYSE_SUPPRIMEE = "Analyse supprimée, gardée 7 jours";
  const JSON_ENTETES = { "Content-Type": "application/json" };

  const ICONE = {
    poubelle: '<svg viewBox="0 0 24 24"><path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3"/></svg>',
    crayon: '<svg viewBox="0 0 24 24"><path d="M16.5 3.5l4 4L8 20H4v-4z"/></svg>',
    coche: '<svg viewBox="0 0 24 24"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>',
    souligne: '<svg viewBox="0 0 24 24"><path d="M7 4v7a5 5 0 0 0 10 0V4M5 20h14"/></svg>',
    barre: '<svg viewBox="0 0 24 24"><path d="M4 12h16M16.5 6.5C15.6 5 14 4 12 4c-2.8 0-4.5 1.6-4.5 3.6M7.5 17.5C8.4 19 10 20 12 20c2.8 0 4.5-1.6 4.5-3.6"/></svg>',
    note: '<svg viewBox="0 0 24 24"><path d="M5 4h14v11l-5 5H5zM14 20v-5h5M8.5 9h7M8.5 12.5h4"/></svg>',
    fleche: '<svg viewBox="0 0 24 24"><path d="M5 19L19 5M19 5h-7M19 5v7"/></svg>',
    rect: '<svg viewBox="0 0 24 24"><rect x="4" y="6" width="16" height="12" rx="1.5"/></svg>',
    ellipse: '<svg viewBox="0 0 24 24"><ellipse cx="12" cy="12" rx="8.5" ry="6.5"/></svg>',
  };
  const SURL = ["jaune", "vert", "bleu", "rose", "orange"];
  const TRAITS = ["#e03131", "#1c7ed6", "#2f9e44", "#f08c00", "#7048e8", "#1d2129"];
  const NOM_ETAPE = { attente: "En attente", telechargement: "Téléchargement", transcription: "Transcription", traduction: "Traduction", pret: "Prête", erreur: "Erreur" };

  /* ------------------------------------------------------------------ état */
  const REGLAGES_DEFAUT = {
    surl: "jaune", style: "surligne", note: "jaune", trait: "#e03131", epStylo: 3,
    marqueur: "jaune", epMarqueur: 18, texte: "#e03131", taille: 16, forme: "fleche", epForme: 3,
  };
  const E = {
    id: null, meta: null, transcript: null, notes: null, doc: null, rev: 0, base: null,
    outil: "selection", reglages: { ...REGLAGES_DEFAUT },
    zoom: null, historique: [], refaire: [], numeros: new Map(), choisi: null,
    sondage: null, sondageSwipe: null, swipeSuivi: null, enCours: null, defilementManuel: 0, ligneCourante: null,
    landing: null, vue: "transcript", defilements: {}, sondageLanding: null,
    liste: [], reprendre: false, commentaireCourant: null, deplies: new Set(),   // la bibliothèque ; la lecture à reprendre ; les commentaires dépliés
  };
  try { Object.assign(E.reglages, JSON.parse(localStorage.getItem("analyse-vsl-reglages") || "{}")); } catch (e) { /* stockage indisponible */ }
  const garderReglages = () => { try { localStorage.setItem("analyse-vsl-reglages", JSON.stringify(E.reglages)); } catch (e) { /* rien */ } };

  const video = $("#video");
  const vis = $("#visionneuse");

  /* ------------------------------------------------------------------ navigation */
  function router() {
    const m = location.pathname.match(/^\/vsl\/([\w-]+)/);
    if (m) ouvrirAnalyse(m[1]); else ouvrirBiblio();
  }
  // Pendant un enregistrement, la page reste où elle est : la quitter couperait la prise (la fenêtre de commande, la
  // caméra et le partage dépendent d'elle). `Enregistreur` est absent du faux navigateur de tests/bouton_swipe.js.
  const MSG_ARRETER_D_ABORD = "Arrête l'enregistrement d'abord.";
  const enregistrementEnCours = () => !!(window.Enregistreur && window.Enregistreur.enCours());
  function aller(chemin) {
    if (enregistrementEnCours()) return toast(MSG_ARRETER_D_ABORD);
    history.pushState({}, "", chemin);
    router();
  }
  window.addEventListener("popstate", () => {
    if (enregistrementEnCours()) { // le bouton retour du navigateur : l'adresse de l'analyse revient, la vue n'a pas bougé
      history.pushState({}, "", `/vsl/${E.id}`);
      return toast(MSG_ARRETER_D_ABORD);
    }
    router();
  });

  function arreterSondage() {
    clearTimeout(E.sondage); E.sondage = null;
    clearTimeout(E.sondageSwipe); E.sondageSwipe = null;
    clearTimeout(E.sondageLanding); E.sondageLanding = null;
  }

  /* ------------------------------------------------------------------ toast */
  let minuterieToast;
  function toast(message, action, duree) {
    const t = $("#toast");
    t.innerHTML = `<span>${esc(message)}</span>`;
    if (action) {
      const b = document.createElement("button");
      b.textContent = action.libelle;
      b.onclick = () => { t.hidden = true; action.faire(); };
      t.appendChild(b);
    }
    t.hidden = false;
    clearTimeout(minuterieToast);
    minuterieToast = setTimeout(() => (t.hidden = true), duree || (action ? 6000 : 3200));
  }

  /* ================================================================== BIBLIOTHÈQUE */
  async function ouvrirBiblio() {
    arreterSondage();
    await viderSauvegarde();
    video.pause();
    $("#vue-analyse").hidden = true;
    $("#vue-biblio").hidden = false;
    document.title = "Analyse VSL";
    E.id = null;
    rafraichirListe();
  }

  // La recherche et le tri restent d'une visite à l'autre (et au redessin de 2 s) : on les relit dans la page.
  const CLE_BIBLIOTHEQUE = "analyse-vsl.bibliotheque";
  let bibliotheque = { q: "", tri: "recentes" };
  try { bibliotheque = Confort.lireBibliotheque(localStorage.getItem(CLE_BIBLIOTHEQUE)); } catch (e) { /* stockage indisponible */ }
  const garderBibliotheque = () => { try { localStorage.setItem(CLE_BIBLIOTHEQUE, JSON.stringify(bibliotheque)); } catch (e) { /* rien */ } };
  $("#recherche").value = bibliotheque.q;
  $("#tri").value = bibliotheque.tri;
  $("#recherche").addEventListener("input", (e) => { bibliotheque.q = e.target.value; garderBibliotheque(); dessinerListe(); });
  $("#tri").addEventListener("change", (e) => { bibliotheque.tri = e.target.value; garderBibliotheque(); dessinerListe(); });

  async function rafraichirListe() {
    try { E.liste = await api("/api/analyses"); } catch (e) { toast(e.message); E.liste = []; }
    dessinerListe();
    if (E.liste.some((m) => !["pret", "erreur"].includes(m.etape)) && !$("#vue-biblio").hidden) {
      E.sondage = setTimeout(rafraichirListe, 2000);
    }
  }

  function dessinerListe() {
    const total = E.liste.length;
    const liste = Confort.trier(Confort.filtrer(E.liste, bibliotheque.q), bibliotheque.tri);
    $("#titre-liste").hidden = !total;
    $("#biblio-outils").hidden = !total;
    const compte = Confort.compteur(liste.length, total, !!Confort.normaliser(bibliotheque.q));
    if ($("#compteur-liste").textContent !== compte) $("#compteur-liste").textContent = compte;   // un texte identique ne se réannonce pas toutes les 2 s
    $("#liste").innerHTML = !liste.length && total ? '<p class="vide">Aucune analyse ne correspond à ta recherche.</p>' : liste.map((m) => {
      const etat = m.etape === "pret" ? "ok" : m.etape === "erreur" ? "ko" : "encours";
      const c = m.compteurs || {};
      const v = m.videos || { nombre: 0, duree: 0 };   // les prises filmées de cette analyse : supprimer l'analyse les efface aussi
      const confirmation = Notes.libelleSuppression(c.commentaires || 0, v);   // ce que la suppression emporte
      const armee = confirmerAnalyse().armee(m.id);   // un redessin pendant la confirmation garde le bouton armé
      const annotations = (c.surlignages || 0) + (c.objets || 0);
      const comptes = m.etape === "pret"
        ? `${c.commentaires || 0} commentaire${c.commentaires > 1 ? "s" : ""} · ${annotations} annotation${annotations > 1 ? "s" : ""}`
        : esc(m.detail || "");
      return `<article class="carte" data-id="${m.id}">
        <div class="carte-image" style="${m.vignette ? `background-image:url('/media/${m.id}/vignette.jpg')` : "background:linear-gradient(135deg,#2a2d6e,#5b5bd6)"}">
          ${m.duree ? `<span class="carte-duree">${D.tc(m.duree)}</span>` : ""}</div>
        <div class="carte-corps">
          <div class="carte-titre">${esc(m.titre || m.url)}</div>
          <div class="carte-meta">${esc(m.auteur || "")}${m.auteur ? " · " : ""}${new Date(m.cree).toLocaleDateString("fr-FR", { day: "numeric", month: "short" })}</div>
          <div class="carte-meta">${comptes}</div>
          <div class="carte-pied"><span class="etiquette ${etat}">${NOM_ETAPE[m.etape] || m.etape}</span>
            <button class="carte-suppr${armee ? " confirmer" : ""}" data-suppr="${m.id}" data-confirmation="${esc(confirmation)}">${armee ? esc(confirmation) : "Supprimer"}</button></div>
        </div></article>`;
    }).join("");
  }

  // Un seul bouton « Supprimer » est armé à la fois (« Confirmer ? », 3 s). Un second clic avant 700 ms est un double clic
  // de la main, pas une confirmation : ignoré. Le délai de 700 ms et celui de 3 s vivent dans notes.js.
  let confirmationAnalyse = null;
  const confirmerAnalyse = () => (confirmationAnalyse ||= Notes.confirmation());
  function montrerArmement() {
    for (const b of $$("#liste [data-suppr]")) {
      const arme = confirmerAnalyse().armee(b.dataset.suppr);
      b.classList.toggle("confirmer", arme);
      b.textContent = arme ? b.dataset.confirmation || "Confirmer ?" : "Supprimer";
    }
  }
  async function restaurerDeLaCorbeille(nom, apres) {
    try {
      await api("/api/corbeille/restaurer", { method: "POST", headers: JSON_ENTETES, body: JSON.stringify({ nom }) });
    } catch (ex) { return toast(phraseErreur(ex), null, 6000); }
    apres();
  }

  $("#liste").addEventListener("click", async (e) => {
    const suppr = e.target.closest("[data-suppr]");
    if (suppr) {
      e.stopPropagation();
      const id = suppr.dataset.suppr;
      const verdict = confirmerAnalyse().clic(id);
      if (verdict === "ignorer") return;
      if (verdict === "armer") {
        montrerArmement();
        setTimeout(montrerArmement, 3100);   // sans second clic, le bouton redevient « Supprimer »
        return;
      }
      suppr.disabled = true;
      let nom = null;
      try {
        ({ corbeille: nom } = await api(`/api/analyses/${id}`, { method: "DELETE" }));
      } catch (ex) { // 409 pendant un rangement ou une analyse : rien n'est supprimé, le bouton redevient « Supprimer »
        suppr.disabled = false;
        montrerArmement();
        toast(phraseErreur(ex), null, 6000);
        return;
      }
      rafraichirListe();
      toast(MSG_ANALYSE_SUPPRIMEE, nom ? { libelle: "Annuler", faire: () => restaurerDeLaCorbeille(nom, rafraichirListe) } : null, 9000);
      return;
    }
    const carte = e.target.closest(".carte");
    if (carte) aller(`/vsl/${carte.dataset.id}`);
  });

  $("#form-lien").addEventListener("submit", async (e) => {
    e.preventDefault();
    const err = $("#erreur-lien");
    const envoyer = $("#form-lien button[type=submit]");   // désactivé pendant l'envoi : un second clic ne lance pas une seconde analyse
    if (envoyer.disabled) return;
    err.hidden = true;
    envoyer.disabled = true;
    try {
      const { id } = await api("/api/analyses", {
        method: "POST", headers: JSON_ENTETES,
        body: JSON.stringify({ url: $("#lien").value.trim() }),
      });
      $("#lien").value = "";
      aller(`/vsl/${id}`);
    } catch (ex) { err.textContent = ex.message; err.hidden = false; }
    finally { envoyer.disabled = false; }
  });

  /* ================================================================== ESPACE D'ANALYSE */
  async function ouvrirAnalyse(id) {
    arreterSondage();
    $("#vue-biblio").hidden = true;
    $("#vue-analyse").hidden = false;
    if (E.id !== id) {
      await viderSauvegarde();
      Object.assign(E, { id, doc: null, notes: null, rev: 0, base: null, transcript: null, historique: [], refaire: [], choisi: null, ligneCourante: null, swipeSuivi: null, landing: null, meta: null });
      video.removeAttribute("src");
      video.load();
      $("#pages-transcript").innerHTML = "";
      $("#pages-landing").innerHTML = "";
      montrerDoc("transcript");
      E.defilements = {};
      $("#lien-landing").value = "";
      $("#apercu-fiche").href = `/fiche/${id}`;
    }
    let donnees;
    try { donnees = await api(`/api/analyses/${id}`); } catch (e) { toast(e.message); return aller("/"); }
    const { meta, transcript } = donnees;
    E.meta = meta;
    E.landing = donnees.landing || null;
    $("#a-titre").textContent = meta.titre || (meta.etape === "erreur" ? "Cette analyse n'a pas abouti" : "Analyse en cours…");
    $("#a-sous").textContent = [meta.auteur, meta.duree ? D.tc(meta.duree) : "", meta.url].filter(Boolean).join(" · ");
    document.title = (meta.titre || "Analyse") + " · Analyse VSL";

    if (meta.etape !== "pret") {
      afficherProgression(meta);
      afficherSwipe(meta);
      if (meta.etape !== "erreur") E.sondage = setTimeout(() => ouvrirAnalyse(id), 1500);
      return;
    }
    $("#a-progression").hidden = true;
    $("#a-espace").hidden = false;
    $("#bouton-pdf").disabled = false;
    afficherSwipe(meta);
    if (window.Enregistreur) window.Enregistreur.monterListe(id); // l'onglet « Mes vidéos »
    const signature = JSON.stringify(transcript.paragraphes.map((p) => p.traduction || "")).length + ":" + transcript.paragraphes.length + ":" + (E.landing ? E.landing.textes.length : 0);
    if (!E.doc || E.signature !== signature) {
      E.signature = signature;
      await monterEspace(meta, transcript);
    }
    afficherAlerte(meta);
    afficherLanding();
  }

  function afficherProgression(meta) {
    $("#a-espace").hidden = true;
    $("#a-progression").hidden = false;
    $("#bouton-pdf").disabled = true;
    const ordre = ["telechargement", "transcription", "traduction"];
    const libelles = ["Télécharger la vidéo", "Transcrire (sur ton Mac)", "Traduire le transcript"];
    const actuelle = meta.etape === "erreur" ? (E.etapeAvantErreur ?? 0) : Math.max(0, ordre.indexOf(meta.etape));
    if (meta.etape !== "erreur") E.etapeAvantErreur = actuelle;
    $("#etapes").innerHTML = libelles.map((l, i) => {
      let c = i < actuelle ? "faite" : i === actuelle ? (meta.etape === "erreur" ? "ko" : meta.etape === "attente" ? "" : "active") : "";
      return `<div class="etape ${c}"><span class="rond">${c === "faite" ? ICONE.coche : ""}</span>${l}</div>`;
    }).join("");
    $("#prog-detail").textContent = meta.etape === "erreur" ? "Ça a coincé : " + meta.detail : (meta.detail || "");
    $("#prog-detail").style.color = meta.etape === "erreur" ? "var(--danger)" : "";
    $("#relancer").hidden = meta.etape !== "erreur";
  }
  $("#relancer").onclick = async () => {
    try {
      await api(`/api/analyses/${E.id}/relancer`, { method: "POST" });
    } catch (ex) { return toast(phraseErreur(ex), null, 6000); }
    ouvrirAnalyse(E.id);
  };

  function afficherAlerte(meta) {
    const a = $("#alerte");
    if (!meta.alerte) { a.hidden = true; return; }
    a.hidden = false;
    a.innerHTML = `<span style="flex:1">${esc(meta.alerte)}</span><button class="bouton petit">Relancer la traduction</button>`;
    a.querySelector("button").onclick = async () => {
      try {
        await api(`/api/analyses/${E.id}/traduire`, { method: "POST" });
      } catch (ex) { return toast(phraseErreur(ex), null, 6000); }
      a.innerHTML = "<span>Traduction relancée…</span>";
      E.sondage = setTimeout(() => ouvrirAnalyse(E.id), 2000);
    };
  }

  async function monterEspace(meta, transcript) {
    E.transcript = transcript;
    if (!E.notes) {
      const n = await api(`/api/analyses/${E.id}/notes`);
      E.notes = { version: 1, commentaires: n.commentaires || [], surlignages: n.surlignages || [],
        objets: (n.objets || []).filter((o) => o.type !== "texte" || (o.texte || "").trim()) };
      E.rev = Number.isInteger(n.rev) ? n.rev : 0;
      E.base = copie(E.notes);   // ce que le disque porte : de quoi fusionner si un autre onglet enregistre avant nous
      if (n.recupere) toast(MSG_NOTES_ABIMEES, null, 9000);
    }
    const src = `/media/${E.id}/video.mp4`;
    if (!video.src.endsWith(src)) video.src = src;
    $("#a-espace").hidden = false;
    const envelopper = (page) => { const c = document.createElement("div"); c.className = "cadre-page"; c.appendChild(page); return c; };
    E.doc = D.construire({ transcript, meta, conteneur: $("#pages-transcript"), envelopper });
    $("#pages-landing").innerHTML = "";
    if (E.landing) D.ajouterLanding(E.doc, { landing: E.landing, meta, id: E.id, conteneur: $("#pages-landing"), envelopper });
    appliquerZoom();
    choisirOutil(E.outil);
    repeindre();
  }

  /* ------------------------------------------------------------------ la landing */
  // Transcript ou landing : chacun garde l'endroit où on en était.
  function montrerDoc(vue) {
    if (E.vue !== vue) E.defilements[E.vue] = vis.scrollTop;
    const change = E.vue !== vue;
    E.vue = vue;
    $$("#choix-doc button").forEach((b) => b.classList.toggle("actif", b.dataset.doc === vue));
    $("#pages-transcript").classList.toggle("masque", vue !== "transcript");
    $("#pages-landing").classList.toggle("masque", vue !== "landing");
    if (change) {
      fermerMenuSelection();
      vis.scrollTop = E.defilements[vue] || 0;
    }
    if (E.meta) afficherLanding();
  }
  $$("#choix-doc button").forEach((b) => (b.onclick = () => montrerDoc(b.dataset.doc)));

  const landingAnnotee = () => !!E.notes && (E.notes.surlignages.some((s) => s.cellule.startsWith("lt")) || E.notes.objets.some((o) => /^l[pt]/.test(o.ancre)));

  // La barre au-dessus du document, et le panneau qui remplace la landing tant qu'elle n'est pas capturée.
  function afficherLanding() {
    const etat = E.meta.landing || {}, enCapture = etat.etape === "capture", ici = E.vue === "landing";
    const n = $("#n-landing");
    n.hidden = !E.landing && !enCapture;
    n.textContent = enCapture ? "…" : E.landing ? `${E.landing.pages.length} p.` : "";
    $("#landing-pdf").hidden = $("#landing-page").hidden = !ici || !E.landing;
    $("#landing-refaire").hidden = !ici || !E.landing || enCapture || landingAnnotee();
    if (E.landing) $("#landing-page").href = E.landing.url;
    $("#landing-info").textContent = !ici ? "" : enCapture && E.landing ? "Nouvelle capture en cours…"
      : E.landing && etat.etape === "erreur" ? "La nouvelle capture a échoué : " + etat.detail
      : E.landing ? E.landing.url + (E.landing.tronquee ? " · page très longue : la fin n'a pas été capturée" : "") : "";
    $("#landing-vide").hidden = !ici || !!E.landing;
    $("#form-landing").hidden = enCapture;
    const p = $("#landing-message");
    p.classList.toggle("ko", etat.etape === "erreur");
    p.textContent = enCapture ? "Capture de la landing en cours (30 secondes environ)…"
      : etat.etape === "erreur" ? `La capture n'a pas marché : ${etat.detail}.`.replace(/\.+$/, ".")
      : "Colle le lien de la page de vente : l'app la photographie en entier, et tu l'annotes comme le transcript.";
    const lien = $("#lien-landing");
    if (document.activeElement !== lien && !lien.value) lien.value = etat.url || E.meta.url || "";
    clearTimeout(E.sondageLanding);
    E.sondageLanding = enCapture ? setTimeout(suivreLanding, 1500) : null;
  }

  async function suivreLanding() {
    const id = E.id;
    if (!id) return;
    let donnees;
    try { donnees = await api(`/api/analyses/${id}`); } catch (e) { if (E.id === id) E.sondageLanding = setTimeout(suivreLanding, 4000); return; }
    if (E.id !== id) return;
    if (geste) { E.sondageLanding = setTimeout(suivreLanding, 500); return; } // un trait en cours : on ne change pas la page sous la main
    E.meta.landing = donnees.meta.landing;
    if (E.meta.landing?.etape === "pret" && donnees.landing && E.doc) {
      E.landing = donnees.landing;
      await monterEspace(E.meta, E.transcript);
      toast("La landing est prête");
    }
    afficherLanding();
  }

  async function capturerLanding(url) {
    try {
      await api(`/api/analyses/${E.id}/landing`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ url }) });
    } catch (ex) { return toast(phraseErreur(ex), null, 6000); }
    E.meta.landing = { etape: "capture", url };
    afficherLanding();
  }
  $("#form-landing").addEventListener("submit", (e) => { e.preventDefault(); capturerLanding($("#lien-landing").value.trim()); });
  $("#landing-refaire").onclick = async () => { await viderSauvegarde(); capturerLanding(E.landing.url); };
  $("#landing-pdf").onclick = () => telechargerPdf($("#landing-pdf"), "Landing en PDF", "landing.pdf", "Landing");

  /* ------------------------------------------------------------------ zoom */
  function appliquerZoom() {
    if (!E.doc) return;
    const ajuste = Math.min(1.3, Math.max(0.4, (vis.clientWidth - 44) / D.PAGE_L));
    const s = E.zoom ?? ajuste;
    for (const p of E.doc.pages) {
      p.style.transform = `scale(${s})`;
      p.parentElement.style.width = D.PAGE_L * s + "px";
      p.parentElement.style.height = D.PAGE_H * s + "px";
    }
    $("#zoom-valeur").textContent = Math.round(s * 100) + " %";
    E.echelle = s;
  }
  $("#zoom-plus").onclick = () => { E.zoom = Math.min(2.5, (E.zoom ?? E.echelle) + 0.1); appliquerZoom(); };
  $("#zoom-moins").onclick = () => { E.zoom = Math.max(0.4, (E.zoom ?? E.echelle) - 0.1); appliquerZoom(); };
  $("#zoom-valeur").onclick = () => { E.zoom = null; appliquerZoom(); };
  window.addEventListener("resize", () => { if (E.zoom === null) appliquerZoom(); });

  /* ------------------------------------------------------------------ dessin de tout */
  function repeindre() {
    if (!E.doc) return;
    E.numeros = D.numeroter(E.doc, E.notes);
    D.peindreSurlignages(E.doc, E.notes, E.numeros);
    D.peindreObjets(E.doc, E.notes, E.numeros, { titresNotes: true });
    if (E.choisi) $(`.obj[data-id="${E.choisi}"]`)?.classList.add("choisi");
    listeCommentaires();
    listeNotes();
    frise();
    majHistorique();
    $("#landing-refaire").hidden = E.vue !== "landing" || !E.landing || E.meta.landing?.etape === "capture" || landingAnnotee();
  }

  /* ------------------------------------------------------------------ historique + sauvegarde */
  function memoriser() {
    E.historique.push(JSON.stringify(E.notes));
    if (E.historique.length > 200) E.historique.shift();
    E.refaire = [];
    majHistorique();
  }
  function modifier(fn, { peindre = true } = {}) {
    memoriser();
    fn(E.notes);
    if (peindre) repeindre();
    sauver();
  }
  function annuler() {
    if (!E.historique.length) return;
    E.refaire.push(JSON.stringify(E.notes));
    E.notes = JSON.parse(E.historique.pop());
    E.choisi = null; fermerPopover(false); repeindre(); sauver();
  }
  function refaire() {
    if (!E.refaire.length) return;
    E.historique.push(JSON.stringify(E.notes));
    E.notes = JSON.parse(E.refaire.pop());
    E.choisi = null; fermerPopover(false); repeindre(); sauver();
  }
  function majHistorique() {
    $("#annuler").disabled = !E.historique.length;
    $("#refaire").disabled = !E.refaire.length;
  }
  $("#annuler").onclick = annuler;
  $("#refaire").onclick = refaire;

  let minuterieSauvegarde = null, envoiEnCours = null, aRenvoyer = false, conflitsDeSuite = 0;
  function etatSauvegarde(texte, ko) {
    const el = $("#etat-sauvegarde");
    el.textContent = texte;
    el.classList.toggle("ko", !!ko);
  }
  function sauver() {
    etatSauvegarde("Enregistrement…");
    clearTimeout(minuterieSauvegarde);
    minuterieSauvegarde = setTimeout(envoyer, 450);
  }
  async function envoyer() {
    clearTimeout(minuterieSauvegarde);
    minuterieSauvegarde = null;
    if (!E.id || !E.notes) return;
    if (envoiEnCours) { aRenvoyer = true; return envoiEnCours; }
    const id = E.id, envoi = copie(E.notes);   // `envoi` : ce que cet enregistrement écrit, base de la fusion suivante
    envoiEnCours = (async () => {
      try {
        const rep = await api(`/api/analyses/${id}/notes`, { method: "PUT", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ ...envoi, rev: E.rev }) });
        E.rev = rep.rev;
        E.base = envoi;
        conflitsDeSuite = 0;
        etatSauvegarde("Enregistré");
      } catch (e) {
        if (e.statut === 409 && e.corps && e.corps.notes && conflitsDeSuite < 5 && E.id === id) {
          conflitsDeSuite += 1;
          fusionnerAvecLeDisque(e.corps);
          aRenvoyer = true;   // la suite de `envoyer` renvoie tout de suite, avec le rev du disque
        } else {
          if (e.statut === 409) conflitsDeSuite = 0;   // trop de conflits d'affilée : on s'arrête 3 s, puis le nouvel essai refusionne
          etatSauvegarde("Non enregistré : nouvel essai…", true);
          setTimeout(sauver, 3000);
        }
      }
    })();
    await envoiEnCours;
    envoiEnCours = null;
    if (aRenvoyer) { aRenvoyer = false; await envoyer(); }
  }
  // Un autre onglet a enregistré avant nous : on garde ce qu'il a ajouté ou changé et ce qu'on a fait ici (règles dans
  // notes.js), on repeint, et l'envoi suivant repart avec le rev du disque. Après une reprise de la copie de secours
  // (`recupere`), la page montre des notes plus récentes que le disque : rien n'y est supprimé, les deux côtés s'additionnent.
  function fusionnerAvecLeDisque({ notes: leur, rev, recupere }) {
    fermerPopover(false);   // un éditeur ouvert sur un élément que la fusion retire écrirait dans le vide
    const fusion = Notes.fusionner(recupere ? null : E.base, E.notes, leur);
    const change = !Notes.identiques(fusion, E.notes);
    Notes.adopter(E.notes, fusion);
    E.base = copie(leur);
    E.rev = rev;
    if (change) { E.historique = []; E.refaire = []; }   // les anciennes versions ne contiennent pas ce que l'autre onglet a apporté
    repeindre();
    toast(recupere ? MSG_NOTES_ABIMEES : MSG_AUTRE_ONGLET, null, recupere ? 9000 : 4500);
  }
  async function viderSauvegarde() {
    if (minuterieSauvegarde) await envoyer();
    else if (envoiEnCours) await envoiEnCours;
  }
  document.addEventListener("visibilitychange", () => { if (document.hidden && minuterieSauvegarde) envoyer(); });
  window.addEventListener("beforeunload", (e) => { if (minuterieSauvegarde || envoiEnCours) { envoyer(); e.preventDefault(); } });

  // Supprime, puis propose « Annuler » : le bouton remet exactement ce qui vient de partir, même si l'on a travaillé depuis.
  // La suppression et la remise sont deux `modifier` : ni l'une ni l'autre ne défait ce qui a été fait entre-temps.
  function supprimerAnnulable(message, retirer) {
    let retires = [];
    modifier((n) => { retires = retirer(n); });
    toast(message, { libelle: "Annuler", faire: () => modifier((n) => Notes.remettre(n, retires)) });
  }

  /* ================================================================== VIDÉO + COMMENTAIRES */
  const duree = () => (isFinite(video.duration) && video.duration) || E.meta?.duree || 1;

  function phraseA(t) {
    if (!E.transcript) return "";
    let meilleur = null;
    for (const p of E.transcript.paragraphes) {
      for (const s of p.segments || [{ debut: p.debut, fin: p.fin, texte: p.texte }]) {
        if (s.debut <= t + 0.2) meilleur = s; else return meilleur?.texte || "";
      }
    }
    return meilleur?.texte || "";
  }

  video.addEventListener("timeupdate", () => {
    $("#temps-courant").textContent = D.tc(video.currentTime);
    $("#frise-lecture").style.width = (100 * video.currentTime / duree()) + "%";
    suivreTexte();
    suivreCommentaire();
  });
  video.addEventListener("loadedmetadata", frise);
  $("#vitesse").onchange = (e) => { video.playbackRate = Number(e.target.value); e.target.blur(); };

  // Tous les sauts (frise, puce, timecode, flèches) passent ici : le texte et la liste des commentaires rejoignent le
  // nouveau moment, en pause comme en lecture.
  function sauterA(t, jouer = true) {
    const cible = Math.max(0, t);
    video.currentTime = cible;
    if (jouer) video.play().catch(() => {});
    suivreTexte(true, cible);
    suivreCommentaire(cible);
  }

  // `saut` : l'utilisateur vient de choisir ce moment ; `t` : le moment (la vidéo met un instant à le rendre).
  function suivreTexte(saut = false, t = video.currentTime) {
    if (!E.doc) return;
    const ps = E.transcript.paragraphes;
    let i = 0;
    while (i + 1 < ps.length && ps[i + 1].debut <= t + 0.05) i++;
    const id = ps[i]?.id;
    if (!saut && id === E.ligneCourante) return;
    if (E.ligneCourante && id !== E.ligneCourante) E.doc.lignes.get(E.ligneCourante)?.el.classList.remove("en-cours");
    E.ligneCourante = id;
    const ligne = E.doc.lignes.get(id)?.el;
    if (!ligne) return;
    ligne.classList.add("en-cours");
    // « Suivre » décoché, ou la landing à l'écran : rien ne défile. Un saut défile toujours (même en pause) ; la lecture
    // laisse 4 s à la molette de l'utilisateur.
    const defiler = Confort.doitDefiler({ suivre: $("#suivre").checked, vue: E.vue, saut, maintenant: Date.now(), molette: E.defilementManuel });
    if (!defiler) return;
    const rl = ligne.getBoundingClientRect(), rv = vis.getBoundingClientRect();
    if (rl.top < rv.top + 40 || rl.bottom > rv.bottom - 40) {
      vis.scrollTo({ top: vis.scrollTop + rl.top - rv.top - rv.height * 0.28, behavior: "smooth" });
    }
  }
  ["wheel", "touchmove"].forEach((ev) => vis.addEventListener(ev, () => { E.defilementManuel = Date.now(); }, { passive: true }));

  function frise() {
    const f = $("#frise");
    $$(".repere", f).forEach((r) => r.remove());
    if (!E.notes || !E.transcript) return;
    const d = duree();
    const html = [];
    const vus = new Set();
    for (const s of E.notes.surlignages) {
      const g = s.groupe || s.id;
      if (vus.has(g)) continue;
      vus.add(g);
      const p = E.doc?.lignes.get(s.cellule.split(":")[0])?.para;
      if (!p || p.landing) continue; // la landing n'a pas de timecode
      html.push(`<div class="repere" data-t="${p.debut}" title="Passage annoté · ${D.tc(p.debut)}" style="left:${100 * p.debut / d}%;background:${D.COULEURS_PLEINES[s.couleur] || "#f5c400"}"></div>`);
    }
    for (const c of E.notes.commentaires) {
      html.push(`<div class="repere commentaire" data-t="${c.t}" title="${esc(D.tc(c.t) + " · " + c.texte)}" style="left:${100 * c.t / d}%"></div>`);
    }
    f.insertAdjacentHTML("beforeend", html.join(""));
  }
  $("#frise").addEventListener("click", (e) => {
    const r = e.target.closest(".repere");
    if (r) return sauterA(Number(r.dataset.t));
    const box = $("#frise").getBoundingClientRect();
    sauterA(duree() * (e.clientX - box.left) / box.width, !video.paused);
  });

  /* composeur de commentaire */
  function ouvrirComposeur() {
    if (!E.doc) return;
    if ($("#composeur").hidden) E.reprendre = !video.paused;   // un second « C » pendant la saisie ne l'écrase pas : la vidéo est déjà en pause
    video.pause();
    E.tCompose = video.currentTime;
    montrerOnglet("commentaires");
    $("#composeur").hidden = false;
    $("#composeur-tc").textContent = D.tc(E.tCompose);
    const ta = $("#composeur-texte");
    ta.value = "";
    ta.focus();
    $("#vide-commentaires").hidden = true;
  }
  function fermerComposeur() {
    $("#composeur").hidden = true;
    $("#vide-commentaires").hidden = E.notes?.commentaires.length > 0;
    E.reprendre = false;
  }
  // Valider (Entrée ou « Enregistrer ») rend la main à la vidéo si elle jouait ; annuler (Échap, « Annuler ») la laisse en pause.
  function validerComposeur() {
    const texte = $("#composeur-texte").value.trim();
    const id = uid(), reprendre = E.reprendre;
    if (texte) modifier((n) => n.commentaires.push({ id, t: Math.round(E.tCompose * 100) / 100, texte, cree: new Date().toISOString() }));
    fermerComposeur();
    if (texte) montrerDansLaListe(id, true);
    if (reprendre) video.play().catch(() => {});
  }
  $("#bouton-commenter").onclick = ouvrirComposeur;
  $("#composeur-ok").onclick = validerComposeur;
  $("#composeur-annuler").onclick = fermerComposeur;
  $("#composeur-texte").addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); validerComposeur(); }
    if (e.key === "Escape") { e.preventDefault(); fermerComposeur(); }
  });

  function listeCommentaires() {
    const coms = [...E.notes.commentaires].sort((a, b) => a.t - b.t);
    $("#n-commentaires").textContent = coms.length;
    $("#vide-commentaires").hidden = coms.length > 0 || !$("#composeur").hidden;
    E.commentaireCourant = Confort.commentaireCourant(coms, video.currentTime);
    $("#liste-commentaires").innerHTML = coms.map((c) => `
      <div class="item${c.id === E.commentaireCourant ? " en-cours" : ""}" data-id="${c.id}">
        <button class="puce-tc" data-t="${c.t}" title="Aller à ce moment">${D.tc(c.t)}</button>
        <div class="item-corps">
          <div class="item-texte replie" data-edit="commentaire">${esc(c.texte)}</div>
          <button class="voir-tout" data-voir-tout="${c.id}" aria-expanded="false" hidden>Voir tout</button>
          <div class="item-dit">« ${esc(phraseA(c.t))} »</div>
        </div>
        <div class="item-actions"><button class="icone suppr" data-suppr-com="${c.id}" aria-label="Supprimer ce commentaire" title="Supprimer">${ICONE.poubelle}</button></div>
      </div>`).join("");
    mesurerCommentaires();
  }

  // Un commentaire de plus de 8 lignes est replié derrière « Voir tout ». La mesure se refait quand le panneau
  // s'affiche (caché, tout mesure 0) et quand la fenêtre change de taille (les lignes se recoupent).
  function mesurerCommentaires() {
    if ($("#panneau-commentaires").hidden) return;
    for (const item of $$("#liste-commentaires .item")) {
      const texte = $(".item-texte", item), bouton = $(".voir-tout", item);
      if (!texte || !bouton) continue;
      const ouvert = E.deplies.has(item.dataset.id);
      texte.classList.add("replie");   // on mesure à 8 lignes
      const long = Confort.aTropDeLignes(texte.scrollHeight, texte.clientHeight);
      texte.classList.toggle("replie", long && !ouvert);
      bouton.hidden = !long;
      bouton.textContent = ouvert ? "Réduire" : "Voir tout";
      bouton.setAttribute("aria-expanded", String(ouvert));
    }
  }
  window.addEventListener("resize", mesurerCommentaires);

  // Fait défiler la liste des commentaires jusqu'à un élément (si elle est visible), `flash` pour le signaler.
  function montrerDansLaListe(id, flash) {
    const panneau = $("#panneau-commentaires");
    if (panneau.hidden) return;
    const item = $(`#liste-commentaires .item[data-id="${id}"]`);
    if (!item) return;
    const d = Confort.decalageVers(item.getBoundingClientRect(), panneau.getBoundingClientRect());
    if (d) panneau.scrollBy({ top: d, behavior: "smooth" });
    if (flash) { item.classList.remove("flash"); void item.offsetWidth; item.classList.add("flash"); }
  }

  // Pendant la lecture (et après un saut), le commentaire en cours est surligné et la liste le suit.
  function suivreCommentaire(t = video.currentTime) {
    if (!E.notes) return;
    const id = Confort.commentaireCourant(E.notes.commentaires, t);
    if (id === E.commentaireCourant) return;
    E.commentaireCourant = id;
    $$("#liste-commentaires .item").forEach((el) => el.classList.toggle("en-cours", el.dataset.id === id));
    if (id) montrerDansLaListe(id, false);
  }

  $("#liste-commentaires").addEventListener("click", (e) => {
    const vt = e.target.closest("[data-voir-tout]");
    if (vt) {
      const id = vt.dataset.voirTout;
      E.deplies.has(id) ? E.deplies.delete(id) : E.deplies.add(id);
      return mesurerCommentaires();
    }
    const t = e.target.closest("[data-t]");
    if (t) return sauterA(Number(t.dataset.t));
    const s = e.target.closest("[data-suppr-com]");
    if (s) return supprimerAnnulable("Commentaire supprimé", (n) => Notes.retirer(n, "commentaires", (c) => c.id === s.dataset.supprCom));
    const ed = e.target.closest('[data-edit="commentaire"]');
    if (ed) {
      const id = ed.closest(".item").dataset.id;
      const c = E.notes.commentaires.find((x) => x.id === id);
      editerEnLigne(ed, c.texte, (v) => modifier(() => { c.texte = v; }));
    }
  });

  function editerEnLigne(el, valeur, enregistrer) {
    const boite = document.createElement("div");
    boite.className = "edition";
    const ta = document.createElement("textarea");
    ta.value = valeur;
    boite.appendChild(ta);
    el.replaceWith(boite);
    ta.focus();
    ta.setSelectionRange(ta.value.length, ta.value.length);
    let fini = false;
    const finir = (garder) => {
      if (fini) return;
      fini = true;
      const v = ta.value.trim();
      if (garder && v !== valeur) enregistrer(v); else repeindre();
    };
    ta.addEventListener("keydown", (e) => {
      e.stopPropagation();
      if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); finir(true); }
      if (e.key === "Escape") { e.preventDefault(); finir(false); }
    });
    ta.addEventListener("blur", () => finir(true));
  }

  /* onglets */
  function montrerOnglet(nom) {
    $$(".onglet").forEach((o) => o.classList.toggle("actif", o.dataset.onglet === nom));
    $("#panneau-commentaires").hidden = nom !== "commentaires";
    $("#panneau-notes").hidden = nom !== "notes";
    $("#panneau-videos").hidden = nom !== "videos";
    mesurerCommentaires();
  }
  $$(".onglet").forEach((o) => (o.onclick = () => montrerOnglet(o.dataset.onglet)));

  /* ================================================================== NOTES DU TEXTE (liste) */
  function texteCellule(cellule) {
    const [pid, col] = cellule.split(":");
    const p = E.doc.lignes.get(pid)?.para;
    return p ? (col === "o" ? p.texte : p.traduction || "") : "";
  }
  function groupesSurlignage() {
    const rang = new Map(E.doc.ordre.map((id, i) => [id, i]));
    const groupes = new Map();
    for (const s of E.notes.surlignages) {
      const g = s.groupe || s.id;
      if (!groupes.has(g)) groupes.set(g, []);
      groupes.get(g).push(s);
    }
    const cle = (s) => { const [pid, col] = s.cellule.split(":"); return [rang.get(pid) ?? 1e9, col === "o" ? 0 : 1, s.debut]; };
    return [...groupes].map(([g, membres]) => {
      membres.sort((a, b) => cmp(cle(a), cle(b)));
      return { g, membres, cle: cle(membres[0]) };
    });
  }
  const cmp = (a, b) => { for (let i = 0; i < a.length; i++) if (a[i] !== b[i]) return a[i] < b[i] ? -1 : 1; return 0; };

  // Où se trouve une annotation : son timecode dans le transcript, ou sa page de landing.
  const puceLieu = (para) => para?.landing
    ? `<button class="puce-tc puce-landing" data-aller-page="${E.doc.lignes.get(para.id).page}" title="Aller à cette page de la landing">Landing ${para.landing}</button>`
    : `<button class="puce-tc" data-t="${para?.debut || 0}">${D.tc(para?.debut || 0)}</button>`;

  function listeNotes() {
    const rang = new Map(E.doc.ordre.map((id, i) => [id, i]));
    const items = [];
    for (const { g, membres, cle } of groupesSurlignage()) {
      const pid = membres[0].cellule.split(":")[0];
      items.push({ genre: "surl", g, membres, cle, para: E.doc.lignes.get(pid)?.para });
    }
    const dessins = new Map();
    for (const o of E.notes.objets) {
      const l = E.doc.lignes.get(o.ancre);
      if (!l) continue;
      if (o.type === "note" || o.type === "texte") {
        items.push({ genre: o.type, o, cle: [rang.get(o.ancre), 2, o.dy || 0], para: l.para });
      } else {
        if (!dessins.has(l.page)) dessins.set(l.page, { page: l.page, objets: [], cle: [rang.get(o.ancre), 3, 0], para: l.para });
        dessins.get(l.page).objets.push(o);
      }
    }
    for (const d of dessins.values()) items.push({ genre: "dessins", ...d });
    items.sort((a, b) => cmp(a.cle, b.cle));
    $("#n-notes").textContent = items.length;
    $("#vide-notes").hidden = items.length > 0;
    const STYLE = { surligne: "Surligné", souligne: "Souligné", barre: "Barré" };
    $("#liste-notes").innerHTML = items.map((it) => {
      if (it.genre === "surl") {
        const s = it.membres[0];
        const texte = it.membres.map((m) => texteCellule(m.cellule).slice(m.debut, m.fin)).join(" … ");
        const col = it.para?.landing ? "landing" : it.membres.every((m) => m.cellule.endsWith(":t")) ? "traduction" : "original";
        const n = E.numeros.get(it.g);
        return `<div class="item" data-g="${esc(it.g)}"><div class="item-corps">
          <div class="item-meta">${n ? `<span class="n-badge">${n}</span>` : ""}${puceLieu(it.para)}<span>${STYLE[s.style || "surligne"]} · ${col}</span></div>
          <div class="citation" data-aller-g="${esc(it.g)}" style="--c:${D.COULEURS_PLEINES[s.couleur] || "#f5c400"}">${esc(texte)}</div>
          <div class="item-note item-texte" data-edit="surl">${esc(s.note || "")}</div></div>
          <div class="item-actions"><button class="icone suppr" data-suppr-g="${esc(it.g)}" title="Supprimer">${ICONE.poubelle}</button></div></div>`;
      }
      if (it.genre === "dessins") {
        const c = { trait: 0, fleche: 0, rect: 0, ellipse: 0 };
        it.objets.forEach((o) => { c[o.type === "trait" ? "trait" : o.forme] += 1; });
        const morceaux = [];
        if (c.trait) morceaux.push(`${c.trait} trait${c.trait > 1 ? "s" : ""}`);
        if (c.fleche) morceaux.push(`${c.fleche} flèche${c.fleche > 1 ? "s" : ""}`);
        if (c.rect) morceaux.push(`${c.rect} cadre${c.rect > 1 ? "s" : ""}`);
        if (c.ellipse) morceaux.push(`${c.ellipse} cercle${c.ellipse > 1 ? "s" : ""}`);
        return `<div class="item"><div class="item-corps">
          <div class="item-meta"><span>Dessins · ${it.para.landing ? `landing, page ${it.para.landing}` : `page ${it.page + 1}`}</span></div>
          <div class="item-texte" data-aller-page="${it.page}" style="cursor:pointer">${morceaux.join(", ")}</div></div>
          <div class="item-actions"><button class="icone suppr" data-suppr-page="${it.page}" title="Effacer les dessins de cette page">${ICONE.poubelle}</button></div></div>`;
      }
      const o = it.o, n = E.numeros.get(o.id);
      return `<div class="item" data-oid="${o.id}"><div class="item-corps">
        <div class="item-meta">${n ? `<span class="n-badge">${n}</span>` : ""}${puceLieu(it.para)}<span>${o.type === "note" ? "Note" : "Texte sur la page"}</span></div>
        <div class="item-texte" data-edit="objet">${esc(o.texte || "")}</div></div>
        <div class="item-actions"><button class="icone" data-aller-o="${o.id}" title="Voir sur la page">${ICONE.note}</button><button class="icone suppr" data-suppr-o="${o.id}" title="Supprimer">${ICONE.poubelle}</button></div></div>`;
    }).join("");
  }

  $("#liste-notes").addEventListener("click", (e) => {
    const t = e.target.closest("[data-t]");
    if (t) return sauterA(Number(t.dataset.t));
    const g = e.target.closest("[data-aller-g]");
    if (g) return allerA($(`mark[data-g="${CSS.escape(g.dataset.allerG)}"]`));
    const ao = e.target.closest("[data-aller-o]");
    if (ao) return allerA($(`.obj[data-id="${ao.dataset.allerO}"]`));
    const ap = e.target.closest("[data-aller-page]");
    if (ap) return allerA(E.doc.pages[Number(ap.dataset.allerPage)], "start");
    const sg = e.target.closest("[data-suppr-g]");
    if (sg) return supprimerGroupe(sg.dataset.supprG);
    const so = e.target.closest("[data-suppr-o]");
    if (so) return supprimerAnnulable("Supprimé", (n) => Notes.retirer(n, "objets", (o) => o.id === so.dataset.supprO));
    const sp = e.target.closest("[data-suppr-page]");
    if (sp) {
      const page = Number(sp.dataset.supprPage);
      return supprimerAnnulable("Dessins effacés", (n) => Notes.retirer(n, "objets",
        (o) => (o.type === "trait" || o.type === "forme") && E.doc.lignes.get(o.ancre)?.page === page));
    }
    const ed = e.target.closest("[data-edit]");
    if (ed?.dataset.edit === "surl") {
      const gid = ed.closest(".item").dataset.g;
      const membres = E.notes.surlignages.filter((s) => (s.groupe || s.id) === gid);
      editerEnLigne(ed, membres[0].note || "", (v) => modifier(() => membres.forEach((m) => (m.note = v))));
    } else if (ed?.dataset.edit === "objet") {
      const o = E.notes.objets.find((x) => x.id === ed.closest(".item").dataset.oid);
      editerEnLigne(ed, o.texte || "", (v) => modifier(() => { o.texte = v; }));
    }
  });

  function allerA(el, bloc = "center") {
    if (!el) return;
    const page = el.closest(".page");
    if (page) montrerDoc(page.classList.contains("page-landing") ? "landing" : "transcript");
    el.scrollIntoView({ behavior: "smooth", block: bloc, inline: "nearest" });
    E.defilementManuel = Date.now();
    const cibles = el.matches?.("mark") ? $$(`mark[data-g="${CSS.escape(el.dataset.g)}"]`) : [el];
    cibles.forEach((c) => { c.classList.remove("flash-surl"); void c.offsetWidth; c.classList.add("flash-surl"); });
  }

  function supprimerGroupe(g) {
    supprimerAnnulable("Annotation supprimée", (n) => Notes.retirer(n, "surlignages", (s) => (s.groupe || s.id) === g));
  }

  /* ================================================================== OUTILS */
  function pastillesHtml(couleurs, actuelle, attr, pleines) {
    return `<div class="pastilles">${couleurs.map((c) => `<button class="pastille-couleur${c === actuelle ? " actif" : ""}" data-${attr}="${c}" style="background:${pleines ? D.COULEURS_PLEINES[c] : c}" title="${c}"></button>`).join("")}</div>`;
  }
  function segmentsHtml(options, actuelle, attr) {
    return `<div class="segments">${options.map(([v, lib]) => `<button class="${String(v) === String(actuelle) ? "actif" : ""}" data-${attr}="${v}">${lib}</button>`).join("")}</div>`;
  }

  function optionsOutil() {
    const R = E.reglages, o = $("#options-outil");
    const aide = (t) => `<span class="options-aide">${t}</span>`;
    switch (E.outil) {
      case "selection":
        o.innerHTML = aide("Sélectionne du texte pour l'annoter · glisse un texte ou une note pour le déplacer"); break;
      case "surligner":
        o.innerHTML = pastillesHtml(SURL, R.surl, "surl", true) + segmentsHtml([["surligne", "Surligner"], ["souligne", ICONE.souligne], ["barre", ICONE.barre]], R.style, "style"); break;
      case "note":
        o.innerHTML = pastillesHtml(SURL, R.note, "note", true) + aide("Clique sur la page pour poser une note"); break;
      case "texte":
        o.innerHTML = pastillesHtml(TRAITS, R.texte, "texte") + segmentsHtml([[13, "Petit"], [16, "Moyen"], [21, "Grand"]], R.taille, "taille"); break;
      case "stylo":
        o.innerHTML = pastillesHtml(TRAITS, R.trait, "trait") + segmentsHtml([[2, "Fin"], [3, "Moyen"], [5.5, "Épais"]], R.epStylo, "ep-stylo"); break;
      case "marqueur":
        o.innerHTML = pastillesHtml(SURL, R.marqueur, "marqueur", true) + segmentsHtml([[12, "Fin"], [18, "Moyen"], [26, "Large"]], R.epMarqueur, "ep-marqueur"); break;
      case "forme":
        o.innerHTML = segmentsHtml([["fleche", ICONE.fleche], ["rect", ICONE.rect], ["ellipse", ICONE.ellipse]], R.forme, "forme")
          + pastillesHtml(TRAITS, R.trait, "trait") + segmentsHtml([[2, "Fin"], [3, "Moyen"], [5.5, "Épais"]], R.epForme, "ep-forme"); break;
      case "gomme":
        o.innerHTML = aide("Passe sur un dessin, une forme, un texte ou une note pour l'effacer"); break;
    }
  }
  $("#options-outil").addEventListener("click", (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    const R = E.reglages, d = b.dataset;
    if (d.surl) R.surl = d.surl;
    if (d.style) R.style = d.style;
    if (d.note) R.note = d.note;
    if (d.texte) R.texte = d.texte;
    if (d.taille) R.taille = Number(d.taille);
    if (d.trait) R.trait = d.trait;
    if (d.epStylo) R.epStylo = Number(d.epStylo);
    if (d.marqueur) R.marqueur = d.marqueur;
    if (d.epMarqueur) R.epMarqueur = Number(d.epMarqueur);
    if (d.forme) R.forme = d.forme;
    if (d.epForme) R.epForme = Number(d.epForme);
    garderReglages();
    // un texte choisi prend la couleur et la taille qu'on vient de régler
    const o = E.choisi && E.notes.objets.find((x) => x.id === E.choisi);
    if (o?.type === "texte" && (d.texte || d.taille)) modifier(() => { o.couleur = R.texte; o.taille = R.taille; });
    optionsOutil();
  });

  function choisirOutil(outil) {
    E.outil = outil;
    $$(".outil[data-outil]").forEach((b) => b.classList.toggle("actif", b.dataset.outil === outil));
    vis.dataset.outil = outil;
    fermerMenuSelection();
    if (outil !== "selection") deselectionner();
    optionsOutil();
  }
  $$(".outil[data-outil]").forEach((b) => (b.onclick = () => choisirOutil(b.dataset.outil)));

  function deselectionner() {
    if (!E.choisi) return;
    $(`.obj[data-id="${E.choisi}"]`)?.classList.remove("choisi");
    E.choisi = null;
  }

  /* ------------------------------------------------------------------ surlignage du texte */
  function decalageDans(cellule, noeud, decalage) {
    const r = document.createRange();
    r.setStart(cellule, 0);
    r.setEnd(noeud, decalage);
    return r.toString().length;
  }

  function morceauxSelectionnes() {
    const sel = getSelection();
    if (!sel.rangeCount || sel.isCollapsed) return [];
    const range = sel.getRangeAt(0);
    const cellules = $$("#pages .cellule").filter((c) => range.intersectsNode(c));
    if (!cellules.length) return [];
    // Une sélection à la souris traverse les deux colonnes (ordre du document) :
    // on garde la colonne où elle a commencé.
    const depart = cellules.find((c) => c.contains(range.startContainer)) || cellules[0];
    const colonne = depart.dataset.c.split(":")[1];
    const res = [];
    for (const c of cellules) {
      if (c.dataset.c.split(":")[1] !== colonne) continue;
      const texte = c.textContent;
      let debut = c.contains(range.startContainer) ? decalageDans(c, range.startContainer, range.startOffset) : 0;
      let fin = c.contains(range.endContainer) ? decalageDans(c, range.endContainer, range.endOffset) : texte.length;
      while (debut < fin && /\s/.test(texte[debut])) debut++;
      while (fin > debut && /\s/.test(texte[fin - 1])) fin--;
      if (fin > debut) res.push({ cellule: c.dataset.c, debut, fin });
    }
    return res;
  }

  function surligner(morceaux, couleur, style, avecNote) {
    if (!morceaux.length) return;
    const g = uid();
    modifier((n) => morceaux.forEach((m) => n.surlignages.push({ id: uid(), groupe: g, ...m, couleur, style, note: "" })));
    getSelection().removeAllRanges();
    fermerMenuSelection();
    if (avecNote) popoverSurlignage(g);
  }

  function ouvrirMenuSelection() {
    const morceaux = morceauxSelectionnes();
    if (!morceaux.length) return fermerMenuSelection();
    const rect = getSelection().getRangeAt(0).getBoundingClientRect();
    const m = $("#menu-selection");
    m.innerHTML = SURL.map((c) => `<button class="pastille-couleur" data-surl="${c}" style="background:${D.COULEURS_PLEINES[c]}" title="Surligner"></button>`).join("")
      + `<span class="sep"></span><button class="texte-menu" data-style="souligne" title="Souligner">${ICONE.souligne}</button>`
      + `<button class="texte-menu" data-style="barre" title="Barrer">${ICONE.barre}</button><span class="sep"></span>`
      + `<button class="texte-menu" data-avec-note="1">${ICONE.note}Annoter</button>`;
    m.hidden = false;
    const l = m.offsetWidth;
    m.style.left = Math.min(innerWidth - l - 8, Math.max(8, rect.left + rect.width / 2 - l / 2)) + "px";
    m.style.top = (rect.top > 60 ? rect.top - 46 : rect.bottom + 8) + "px";
    m.onmousedown = (e) => e.preventDefault(); // garde la sélection
    m.onclick = (e) => {
      const b = e.target.closest("button");
      if (!b) return;
      if (b.dataset.surl) surligner(morceaux, b.dataset.surl, "surligne");
      else if (b.dataset.style) surligner(morceaux, "rose", b.dataset.style);
      else if (b.dataset.avecNote) surligner(morceaux, E.reglages.surl, "surligne", true);
    };
  }
  function fermerMenuSelection() { $("#menu-selection").hidden = true; }

  document.addEventListener("selectionchange", () => {
    if (!$("#menu-selection").hidden && getSelection().isCollapsed) fermerMenuSelection();
  });

  /* ------------------------------------------------------------------ popover d'une annotation */
  let popoverFerme = null;
  function ouvrirPopover(ancre, html, brancher) {
    fermerPopover();
    const p = $("#popover");
    p.innerHTML = html;
    p.hidden = false;
    const r = ancre.getBoundingClientRect();
    const h = p.offsetHeight;
    p.style.left = Math.min(innerWidth - 312, Math.max(8, r.left)) + "px";
    p.style.top = (r.bottom + 8 + h < innerHeight ? r.bottom + 8 : Math.max(8, r.top - h - 8)) + "px";
    popoverFerme = brancher(p);
    p.querySelector("textarea")?.focus();
  }
  function fermerPopover(peindre = true) {
    const p = $("#popover");
    if (p.hidden) return;
    p.hidden = true;
    const f = popoverFerme;
    popoverFerme = null;
    if (f) f();
    if (peindre) repeindre();
  }
  document.addEventListener("mousedown", (e) => {
    if (!$("#popover").hidden && !e.target.closest("#popover") && !e.target.closest(".obj-note")) fermerPopover();
  });

  function popoverSurlignage(g) {
    const membres = E.notes.surlignages.filter((s) => (s.groupe || s.id) === g);
    const ancre = $(`mark[data-g="${CSS.escape(g)}"]`);
    if (!membres.length || !ancre) return;
    const s = membres[0];
    const texte = membres.map((m) => texteCellule(m.cellule).slice(m.debut, m.fin)).join(" … ");
    let memorise = false;
    ouvrirPopover(ancre, `
      <div class="popover-tete"><span>${{ surligne: "Surlignage", souligne: "Soulignement", barre: "Texte barré" }[s.style || "surligne"]}</span>${pastillesHtml(SURL, s.couleur, "couleur", true)}</div>
      <div class="popover-citation" style="--c:${D.COULEURS_PLEINES[s.couleur]}">${esc(texte)}</div>
      <textarea placeholder="Ta note sur ce passage : pourquoi ça marche, quel ressort…">${esc(s.note || "")}</textarea>
      <div class="popover-pied"><button class="bouton petit danger" data-suppr>${ICONE.poubelle}Supprimer</button><span class="espace-flex"></span><button class="bouton principal petit" data-ok>OK</button></div>`,
    (p) => {
      const ta = p.querySelector("textarea");
      ta.addEventListener("input", () => {
        if (!memorise) { memoriser(); memorise = true; }
        membres.forEach((m) => (m.note = ta.value));
        sauver();
      });
      ta.addEventListener("keydown", (e) => {
        if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) fermerPopover();
        if (e.key === "Escape") fermerPopover();
      });
      p.querySelector("[data-ok]").onclick = () => fermerPopover();
      p.querySelector("[data-suppr]").onclick = () => { fermerPopover(false); supprimerGroupe(g); };
      p.querySelectorAll("[data-couleur]").forEach((b) => (b.onclick = () => {
        if (!memorise) { memoriser(); memorise = true; }
        membres.forEach((m) => (m.couleur = b.dataset.couleur));
        D.peindreSurlignages(E.doc, E.notes, E.numeros);
        p.querySelectorAll("[data-couleur]").forEach((x) => x.classList.toggle("actif", x === b));
        sauver();
      }));
      return () => membres.forEach((m) => (m.note = (m.note || "").trim()));
    });
  }

  function popoverNote(id) {
    const o = E.notes.objets.find((x) => x.id === id);
    const ancre = $(`.obj[data-id="${id}"]`);
    if (!o || !ancre) return;
    let memorise = false;
    ouvrirPopover(ancre, `
      <div class="popover-tete"><span>Note${E.numeros.get(id) ? " " + E.numeros.get(id) : ""}</span>${pastillesHtml(SURL, o.couleur, "couleur", true)}</div>
      <textarea placeholder="Ta note…">${esc(o.texte || "")}</textarea>
      <div class="popover-pied"><button class="bouton petit danger" data-suppr>${ICONE.poubelle}Supprimer</button><span class="espace-flex"></span><button class="bouton principal petit" data-ok>OK</button></div>`,
    (p) => {
      const ta = p.querySelector("textarea");
      ta.addEventListener("input", () => {
        if (!memorise) { memoriser(); memorise = true; }
        o.texte = ta.value;
        sauver();
      });
      ta.addEventListener("keydown", (e) => {
        if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) fermerPopover();
        if (e.key === "Escape") fermerPopover();
      });
      p.querySelector("[data-ok]").onclick = () => fermerPopover();
      p.querySelector("[data-suppr]").onclick = () => {
        fermerPopover(false);
        supprimerAnnulable("Note supprimée", (n) => Notes.retirer(n, "objets", (x) => x.id === id));
      };
      p.querySelectorAll("[data-couleur]").forEach((b) => (b.onclick = () => {
        if (!memorise) { memoriser(); memorise = true; }
        o.couleur = b.dataset.couleur;
        ancre.style.setProperty("--fond", D.COULEURS_PLEINES[o.couleur]);
        p.querySelectorAll("[data-couleur]").forEach((x) => x.classList.toggle("actif", x === b));
        sauver();
      }));
      // une note laissée vide en partant est retirée : elle ne dirait rien dans la fiche
      return () => { if (!(o.texte || "").trim()) E.notes.objets = E.notes.objets.filter((x) => x.id !== id); else o.texte = o.texte.trim(); sauver(); };
    });
  }

  /* ------------------------------------------------------------------ texte libre sur la page */
  function editerTexte(id) {
    const el = $(`.obj-texte[data-id="${id}"]`);
    const o = E.notes.objets.find((x) => x.id === id);
    if (!el || !o) return;
    deselectionner();
    let memorise = false;
    try { el.contentEditable = "plaintext-only"; } catch (e) { el.contentEditable = "true"; }
    if (el.contentEditable !== "plaintext-only") el.contentEditable = "true";
    el.classList.add("edite");
    el.focus();
    const r = document.createRange();
    r.selectNodeContents(el);
    r.collapse(false);
    getSelection().removeAllRanges();
    getSelection().addRange(r);
    el.oninput = () => {
      if (!memorise) { memoriser(); memorise = true; }
      o.texte = el.innerText.replace(/\n$/, "");
      sauver();
    };
    el.onkeydown = (e) => { e.stopPropagation(); if (e.key === "Escape") el.blur(); };
    el.onblur = () => {
      el.contentEditable = "false";
      el.classList.remove("edite");
      if (!(o.texte || "").trim()) E.notes.objets = E.notes.objets.filter((x) => x.id !== id);
      sauver();
      repeindre();
    };
  }

  /* ------------------------------------------------------------------ gestes sur la page */
  function coordonnees(page, e) {
    const r = page.getBoundingClientRect();
    const s = r.width / D.PAGE_L;
    return [Math.round((e.clientX - r.left) / s * 10) / 10, Math.round((e.clientY - r.top) / s * 10) / 10];
  }
  const indexPage = (page) => Number(page.dataset.page);
  const capturer = (page, e) => { try { page.setPointerCapture(e.pointerId); } catch (err) { /* pointeur déjà relâché */ } };
  let geste = null;

  $("#pages").addEventListener("pointerdown", (e) => {
    if (e.button !== 0) return;
    const page = e.target.closest(".page");
    if (!page || !E.doc) return;
    // un texte en cours d'écriture se referme avant tout nouveau geste
    const actif = document.activeElement;
    if (actif?.classList?.contains("obj-texte") && !actif.contains(e.target)) actif.blur();
    const outil = E.outil;
    const [x, y] = coordonnees(page, e);

    if (outil === "stylo" || outil === "marqueur") {
      e.preventDefault();
      const marqueur = outil === "marqueur";
      const couleur = marqueur ? D.COULEURS_PLEINES[E.reglages.marqueur] : E.reglages.trait;
      const ep = marqueur ? E.reglages.epMarqueur : E.reglages.epStylo;
      const chemin = document.createElementNS("http://www.w3.org/2000/svg", "path");
      chemin.setAttribute("stroke", couleur);
      chemin.setAttribute("stroke-width", ep);
      chemin.setAttribute("fill", "none");
      chemin.setAttribute("stroke-linecap", marqueur ? "butt" : "round");
      chemin.setAttribute("stroke-linejoin", "round");
      if (marqueur) { chemin.setAttribute("stroke-opacity", "0.38"); chemin.style.mixBlendMode = "multiply"; }
      page.querySelector(".calque-dessin").appendChild(chemin);
      geste = { type: "trait", page, points: [[x, y]], chemin, couleur, ep, marqueur };
      capturer(page, e);
      return;
    }
    if (outil === "forme") {
      e.preventDefault();
      const g = document.createElementNS("http://www.w3.org/2000/svg", "g");
      page.querySelector(".calque-dessin").appendChild(g);
      geste = { type: "forme", page, x1: x, y1: y, x2: x, y2: y, g };
      capturer(page, e);
      return;
    }
    if (outil === "gomme") {
      e.preventDefault();
      memoriser();
      geste = { type: "gomme", page, efface: 0 };
      gommer(page, e);
      capturer(page, e);
      return;
    }
    const obj = e.target.closest(".obj");
    if (obj && outil !== "texte" && !obj.classList.contains("edite")) {
      // déplacer un texte ou une note (outil sélection) ; un clic sans glisser l'ouvre
      e.preventDefault();
      const o = E.notes.objets.find((x) => x.id === obj.dataset.id);
      if (!o) return;
      const pos = D.position(E.doc, o);
      geste = { type: "deplacer", page, obj, o, depart: [x, y], origine: [o.x, o.dy + pos.base], bouge: false };
      capturer(page, e);
      return;
    }
    if (outil === "note" || outil === "texte") {
      if (obj && outil === "texte" && obj.classList.contains("obj-texte")) { e.preventDefault(); return editerTexte(obj.dataset.id); }
      if (obj) return;
      e.preventDefault();
      const { ancre, base } = D.ancrer(E.doc, indexPage(page), y);
      const id = uid();
      if (outil === "note") {
        modifier((n) => n.objets.push({ id, type: "note", ancre, x, dy: y - base, couleur: E.reglages.note, texte: "" }));
        popoverNote(id);
      } else {
        modifier((n) => n.objets.push({ id, type: "texte", ancre, x, dy: y - 12 - base, couleur: E.reglages.texte, taille: E.reglages.taille, texte: "" }));
        setTimeout(() => editerTexte(id), 0);
      }
    }
  });

  $("#pages").addEventListener("pointermove", (e) => {
    if (!geste) return;
    const [x, y] = coordonnees(geste.page, e);
    if (geste.type === "trait") {
      const [px, py] = geste.points[geste.points.length - 1];
      if (Math.hypot(x - px, y - py) < 1.5) return;
      geste.points.push([x, y]);
      geste.chemin.setAttribute("d", D.cheminLisse(geste.points, 0));
    } else if (geste.type === "forme") {
      geste.x2 = x; geste.y2 = y;
      geste.g.innerHTML = D.svgForme({ forme: E.reglages.forme, x1: geste.x1, y1: geste.y1, x2: x, y2: y, couleur: E.reglages.trait, epaisseur: E.reglages.epForme }, 0);
    } else if (geste.type === "gomme") {
      gommer(geste.page, e);
    } else if (geste.type === "deplacer") {
      const dx = x - geste.depart[0], dy = y - geste.depart[1];
      if (!geste.bouge && Math.hypot(dx, dy) < 3) return;
      geste.bouge = true;
      geste.obj.style.left = Math.max(0, Math.min(D.PAGE_L - 20, geste.origine[0] + dx)) + "px";
      geste.obj.style.top = Math.max(0, Math.min(D.PAGE_H - 20, geste.origine[1] + dy)) + "px";
    }
  });

  const finGeste = (e) => {
    if (!geste) return;
    const g = geste;
    geste = null;
    const ip = indexPage(g.page);
    if (g.type === "trait") {
      const ys = g.points.map((p) => p[1]);
      const { ancre, base } = D.ancrer(E.doc, ip, Math.min(...ys));
      modifier((n) => n.objets.push({
        id: uid(), type: "trait", ancre, couleur: g.couleur, epaisseur: g.ep, marqueur: g.marqueur || undefined,
        points: g.points.map(([x, y]) => [x, Math.round((y - base) * 10) / 10]),
      }));
    } else if (g.type === "forme") {
      if (Math.hypot(g.x2 - g.x1, g.y2 - g.y1) < 6) { g.g.remove(); return; }
      const { ancre, base } = D.ancrer(E.doc, ip, Math.min(g.y1, g.y2));
      modifier((n) => n.objets.push({
        id: uid(), type: "forme", forme: E.reglages.forme, ancre, couleur: E.reglages.trait, epaisseur: E.reglages.epForme,
        x1: g.x1, y1: g.y1 - base, x2: g.x2, y2: g.y2 - base,
      }));
    } else if (g.type === "gomme") {
      if (!g.efface) { E.historique.pop(); majHistorique(); } else { repeindre(); sauver(); }
    } else if (g.type === "deplacer") {
      if (!g.bouge) {
        if (g.o.type === "note") return popoverNote(g.o.id);
        deselectionner();
        E.choisi = g.o.id;
        g.obj.classList.add("choisi");
        return;
      }
      const x = parseFloat(g.obj.style.left), y = parseFloat(g.obj.style.top);
      const { ancre, base } = D.ancrer(E.doc, ip, y);
      modifier(() => { g.o.x = x; g.o.ancre = ancre; g.o.dy = y - base; });
    }
  };
  $("#pages").addEventListener("pointerup", finGeste);
  $("#pages").addEventListener("pointercancel", finGeste);

  function gommer(page, e) {
    const ip = indexPage(page);
    const [x, y] = coordonnees(page, e);
    const sous = document.elementFromPoint(e.clientX, e.clientY)?.closest(".obj");
    const avant = E.notes.objets.length;
    E.notes.objets = E.notes.objets.filter((o) => {
      if (sous && o.id === sous.dataset.id) return false;
      if (o.type !== "trait" && o.type !== "forme") return true;
      const pos = D.position(E.doc, o);
      if (!pos || pos.page !== ip) return true;
      const tol = 7 + (o.epaisseur || 3) / 2;
      return !D.echantillons(o).some(([px, py]) => Math.hypot(px - x, py + pos.base - y) < tol);
    });
    if (E.notes.objets.length !== avant) {
      geste.efface += avant - E.notes.objets.length;
      D.peindreObjets(E.doc, E.notes, E.numeros, { titresNotes: true });
    }
  }

  /* clics simples : timecodes, surlignages existants, double-clic sur un texte */
  $("#pages").addEventListener("click", (e) => {
    const t = e.target.closest(".tc");
    if (t) return sauterA(Number(t.dataset.t));
    if (!["selection", "surligner"].includes(E.outil)) return;
    if (!getSelection().isCollapsed) return;
    const m = e.target.closest("mark.surl");
    if (m) return popoverSurlignage(m.dataset.g);
    if (!e.target.closest(".obj")) deselectionner();
  });
  $("#pages").addEventListener("dblclick", (e) => {
    const obj = e.target.closest(".obj-texte");
    if (obj && E.outil === "selection") { getSelection().removeAllRanges(); editerTexte(obj.dataset.id); }
  });
  $("#pages").addEventListener("mouseup", () => {
    if (!["selection", "surligner"].includes(E.outil)) return;
    setTimeout(() => {
      const morceaux = morceauxSelectionnes();
      if (!morceaux.length) return;
      if (E.outil === "surligner") surligner(morceaux, E.reglages.surl, E.reglages.style);
      else ouvrirMenuSelection();
    }, 0);
  });
  vis.addEventListener("scroll", fermerMenuSelection, { passive: true });

  /* ================================================================== CLAVIER */
  // La bulle « ? » : les touches que le gestionnaire ci-dessous gère (tests/test_confort_page.py compare les deux).
  function basculerAide(ouvrir) {
    const bulle = $("#aide-raccourcis");
    const ouverte = ouvrir === undefined ? bulle.hidden : ouvrir;
    bulle.hidden = !ouverte;
    $("#bouton-aide").setAttribute("aria-expanded", String(ouverte));
  }
  if ($("#bouton-aide")) { // absent du faux navigateur de tests/bouton_swipe.js
    $("#bouton-aide").onclick = () => basculerAide();
    document.addEventListener("click", (e) => { if (!$("#aide-raccourcis").hidden && !e.target.closest(".aide-zone")) basculerAide(false); });
  }
  const RACCOURCIS = { v: "selection", h: "surligner", n: "note", t: "texte", p: "stylo", m: "marqueur", f: "forme", e: "gomme" };
  document.addEventListener("keydown", (e) => {
    if ($("#vue-analyse").hidden || !E.doc) return;
    if (document.querySelector(".modale:not([hidden])")) return;   // le panneau d'enregistrement ou la revue : ses touches sont à lui
    const cible = e.target;
    // La vidéo qui a le focus joue, met en pause et avance déjà seule avec Espace et les flèches : la page le ferait deux fois.
    if (Confort.laVideoGardeSaTouche(e.key, cible.tagName)) return;
    const saisie = cible.closest?.("input, textarea, select, [contenteditable='true'], [contenteditable='plaintext-only']");
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "z" && !saisie) {
      e.preventDefault();
      return e.shiftKey ? refaire() : annuler();
    }
    if (saisie || e.metaKey || e.ctrlKey || e.altKey) return;
    const k = e.key.toLowerCase();
    if (e.key === " ") { e.preventDefault(); video.paused ? video.play() : video.pause(); return; }
    if (k === "c") { e.preventDefault(); return ouvrirComposeur(); }
    if (e.key === "ArrowLeft") { e.preventDefault(); return sauterA(video.currentTime - 5, !video.paused); }
    if (e.key === "ArrowRight") { e.preventDefault(); return sauterA(video.currentTime + 5, !video.paused); }
    if (e.key === "?") { e.preventDefault(); return basculerAide(); }
    if (e.key === "Escape") { basculerAide(false); fermerPopover(); fermerMenuSelection(); fermerComposeur(); deselectionner(); return choisirOutil("selection"); }
    if ((e.key === "Delete" || e.key === "Backspace") && E.choisi) {
      e.preventDefault();
      const id = E.choisi;
      E.choisi = null;
      return supprimerAnnulable("Supprimé", (n) => Notes.retirer(n, "objets", (o) => o.id === id));
    }
    if (RACCOURCIS[k]) { e.preventDefault(); choisirOutil(RACCOURCIS[k]); }
  });

  /* ================================================================== FICHE PDF */
  async function telechargerPdf(b, libelle, fichier, nomParDefaut) {
    const lib = b.querySelector("span");
    b.disabled = true;
    lib.textContent = "Fabrication…";
    try {
      await viderSauvegarde();
      const r = await fetch(`/api/analyses/${E.id}/${fichier}`);
      if (!r.ok) throw new Error((await r.json().catch(() => ({}))).erreur || "le PDF n'a pas pu être fabriqué");
      const blob = await r.blob();
      const cd = r.headers.get("Content-Disposition") || "";
      const nom = decodeURIComponent((cd.match(/filename\*=UTF-8''([^;]+)/) || [])[1] || fichier);
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = nom;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(a.href), 30000);
      toast(`${nomParDefaut} : PDF dans le dossier Téléchargements`);
    } catch (ex) {
      toast(`${nomParDefaut} : ${ex.message}`);
    } finally {
      b.disabled = false;
      lib.textContent = libelle;
    }
  }
  $("#bouton-pdf").onclick = () => telechargerPdf($("#bouton-pdf"), "Fiche PDF", "fiche.pdf", "Fiche");

  /* ================================================================== RANGER DANS MON SWIPE */
  // Les étapes d'un rangement en cours (celles de swipe.py) et leur libellé, si le serveur n'a pas écrit de détail.
  const ETAPE_SWIPE = {
    pdf: "Fiche PDF", resume: "Résumé (Claude, environ 1 min)", fiche: "Fiche dans ton OS Copywriting",
  };
  const rangementEnCours = (s) => !!s && Object.hasOwn(ETAPE_SWIPE, s.etape);
  const erreursSwipe = (s) => [s.fiche && s.fiche.erreur].filter(Boolean);
  // Tout ce qui a mal tourné : l'erreur de la fiche (ton OS Copywriting ne l'a pas reçue) d'abord, puis les avertissements.
  const problemesSwipe = (s) => [...erreursSwipe(s), ...(s.avertissements || [])];

  // Ce que la zone d'état garde d'un rangement terminé : `court` s'affiche, `complet` va dans l'infobulle (la zone coupe
  // à 280 px). Un rangement raté, ou fini avec un avertissement, laisse sa trace jusqu'au
  // rangement suivant ; un rangement fini sans rien à signaler laisse la zone vide.
  function traceSwipe(s) {
    const erreurs = erreursSwipe(s), problemes = problemesSwipe(s);
    if (s.etape === "erreur") {
      const texte = s.detail || erreurs.join(" ");
      return { court: texte, complet: texte };
    }
    if (s.etape === "fini" && problemes.length) {
      // Une erreur de fiche : le détail écrit par le serveur.
      const court = erreurs.length ? (s.detail || problemes.join(" ")) : problemes.join(" ");
      return { court, complet: (erreurs.length ? [s.detail, ...problemes] : problemes).filter(Boolean).join(" ") };
    }
    return { court: "", complet: "" };
  }

  // « 2026-11-20T14:05:09 » (heure locale écrite par le serveur) devient « 20/11 à 14:05 ».
  function quand(iso) {
    const m = /^\d{4}-(\d\d)-(\d\d)T(\d\d):(\d\d)/.exec(iso || "");
    return m ? `${m[2]}/${m[1]} à ${m[3]}:${m[4]}` : "";
  }

  // Le bouton et le texte d'avancement, d'après meta.swipe. Quand un rangement tourne, relance le suivi ;
  // quand celui que cette page suivait vient de finir, annonce comment ça s'est passé. Le texte d'avancement porte aussi
  // la trace du dernier rangement raté ou à moitié raté (même à l'ouverture à froid, sans toast) jusqu'au prochain rangement.
  function afficherSwipe(meta) {
    const s = meta.swipe || {};
    const enCours = rangementEnCours(s);
    const b = $("#bouton-swipe");
    b.disabled = meta.etape !== "pret" || enCours;
    b.querySelector("span").textContent = s.range_le ? "Mettre à jour mon swipe" : "Ranger dans mon swipe";

    const etat = $("#etat-swipe");
    const trace = traceSwipe(s);
    etat.textContent = enCours ? `${s.detail || ETAPE_SWIPE[s.etape]}…` : trace.court;
    etat.title = enCours ? etat.textContent : trace.complet; // la zone coupe à 280 px : le texte complet est dans l'infobulle
    etat.classList.toggle("ko", !enCours && !!trace.court);

    b.title = s.range_le ? `Rangé le ${quand(s.range_le)}` : "Range cette analyse dans ton OS Copywriting (a-moi/swipe-vsl)";

    clearTimeout(E.sondageSwipe);
    E.sondageSwipe = null;
    if (enCours) {
      E.swipeSuivi = E.id;
      E.sondageSwipe = setTimeout(suivreSwipe, 1500);
    } else if (E.swipeSuivi === E.id) {
      E.swipeSuivi = null;
      annoncerFinSwipe(s);
    }
  }

  function annoncerFinSwipe(s) {
    if (s.etape === "fini") {
      // Tous les messages, sans en cacher un derrière l'autre : l'erreur de la fiche d'abord, puis les avertissements.
      const problemes = problemesSwipe(s);
      if (problemes.length) toast(`Rangé, avec ${problemes.length > 1 ? "des avertissements" : "un avertissement"} : ${problemes.join(" ")}`, null, 9000);
      else toast("Rangé dans ton swipe ✓");
    } else if (s.etape === "erreur") {
      toast(`Rangement impossible : ${s.detail || erreursSwipe(s).join(" ")}`, null, 9000);
    }
  }

  // Relit l'analyse et remet l'affichage à jour ; tant que le rangement tourne, afficherSwipe programme la relecture suivante.
  async function suivreSwipe() {
    const id = E.id;
    if (!id) return;
    let meta;
    try {
      ({ meta } = await api(`/api/analyses/${id}`));
    } catch (e) { // la requête a échoué : seul cas annoncé « l'app ne répond plus »
      if (E.id !== id) return;
      E.swipeSuivi = null;
      $("#etat-swipe").textContent = "";
      toast(MSG_HORS_LIGNE, null, 9000);
      return;
    }
    if (E.id !== id) return; // on a ouvert une autre analyse pendant la requête
    E.meta = meta;
    afficherSwipe(meta); // hors du try : un défaut d'affichage se voit dans la console, il ne se déguise pas en panne réseau
  }

  // L'onglet d'attente : il s'ouvre au clic, vide (about:blank), et ne reçoit sa page qu'APRÈS la réponse OK de « POST
  // /ranger » : le serveur est alors déjà en train de ranger, donc la page n'a jamais à deviner si l'état terminé qu'elle
  // lit est celui de la fois d'avant. Elle dit quand le rangement est fini (environ 2 minutes plus
  // tard). Rend null si le navigateur bloque la fenêtre : le flux continue alors sans onglet.
  const MSG_ONGLET_BLOQUE = "Ton navigateur a bloqué l'onglet de suivi : le texte d'avancement, en haut, dira quand c'est rangé.";
  const ouvrirAttenteSwipe = () => window.open("about:blank", "_blank");

  $("#bouton-swipe").onclick = async () => {
    const id = E.id;
    const onglet = ouvrirAttenteSwipe(); // avant le premier await : après, le navigateur refuserait la fenêtre
    if (!onglet) toast(MSG_ONGLET_BLOQUE, null, 6000);
    $("#bouton-swipe").disabled = true;
    try {
      await viderSauvegarde(); // le rangement lit notes.json : ce que tu viens d'écrire doit y être
      if ($("#etat-sauvegarde").classList.contains("ko")) throw new Error("Tes dernières notes ne sont pas enregistrées : réessaie dans un instant.");
      await api(`/api/analyses/${id}/ranger`, { method: "POST" });
      E.swipeSuivi = id; // même si le rangement échoue dans la seconde, la fin sera annoncée
      if (onglet) onglet.location = `/static/attente-swipe.html?id=${encodeURIComponent(id)}`;
    } catch (ex) {
      if (onglet) onglet.close(); // le rangement n'est pas parti : l'onglet n'aurait rien à attendre
      toast(phraseErreur(ex), null, 6000);
      if (ex instanceof TypeError) return; // l'app est coupée : rien à relire
    }
    await suivreSwipe();
  };

  $("#retour").onclick = () => aller("/");

  /* ================================================================== RÉGLAGES */
  function montrerReglages(r) {
    $("#reg-prenom").value = r.prenom;
    $("#reg-os").value = r.os;
    direReglages(r.erreur);
  }
  function direReglages(texte) {
    $("#reg-message").textContent = texte || "";
    $("#reg-message").hidden = !texte;
  }
  const fermerReglages = () => { $("#panneau-reglages").hidden = true; };
  // « Corbeille : 3 éléments, 1,4 Go » et « Vider », en deux clics (le délai de 700 ms et celui de 3 s : notes.js).
  const enGo = (octets) => (octets <= 0 ? "0" : octets < 1e8 ? "< 0,1" : (octets / 1e9).toFixed(1).replace(".", ","));
  let confirmationVider = null;
  const confirmerVider = () => (confirmationVider ||= Notes.confirmation());
  function montrerBoutonVider() {
    const b = $("#reg-vider"), arme = confirmerVider().armee("vider");
    b.classList.toggle("confirmer", arme);
    b.textContent = arme ? "Confirmer ?" : "Vider";
  }
  async function montrerCorbeille() {
    let c;
    try { c = await api("/api/corbeille"); }
    catch (ex) { $("#reg-corbeille").textContent = "Corbeille : illisible"; $("#reg-vider").hidden = true; return; }
    $("#reg-corbeille").textContent = `Corbeille : ${c.nombre} élément${c.nombre > 1 ? "s" : ""}, ${enGo(c.taille)} Go`;
    $("#reg-vider").hidden = c.nombre === 0;
    montrerBoutonVider();
  }
  async function viderLaCorbeille() {
    const verdict = confirmerVider().clic("vider");
    if (verdict === "ignorer") return;
    if (verdict === "armer") {
      montrerBoutonVider();
      setTimeout(montrerBoutonVider, 3100);
      return;
    }
    const b = $("#reg-vider");
    b.disabled = true;
    try {
      await api("/api/corbeille/vider", { method: "POST", headers: JSON_ENTETES, body: "{}" });
      toast("Corbeille vidée");
    } catch (ex) { toast(phraseErreur(ex), null, 6000); }
    b.disabled = false;
    montrerCorbeille();
  }
  if ($("#bouton-reglages")) { // absent du faux navigateur de tests/bouton_swipe.js
    $("#bouton-reglages").onclick = async () => {
      try { montrerReglages(await api("/api/reglages")); } catch (ex) { return toast(phraseErreur(ex), null, 6000); }
      $("#panneau-reglages").hidden = false;
      confirmerVider().annuler();
      montrerCorbeille();
    };
    $("#reg-vider").onclick = viderLaCorbeille;
    $("#reg-fermer").onclick = fermerReglages;
    $("#form-reglages").addEventListener("submit", async (e) => {
      e.preventDefault();
      const b = $("#reg-enregistrer");
      b.disabled = true;
      b.textContent = "Vérification…";
      direReglages("");
      try {
        await api("/api/reglages", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({
          prenom: $("#reg-prenom").value, os: $("#reg-os").value }) });
        fermerReglages();
        toast("Réglages enregistrés");
      } catch (ex) {
        direReglages(phraseErreur(ex));
      } finally {
        b.disabled = false;
        b.textContent = "Enregistrer";
      }
    });
  }

  /* ================================================================== ENREGISTRER (static/enregistreur.js) */
  if (window.Enregistreur) { // absent du faux navigateur de tests/bouton_swipe.js
    window.Enregistreur.brancher({ api, toast, phraseErreur });
    $("#bouton-enregistrer").onclick = () => window.Enregistreur.ouvrir(E.id);
  }

  /* ================================================================== FENÊTRES */
  // Réglages, Enregistrer et la revue d'une prise : focus à l'ouverture, rendu à la fermeture, Tab reste dedans, Échap et
  // clic sur le fond ferment (jamais le panneau d'enregistrement pendant une prise : son bouton « Fermer » refuse).
  Confort.brancherFenetres(document);

  /* ================================================================== MISE À JOUR */
  // Le code a été remplacé pendant que l'app tournait : le serveur dit avec quel code il a démarré (`demarree`) et lequel
  // est sur le disque (`disque`). Une demande par chargement de la page. Une app d'avant cette route répond 404 : rien à dire.
  const MSG_MISE_A_JOUR = "Une mise à jour est prête : quand l'app ne travaille plus, double-clique à nouveau sur l'icône Analyse VSL pour passer à la nouvelle version.";
  const versionPerimee = (v) => !!v && v.app === "analyse-vsl" && !!v.demarree && !!v.disque && v.demarree !== v.disque;
  api("/api/version").then((v) => { if (versionPerimee(v)) toast(MSG_MISE_A_JOUR, null, 12000); }).catch(() => {});

  router();
})();
