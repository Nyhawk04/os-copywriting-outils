/* Enregistreur vidéo : choix des appareils, capture (onglet, écran ou caméra), fenêtre de commande flottante, envoi de la
   vidéo au serveur par morceaux pendant qu'elle se fait, arrêt, puis revue (Garder ou Refaire).

   Le serveur (enregistrements.py) reçoit chaque morceau, l'ajoute à un fichier sur le disque et ne perd donc que ce qui
   n'est pas encore parti si le navigateur ou l'app s'arrête. Ici, tout ce qui n'est pas encore reçu reste dans une file
   par piste, rejouée tant que le serveur ne répond pas.

   La liste « Mes vidéos » (onglet de la page d'une analyse) montre les prises de l'analyse et leurs actions : lire,
   renommer, garder, supprimer, ouvrir le dossier. Elle se recharge à l'ouverture de l'analyse
   et après chaque action.

   `window.Enregistreur` : brancher({api, toast, phraseErreur}), ouvrir(id), enCours(), revoir(id, video), etat(),
   monterListe(id). */
(() => {
  const $ = (s, el = document) => el.querySelector(s);

  const CLE_CHOIX = "analyse-vsl-enregistreur";
  const TYPE_MP4 = "video/mp4;codecs=avc1.640028,mp4a.40.2";
  const DEBIT = { ecran: 8_000_000, "camera-seule": 8_000_000, camera: 6_000_000 };   // bit/s ; la piste principale est à 8
  const DEBIT_SON = 128_000;
  const MORCEAU_MS = 1000;           // un morceau par seconde
  const RENVOI_MS = 2000;            // un morceau non reçu repart toutes les 2 s
  const VIVANT_MS = 5000;            // signe de vie au serveur, pause comprise
  const DELAI_REQUETE_MS = 30_000;   // une requête sans réponse est comptée comme une coupure
  const FILE_EN_RETARD = 5;          // au-delà : « Envoi en retard »
  const SEUIL_DISQUE = 5e9;          // octets libres sous lesquels on prévient
  const OCTETS_PAR_SECONDE = 2_000_000;
  const VIDEO = { width: { max: 1920 }, height: { max: 1080 }, frameRate: { max: 30 } };
  const JSON_ENTETES = { "Content-Type": "application/json" };
  const AUCUNE = "aucune";           // dans la mémoire : l'utilisateur a choisi « Aucune caméra » (une valeur vide ne dit rien)

  const MSG = {
    droit: "Chrome n'a pas le droit d'utiliser la caméra ou le micro : clique sur le cadenas à gauche de l'adresse et autorise-les.",
    pris: "La caméra ou le micro est déjà pris par une autre app (OBS ?) : ferme-la ou choisis-en un autre.",
    absent: "Aucune caméra ou aucun micro trouvé : branche-le, ou choisis « Aucune caméra ».",
    appareil: "Chrome n'arrive pas à ouvrir la caméra ou le micro : choisis-en un autre, ou recharge la page.",
    cameraRequise: "Choisis une caméra pour filmer en caméra seule.",
    partageRefuse: "Rien n'a été partagé : clique sur Lancer, puis choisis quoi partager dans la fenêtre de Chrome.",
    partageEchec: "Chrome n'a pas pu partager l'écran : réessaie.",
    sonOnglet: "Le son de l'onglet n'est pas capté : relance et coche « Partager aussi l'audio de l'onglet » dans la fenêtre de Chrome.",
    sonEcran: "Le son du Mac n'est pas capté : seule ta voix sera enregistrée. Si Chrome te propose « Partager l'audio du système », coche-le au prochain essai.",
    mp4: "Ce Chrome ne sait pas enregistrer en MP4 : mets-le à jour, puis réessaie.",
    generique: "L'enregistrement n'a pas pu démarrer : recharge la page et réessaie.",
    deja: "Un enregistrement est déjà en cours.",
    retard: "Envoi en retard (l'app ne répond pas)",
    derniers: "Envoi des dernières secondes…",
    partageFerme: "Le partage s'est arrêté avant le départ : relance l'enregistrement.",
  };

  let api, toast, phraseErreur;
  // listes : les menus d'appareils sont remplis. idListe, videos, jetonListe : la liste « Mes vidéos » (l'analyse montrée,
  // ses prises, et le numéro de la dernière lecture demandée : une réponse plus ancienne que lui est jetée). suivi : une
  // relecture est déjà programmée (transcription en cours) ; renomme : un titre est en cours de saisie dans la liste.
  const S = { id: null, jeton: 0, apercu: null, prise: null, revue: null, listes: false, idListe: null, videos: [], jetonListe: 0, suivi: false, renomme: false };
  let branche = false;

  const dormir = (ms) => new Promise((r) => setTimeout(r, ms));
  const mmss = (ms) => {
    const s = Math.max(0, Math.floor(ms / 1000));
    return `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
  };
  const url = (id, n, suite = "") => `/api/analyses/${id}/videos${n == null ? "" : `/${n}`}${suite}`;

  // Fait à la main plutôt que par `api` (app.js) : ici il faut le code HTTP (4xx : on s'arrête, réseau et 5xx : on
  // renvoie) et `api` ne rend que le message. Rend la réponse ; lève si la requête n'a pas abouti.
  const appeler = (chemin, options = {}, delai = DELAI_REQUETE_MS) =>
    fetch(chemin, { ...options, signal: delai ? AbortSignal.timeout(delai) : undefined });

  /* ================================================================== les choix, mémorisés */
  function lireChoix() {
    try { return JSON.parse(localStorage.getItem(CLE_CHOIX) || "{}") || {}; } catch (e) { return {}; }
  }
  const modeChoisi = () => ($("#enr-mode .actif") || {}).dataset?.mode || "onglet";
  const ecrireChoix = (choix) => {
    try { localStorage.setItem(CLE_CHOIX, JSON.stringify(choix)); }
    catch (e) { /* stockage indisponible : les choix ne se souviennent pas, rien de grave */ }
  };
  // Le mode et la case se gardent toujours, en fusion avec ce qui est déjà mémorisé.
  function garderChoix() { ecrireChoix({ ...lireChoix(), mode: modeChoisi(), bulle: $("#enr-bulle").checked }); }
  // Un appareil ne se garde que si la liste des appareils est remplie : un menu encore vide vaut "", et ce vide ne
  // veut pas dire « Aucune caméra ». Seul le choix de l'utilisateur dans le menu écrit AUCUNE.
  function garderAppareil(cle, valeur) {
    if (S.listes && valeur) ecrireChoix({ ...lireChoix(), [cle]: valeur });
  }

  /* ================================================================== le panneau de départ */
  function montrerMessage(texte) {
    const m = $("#enr-message");
    m.textContent = texte || "";
    m.hidden = !texte;
  }

  function phraseAppareil(e) {
    const nom = e && e.name;
    if (nom === "NotAllowedError" || nom === "SecurityError") return MSG.droit;
    if (nom === "NotReadableError") return MSG.pris;
    if (nom === "NotFoundError" || nom === "OverconstrainedError") return MSG.absent;
    return MSG.appareil;
  }

  function appliquerMode(mode) {
    for (const b of document.querySelectorAll("#enr-mode button")) b.classList.toggle("actif", b.dataset.mode === mode);
    $("#enr-bulle-etiquette").hidden = mode === "camera";   // en caméra seule, la caméra EST l'image
    activerLancer();
  }

  // « Lancer » n'est actif que si l'aperçu tourne (appareils ouverts) ; en caméra seule, il faut une caméra.
  function activerLancer() {
    const lancer = $("#enr-lancer");
    const sansCamera = modeChoisi() === "camera" && !$("#enr-camera").value;
    lancer.disabled = !S.apercu || !!S.prise || sansCamera;
    if (S.apercu && sansCamera && !S.prise) montrerMessage(MSG.cameraRequise);
    else if ($("#enr-message").textContent === MSG.cameraRequise) montrerMessage("");
  }

  function remplirMenus(infos, choix) {
    const cameras = infos.filter((d) => d.kind === "videoinput" && d.deviceId);
    const micros = infos.filter((d) => d.kind === "audioinput" && d.deviceId);
    const menuCamera = $("#enr-camera"), menuMicro = $("#enr-micro");
    menuCamera.innerHTML = "";
    menuCamera.append(new Option("Aucune caméra", ""));
    cameras.forEach((d, i) => menuCamera.append(new Option(d.label || `Caméra ${i + 1}`, d.deviceId)));
    menuMicro.innerHTML = "";
    micros.forEach((d, i) => menuMicro.append(new Option(d.label || `Micro ${i + 1}`, d.deviceId)));
    // La caméra : celle de la dernière fois, sinon la première qui n'est ni OBS ni « virtual » (jamais la caméra
    // virtuelle d'OBS par défaut) ; s'il n'y en a pas d'autre, aucune. Une valeur vide, écrite par une ancienne version,
    // ne vaut pas « Aucune caméra » : seul AUCUNE le dit.
    const existe = (liste, id) => liste.some((d) => d.deviceId === id);
    if (choix.camera === AUCUNE) menuCamera.value = "";
    else if (choix.camera && existe(cameras, choix.camera)) menuCamera.value = choix.camera;
    else {
      const bonne = cameras.find((d) => !/obs|virtual/i.test(d.label || ""));
      menuCamera.value = bonne ? bonne.deviceId : "";
    }
    menuMicro.value = choix.micro && existe(micros, choix.micro) ? choix.micro : (micros[0] || {}).deviceId || "";
    S.listes = true;
    return { cameras, micros };
  }

  // Les menus et l'aperçu : un getUserMedia sans choix débloque les noms des appareils, puis on les liste.
  async function preparerAppareils(jeton, choix) {
    let erreur = null;
    try {
      const flux = await navigator.mediaDevices.getUserMedia({ audio: true, video: true });
      flux.getTracks().forEach((t) => t.stop());
    } catch (e) { erreur = e; }
    if (jeton !== S.jeton) return;
    let infos = [];
    try { infos = await navigator.mediaDevices.enumerateDevices(); } catch (e) { /* liste vide */ }
    if (jeton !== S.jeton) return;
    remplirMenus(infos, choix);
    // Sans le droit, rien ne peut s'ouvrir. Pour toute autre erreur (caméra prise par OBS, absente), on essaie quand
    // même l'aperçu avec les appareils choisis : celui que Chrome a pris par défaut n'est pas forcément le nôtre. Il
    // pose son propre message s'il échoue (et, sans aucune caméra, il s'ouvre sans : c'est « Aucune caméra »).
    if (erreur && erreur.name === "NotAllowedError") return montrerMessage(phraseAppareil(erreur));
    await ouvrirApercu();
  }

  function libererApercu() {
    const a = S.apercu;
    S.apercu = null;
    $("#enr-jauge-micro").style.width = "0";
    $("#enr-apercu").srcObject = null;
    if (!a) return;
    clearInterval(a.minuteur);
    if (a.flux) a.flux.getTracks().forEach((t) => t.stop());
    a.ctx.close().catch(() => {});
  }

  // L'aperçu : la caméra et le micro choisis, ouverts avec les réglages de la prise. Lancer les reprend tels quels.
  async function ouvrirApercu() {
    libererApercu();
    const jeton = ++S.jeton;
    $("#enr-lancer").disabled = true;
    const camera = $("#enr-camera").value, micro = $("#enr-micro").value;
    if (!micro) return montrerMessage(MSG.absent);
    let flux;
    try {
      flux = await navigator.mediaDevices.getUserMedia({
        audio: { deviceId: { exact: micro }, echoCancellation: true, noiseSuppression: true },
        video: camera ? { deviceId: { exact: camera }, width: { ideal: 1920, max: 1920 }, height: { ideal: 1080, max: 1080 }, frameRate: { ideal: 30, max: 30 } } : false,
      });
    } catch (e) { return jeton === S.jeton ? montrerMessage(phraseAppareil(e)) : undefined; }
    if (jeton !== S.jeton) { flux.getTracks().forEach((t) => t.stop()); return; }
    const ctx = new AudioContext();
    ctx.resume().catch(() => {});
    const analyseur = ctx.createAnalyser();
    analyseur.fftSize = 1024;
    ctx.createMediaStreamSource(new MediaStream(flux.getAudioTracks())).connect(analyseur);
    const tampon = new Float32Array(analyseur.fftSize);
    const jauge = $("#enr-jauge-micro");
    const minuteur = setInterval(() => remplirJauge(jauge, pic(analyseur, tampon)), 80);
    S.apercu = { flux, ctx, minuteur };
    const lecteur = $("#enr-apercu");
    lecteur.srcObject = camera ? new MediaStream(flux.getVideoTracks()) : null;
    lecteur.play().catch(() => {});
    montrerMessage("");
    activerLancer();
  }

  async function verifierDisque() {
    const note = $("#enr-disque");
    note.hidden = true;
    try {
      const { libre } = await api("/api/disque");
      if (libre < SEUIL_DISQUE) {
        note.textContent = `Il reste moins de 5 Go sur le disque (environ ${Math.floor(libre / OCTETS_PAR_SECONDE / 60)} minutes d'enregistrement).`;
        note.hidden = false;
      }
    } catch (e) { /* le disque n'est qu'un avertissement */ }
  }

  function remettreQuestions() {
    $("#enr-son").hidden = true;
    $("#enr-demarrer").hidden = true;
    $("#enr-lancement").hidden = false;
  }

  async function ouvrir(id) {
    if (S.prise) return toast(MSG.deja);
    S.id = id;
    S.listes = false;
    const choix = lireChoix();
    $("#enr-bulle").checked = choix.bulle !== false;
    appliquerMode(["onglet", "ecran", "camera"].includes(choix.mode) ? choix.mode : "onglet");
    montrerMessage("");
    remettreQuestions();
    $("#enr-lancer").disabled = true;
    $("#panneau-enregistrer").hidden = false;
    verifierDisque();
    const jeton = ++S.jeton;
    await preparerAppareils(jeton, choix);
  }

  function fermerPanneau() {
    S.jeton++;                       // rend caduque toute ouverture d'appareil encore en route
    libererApercu();
    $("#panneau-enregistrer").hidden = true;
  }

  /* ================================================================== le son : un mélange, des jauges */
  function pic(analyseur, tampon) {
    analyseur.getFloatTimeDomainData(tampon);
    let m = 0;
    for (const v of tampon) m = Math.max(m, Math.abs(v));
    return m;
  }
  // Le pic en dB, ramené de -60 dB (vide) à 0 dB (plein) ; orange au-dessus de -12 dB, rouge près de 0.
  function remplirJauge(el, crete) {
    if (!el) return;
    const db = crete > 0 ? 20 * Math.log10(crete) : -90;
    el.style.width = `${Math.max(0, Math.min(100, ((db + 60) / 60) * 100))}%`;
    el.classList.toggle("chaud", db > -12 && db <= -3);
    el.classList.toggle("sature", db > -3);
  }

  // micro (gain 1) et son partagé (gain 0,5) → compresseur → limiteur → une piste audio. Valeurs de départ : à juger
  // à l'oreille sur un vrai enregistrement.
  function monterSon(p) {
    const ctx = new AudioContext({ sampleRate: 48000 });
    ctx.resume().catch(() => {});
    const sortie = ctx.createMediaStreamDestination();
    const compresseur = ctx.createDynamicsCompressor();
    compresseur.threshold.value = -18; compresseur.ratio.value = 4; compresseur.attack.value = 0.003; compresseur.release.value = 0.25;
    const limiteur = ctx.createDynamicsCompressor();
    limiteur.threshold.value = -3; limiteur.knee.value = 0; limiteur.ratio.value = 20; limiteur.attack.value = 0.001; limiteur.release.value = 0.1;
    compresseur.connect(limiteur);
    limiteur.connect(sortie);
    const source = (flux, gain) => {
      const src = ctx.createMediaStreamSource(new MediaStream(flux.getAudioTracks()));
      const g = ctx.createGain();
      g.gain.value = gain;
      src.connect(g);
      g.connect(compresseur);
      const analyseur = ctx.createAnalyser();     // la jauge lit la source avant son gain
      analyseur.fftSize = 1024;
      src.connect(analyseur);
      return analyseur;
    };
    p.son = {
      ctx, sortie,
      voix: source(p.appareils, 1.0),
      partage: p.partage && p.partage.getAudioTracks().length ? source(p.partage, 0.5) : null,
      tampon: new Float32Array(1024),
    };
  }

  /* ================================================================== les commandes (fenêtre flottante ou repli) */
  // La même construction pour la fenêtre Picture-in-Picture (autre document) et pour la barre de la page.
  function construireCommandes(doc, parent, p) {
    const el = (tag, classe, texte) => {
      const n = doc.createElement(tag);
      if (classe) n.className = classe;
      if (texte != null) n.textContent = texte;
      return n;
    };
    const jauge = (nom) => {
      const ligne = el("div", "jauge");
      const remplissage = doc.createElement("i");
      const piste = el("div", "jauge-piste");
      piste.append(remplissage);
      ligne.append(el("b", null, nom), piste);
      return { ligne, remplissage };
    };
    const racine = el("div", "cmd");
    const haut = el("div", "cmd-haut");
    const compte = el("div", "cmd-compte");
    compte.hidden = true;
    const temps = el("div", "cmd-temps", "Préparation…");
    haut.append(compte, temps);
    const boutons = el("div", "cmd-boutons");
    const pause = el("button", "bouton petit", "Pause");
    pause.type = "button";
    pause.dataset.act = "pause";
    pause.onclick = () => basculerPause(p);
    const arret = el("button", "bouton petit arret", "Arrêter");
    arret.type = "button";
    arret.dataset.act = "arret";
    arret.onclick = () => (p.phase === "compte" || p.phase === "depart" ? annulerAvantDepart(p, null) : arreter(p));
    boutons.append(pause, arret);
    const voix = jauge("Voix");
    const jauges = el("div", "cmd-jauges");
    jauges.append(voix.ligne);
    let vsl = null;
    if (p.mode !== "camera") {
      vsl = jauge(p.mode === "ecran" ? "Mac" : "VSL");
      jauges.append(vsl.ligne);
    }
    const alerte = el("p", "cmd-alerte");
    alerte.hidden = true;
    racine.append(haut, boutons, jauges, alerte);
    let camera = null;
    const videoCamera = (classe) => {
      const v = el("video", classe);
      v.muted = true; v.autoplay = true; v.playsInline = true;
      v.srcObject = new MediaStream(p.appareils.getVideoTracks());
      v.play().catch(() => {});
      return v;
    };
    // En écran entier, la caméra vit dans la fenêtre flottante (rognée en rond), filmée avec l'écran.
    if (p.mode === "ecran" && p.avecCamera && p.choix.bulle && doc !== document) {
      camera = videoCamera("cmd-camera");
      racine.append(camera);
    }
    // En caméra seule, l'utilisateur voit son cadre en haut des commandes (fenêtre ou barre) : rien de cela n'est filmé.
    if (p.mode === "camera") {
      camera = videoCamera("cmd-camera entiere");
      racine.prepend(camera);
    }
    parent.append(racine);
    return { racine, compte, temps, pause, arret, alerte, voix: voix.remplissage, vsl: vsl && vsl.remplissage, camera };
  }

  function majCommandes(p) {
    const u = p.ui;
    if (!u) return;
    const phase = p.phase;
    u.compte.hidden = phase !== "compte";
    u.temps.hidden = phase === "compte";
    u.pause.hidden = !(phase === "enregistre" || phase === "pause");
    u.pause.textContent = phase === "pause" ? "Reprendre" : "Pause";
    u.pause.disabled = phase === "arret";
    u.arret.hidden = phase === "arret";
    u.arret.textContent = phase === "compte" || phase === "depart" ? "Annuler" : "Arrêter";
    if (phase === "enregistre") u.temps.textContent = `● ${mmss(duree(p))}`;
    else if (phase === "pause") u.temps.textContent = `Pause ${mmss(duree(p))}`;
    else if (phase === "arret") u.temps.textContent = `■ ${mmss(duree(p))}`;
    else if (phase === "depart") u.temps.textContent = "Préparation…";
    const retard = tailleFile(p) > FILE_EN_RETARD || p.retardFinir;
    const message = retard ? MSG.retard : (phase === "arret" ? MSG.derniers : "");
    u.alerte.textContent = message;
    u.alerte.hidden = !message;
  }

  const duree = (p) => (p.accumule || 0) + (p.phase === "enregistre" && p.reprise != null ? performance.now() - p.reprise : 0);
  const tailleFile = (p) => Math.max(0, ...p.pistes.map((x) => x.file.length));

  function afficherCompte(p, n) {
    if (p.ui && p.fenetre) {
      p.ui.compte.textContent = String(n);
    } else {
      let c = $("#compte-page");
      if (!c) {
        c = document.createElement("div");
        c.id = "compte-page";
        c.className = "compte-page";
        document.body.append(c);
      }
      c.textContent = String(n);
    }
  }

  // Le repli : une barre fixe en bas de la page, quand la fenêtre flottante manque, est refusée ou a été fermée.
  function montrerBarre(p) {
    if (p.barre) return;
    const barre = document.createElement("div");
    barre.id = "barre-enregistrement";
    barre.className = "barre-enr";
    document.body.append(barre);
    p.barre = barre;
    p.ui = construireCommandes(document, barre, p);
    majCommandes(p);
  }

  async function ouvrirFenetre(p) {
    if (!window.documentPictureInPicture) return null;
    try {
      const f = await window.documentPictureInPicture.requestWindow({ width: 260, height: p.mode === "camera" ? 360 : 300 });
      const lien = f.document.createElement("link");
      lien.rel = "stylesheet";
      lien.href = `${location.origin}/static/style.css`;
      f.document.head.append(lien);
      f.document.title = "Analyse VSL : enregistrement";
      f.document.body.className = "pip";
      f.addEventListener("pagehide", () => fenetreFermee(p, f));
      return f;
    } catch (e) { return null; }
  }

  // L'utilisateur ferme la fenêtre flottante : la prise continue, les commandes passent dans la page.
  function fenetreFermee(p, f) {
    if (p.fenetre !== f) return;     // fermée par nous (fin de prise) : rien à faire
    p.fenetre = null;
    p.ui = null;
    if (S.prise !== p || p.phase === "fin") return;
    montrerBarre(p);
    placerBulle(p);
  }

  /* ================================================================== la bulle caméra */
  function glisser(bulle) {
    bulle.addEventListener("pointerdown", (e) => {
      bulle.setPointerCapture(e.pointerId);
      const r = bulle.getBoundingClientRect();
      const dx = e.clientX - r.left, dy = e.clientY - r.top;
      bulle.classList.add("glisse");
      const bouge = (m) => {
        bulle.style.left = `${Math.min(Math.max(0, m.clientX - dx), window.innerWidth - r.width)}px`;
        bulle.style.top = `${Math.min(Math.max(0, m.clientY - dy), window.innerHeight - r.height)}px`;
        bulle.style.right = "auto";
        bulle.style.bottom = "auto";
      };
      const fin = () => {
        bulle.classList.remove("glisse");
        bulle.removeEventListener("pointermove", bouge);
        bulle.removeEventListener("pointerup", fin);
        bulle.removeEventListener("pointercancel", fin);
      };
      bulle.addEventListener("pointermove", bouge);
      bulle.addEventListener("pointerup", fin);
      bulle.addEventListener("pointercancel", fin);
    });
  }

  // En onglet : un rond déplaçable dans la page, filmé avec elle. En écran : dans la fenêtre flottante ; le rond de
  // la page ne sert qu'au repli (fenêtre absente ou fermée). En caméra seule : pas de bulle.
  function placerBulle(p) {
    const voulue = p.choix.bulle && p.avecCamera && (p.mode === "onglet" || (p.mode === "ecran" && !p.fenetre));
    if (voulue && !p.bulle) {
      const bulle = document.createElement("div");
      bulle.className = "bulle-camera";
      const v = document.createElement("video");
      v.muted = true; v.autoplay = true; v.playsInline = true;
      v.srcObject = new MediaStream(p.appareils.getVideoTracks());
      bulle.append(v);
      document.body.append(bulle);
      v.play().catch(() => {});
      glisser(bulle);
      p.bulle = bulle;
    } else if (!voulue && p.bulle) {
      p.bulle.remove();
      p.bulle = null;
    }
  }

  /* ================================================================== le lancement */
  function nouvellePrise(choix) {
    return {
      id: S.id, mode: choix.mode, choix, avecCamera: choix.mode !== "camera" && !!choix.camera,
      phase: "depart", n: null, principale: null, partage: null, appareils: null, son: null,
      pistes: [], fenetre: null, barre: null, ui: null, bulle: null, minuteurs: [], vivantId: null, worker: null, workerUrl: null, vivantEnCours: false,
      accumule: 0, reprise: null, abandon: false, partageFerme: false, retardFinir: false, fileMax: 0, question: null,
    };
  }

  function demanderPartage(mode) {
    const md = navigator.mediaDevices;
    if (mode === "onglet") {
      return md.getDisplayMedia({
        video: VIDEO, audio: true, preferCurrentTab: true, selfBrowserSurface: "include",
        surfaceSwitching: "exclude", systemAudio: "exclude",
      });
    }
    return md.getDisplayMedia({
      video: { ...VIDEO, displaySurface: "monitor" }, audio: true, systemAudio: "include", monitorTypeSurfaces: "include",
    });
  }

  // Une question posée dans le panneau (son manquant, « Démarrer ») : rend true au clic « oui », false à « Annuler »
  // ou quand le partage s'arrête pendant l'attente.
  function poser(p, zone, bouton, refus) {
    return new Promise((resolve) => {
      $("#enr-lancement").hidden = true;
      $(zone).hidden = false;
      const fini = (reponse) => {
        $(zone).hidden = true;
        $(bouton).onclick = null;
        if (refus) $(refus).onclick = null;
        p.question = null;
        resolve(reponse);
      };
      p.question = () => fini(false);
      $(bouton).onclick = () => fini(true);
      if (refus) $(refus).onclick = () => fini(false);
    });
  }

  // Revient au panneau de départ, prêt pour un nouvel essai : tout ce que la prise avait ouvert est fermé.
  async function repli(p, message) {
    fermerTout(p);
    remettreQuestions();
    await ouvrirApercu();
    if (message) montrerMessage(message);
  }

  async function lancer() {
    if (S.prise || !S.apercu) return;
    const choix = { mode: modeChoisi(), camera: $("#enr-camera").value, micro: $("#enr-micro").value, bulle: $("#enr-bulle").checked };
    garderChoix();
    garderAppareil("camera", choix.camera);      // « Aucune caméra » ne se garde que par le choix explicite du menu
    garderAppareil("micro", choix.micro);
    if (typeof MediaRecorder === "undefined" || !MediaRecorder.isTypeSupported(TYPE_MP4)) return montrerMessage(MSG.mp4);
    if (choix.mode === "camera" && !choix.camera) return montrerMessage(MSG.cameraRequise);
    montrerMessage("");
    const p = S.prise = nouvellePrise(choix);
    $("#enr-lancer").disabled = true;
    try {
      // Le partage d'abord : c'est lui qui a besoin du clic de l'utilisateur.
      if (choix.mode !== "camera") {
        try { p.partage = await demanderPartage(choix.mode); }
        catch (e) { return await repli(p, e && e.name === "NotAllowedError" ? MSG.partageRefuse : MSG.partageEchec); }
        const image = p.partage.getVideoTracks()[0];
        if (!image) return await repli(p, MSG.partageEchec);
        image.addEventListener("ended", () => finDuPartage(p));
      }
      // Les appareils de l'aperçu passent à la prise : mêmes réglages, pas de seconde ouverture qui pourrait échouer.
      p.appareils = S.apercu.flux;
      S.apercu.flux = null;
      libererApercu();
      monterSon(p);
      if (p.partageFerme) return await repli(p, MSG.partageFerme);

      // Le son manquant se dit avant le compte à rebours, avec le geste à faire.
      if (p.partage && !p.partage.getAudioTracks().length) {
        const texte = choix.mode === "onglet" ? MSG.sonOnglet : MSG.sonEcran;
        $("#enr-son-texte").textContent = texte;
        const suite = await poser(p, "#enr-son", "#enr-son-oui", "#enr-son-non");
        if (!suite || p.partageFerme) return await repli(p, p.partageFerme ? MSG.partageFerme : null);
      }

      // La fenêtre flottante ne s'ouvre que sous un geste : si Chrome n'en compte plus (le choix du partage a pris
      // trop de temps), un bouton « Démarrer » redonne le clic.
      if (!(navigator.userActivation && navigator.userActivation.isActive)) {
        const suite = await poser(p, "#enr-demarrer", "#enr-demarrer-bouton", null);
        if (!suite || p.partageFerme) return await repli(p, p.partageFerme ? MSG.partageFerme : null);
      }
      const fenetre = await ouvrirFenetre(p);
      if (S.prise !== p) { if (fenetre) fenetre.close(); return; }
      p.fenetre = fenetre;
      if (fenetre) p.ui = construireCommandes(fenetre.document, fenetre.document.body, p);
      majCommandes(p);

      // Puis la prise existe côté serveur. Un refus (une autre prise tourne, le disque) : rien ne démarre.
      const pistes = choix.mode === "camera" ? ["camera-seule"] : (p.avecCamera ? ["ecran", "camera"] : ["ecran"]);
      let reponse;
      try {
        reponse = await api(url(p.id), { method: "POST", headers: JSON_ENTETES, body: JSON.stringify({ mode: choix.mode, pistes }) });
      } catch (e) { return await repli(p, phraseErreur(e)); }
      p.n = reponse.video.n;
      p.principale = reponse.video.principale;
      if (S.prise !== p) return await jeterPriseVide(p.id, p.n);     // annulée pendant la requête
      if (p.partageFerme) return await annulerAvantDepart(p, MSG.partageFerme);
      recharger();                                                   // la liste montre déjà la prise, « En cours »
      demarrerVivant(p);
      fermerPanneau();
      if (!p.fenetre) montrerBarre(p);
      placerBulle(p);
      await compteARebours(p);
    } catch (e) {
      console.error(e);
      if (S.prise === p && p.phase === "depart") await repli(p, MSG.generique);
      else if (S.prise === p) abandonner(p, MSG.generique);
    }
  }

  async function compteARebours(p) {
    p.phase = "compte";
    majCommandes(p);
    for (let n = 3; n >= 1; n--) {
      afficherCompte(p, n);
      await dormir(1000);
      if (p.phase !== "compte" || S.prise !== p) return;
    }
    const c = $("#compte-page");
    if (c) c.remove();
    demarrerEnregistreurs(p);
  }

  /* ================================================================== l'enregistrement */
  function ajouterPiste(p, nom, flux) {
    const rec = new MediaRecorder(flux, {
      mimeType: TYPE_MP4, videoBitsPerSecond: DEBIT[nom], audioBitsPerSecond: DEBIT_SON,
      // Sans cette option, le MP4 de Chrome ne livre un morceau que toutes les 5 s environ, quel que soit `start(1000)`.
      videoKeyFrameIntervalDuration: MORCEAU_MS,
    });
    const piste = { nom, rec, file: [], ajoutes: 0, envoi: false };
    rec.ondataavailable = (e) => {
      if (p.abandon || !e.data || !e.data.size) return;
      piste.file.push({ i: piste.ajoutes++, blob: e.data });
      p.fileMax = Math.max(p.fileMax, piste.file.length);
      majCommandes(p);
      pomper(p, piste);
    };
    rec.onerror = () => { if (p.phase === "enregistre" || p.phase === "pause") arreter(p); };
    p.pistes.push(piste);
  }

  function demarrerEnregistreurs(p) {
    try {
      const audio = p.son.sortie.stream.getAudioTracks()[0];
      const image = p.partage ? p.partage.getVideoTracks()[0] : p.appareils.getVideoTracks()[0];
      ajouterPiste(p, p.principale, new MediaStream([image, audio]));
      // La caméra seule avec la voix seule (sans la VSL), pour le montage.
      if (p.avecCamera) ajouterPiste(p, "camera", new MediaStream([p.appareils.getVideoTracks()[0], p.appareils.getAudioTracks()[0]]));
      for (const piste of p.pistes) piste.rec.start(MORCEAU_MS);
    } catch (e) {
      console.error(e);
      return abandonner(p, MSG.generique);
    }
    p.phase = "enregistre";
    p.reprise = performance.now();
    majCommandes(p);
    p.minuteurs.push(setInterval(() => majCommandes(p), 250));
    p.minuteurs.push(setInterval(() => majJauges(p), 80));
  }

  function majJauges(p) {
    if (!p.ui || !p.son) return;
    remplirJauge(p.ui.voix, pic(p.son.voix, p.son.tampon));
    if (p.ui.vsl) remplirJauge(p.ui.vsl, p.son.partage ? pic(p.son.partage, p.son.tampon) : 0);
  }

  function basculerPause(p) {
    if (p.phase === "enregistre") {
      p.pistes.forEach((x) => { try { x.rec.pause(); } catch (e) { /* déjà en pause */ } });
      p.accumule += performance.now() - p.reprise;
      p.reprise = null;
      p.phase = "pause";
    } else if (p.phase === "pause") {
      p.pistes.forEach((x) => { try { x.rec.resume(); } catch (e) { /* déjà repartie */ } });
      p.reprise = performance.now();
      p.phase = "enregistre";
    }
    majCommandes(p);
  }

  /* ================================================================== l'envoi */
  // Un morceau à la fois par piste, dans l'ordre. Un morceau reçu sort de la file aussitôt ; réseau coupé ou 5xx : le
  // même morceau repart dans 2 s ; tout 4xx arrête la prise (le renvoyer ne changerait rien).
  async function pomper(p, piste) {
    if (piste.envoi) return;
    piste.envoi = true;
    try {
      while (piste.file.length && !p.abandon) {
        const morceau = piste.file[0];
        let r;
        try {
          r = await appeler(url(p.id, p.n, `/${piste.nom}?i=${morceau.i}`), { method: "PUT", body: morceau.blob });
        } catch (e) { await dormir(RENVOI_MS); majCommandes(p); continue; }
        if (r.ok) {
          const j = await r.json().catch(() => ({}));
          piste.file.shift();
          // « suivant » : le prochain indice que le serveur attend. Ce qu'il a déjà reçu n'a plus à repartir.
          while (piste.file.length && piste.file[0].i < j.suivant) piste.file.shift();
          majCommandes(p);
          continue;
        }
        if (r.status >= 500) { await dormir(RENVOI_MS); majCommandes(p); continue; }
        const j = await r.json().catch(() => ({}));
        return abandonner(p, j.erreur || `Erreur ${r.status}`);
      }
    } finally { piste.envoi = false; }
  }

  // Le signe de vie part toutes les 5 s, et son rythme vient d'un Worker : Chrome bride les minuteurs d'un onglet
  // caché (un réveil par minute après 5 minutes), pas ceux d'un Worker, alors que le serveur termine une prise muette
  // depuis 60 s. Sans Worker possible, le minuteur de la page fait le travail.
  const CODE_BATTEMENT = `let t = null; onmessage = (e) => { clearInterval(t); if (e.data === "stop") close(); else t = setInterval(() => postMessage(1), e.data); };`;
  function demarrerVivant(p) {
    const battre = () => signalerVie(p);
    const minuteur = () => { p.vivantId = setInterval(battre, VIVANT_MS); };
    try {
      p.workerUrl = URL.createObjectURL(new Blob([CODE_BATTEMENT], { type: "text/javascript" }));
      const w = new Worker(p.workerUrl);
      w.onmessage = battre;
      w.onerror = () => { if (p.worker === w) { p.worker = null; w.terminate(); minuteur(); } };
      w.postMessage(VIVANT_MS);
      p.worker = w;
    } catch (e) { minuteur(); }
  }

  async function signalerVie(p) {
    if (p.vivantEnCours) return;
    p.vivantEnCours = true;
    try {
      const r = await appeler(url(p.id, p.n, "/vivant"), { method: "POST" });
      // Pendant l'arrêt, `finir` tient le verrou du serveur le temps de remettre la vidéo en forme : un `vivant` en
      // attente répond 409 juste après, et ce refus n'est pas celui de la prise. La réponse de `finir` tranche.
      if (r.status >= 400 && r.status < 500 && p.phase !== "arret") {
        const j = await r.json().catch(() => ({}));
        abandonner(p, j.erreur || `Erreur ${r.status}`);
      }
    } catch (e) { /* le serveur ne répond pas : le battement suivant réessaie */ }
    finally { p.vivantEnCours = false; }
  }

  /* ================================================================== l'arrêt */
  // Le partage s'arrête (l'utilisateur a cliqué « Arrêter le partage » dans Chrome, ou fermé l'onglet partagé).
  function finDuPartage(p) {
    if (S.prise !== p) return;
    if (p.phase === "depart") { p.partageFerme = true; if (p.question) p.question(); }
    else if (p.phase === "compte") annulerAvantDepart(p, MSG.partageFerme);
    else if (p.phase === "enregistre" || p.phase === "pause") arreter(p);
  }

  const arreterEnregistreur = (piste) => new Promise((resolve) => {
    if (piste.rec.state === "inactive") return resolve();
    piste.rec.addEventListener("stop", () => resolve(), { once: true });
    try { piste.rec.stop(); } catch (e) { resolve(); }
    setTimeout(resolve, 10_000);
  });

  // Caméra, micro et partage : la lumière de la caméra s'éteint et le bandeau de partage de Chrome disparaît.
  function fermerAppareils(p) {
    for (const flux of [p.partage, p.appareils]) if (flux) flux.getTracks().forEach((t) => t.stop());
  }

  // Les enregistreurs s'arrêtent ensemble ; dès qu'ils ont rendu leur dernier morceau (il est dans la file), les
  // appareils se ferment, car rien d'autre ne sortira d'eux. Puis la file se vide et le serveur remet la vidéo en
  // forme (`finir`) : la file ne dépend plus que du réseau.
  async function arreter(p) {
    if (S.prise !== p || p.abandon || !(p.phase === "enregistre" || p.phase === "pause")) return;
    if (p.phase === "enregistre") { p.accumule += performance.now() - p.reprise; p.reprise = null; }
    p.phase = "arret";
    majCommandes(p);
    await Promise.all(p.pistes.map(arreterEnregistreur));
    fermerAppareils(p);
    while (!p.abandon && p.pistes.some((x) => x.file.length || x.envoi)) await dormir(100);
    if (p.abandon) return;
    const video = await finirSurServeur(p);
    if (!video || p.abandon) return;
    const id = p.id;
    fermerTout(p);
    revoir(id, video);
    recharger();
  }

  async function finirSurServeur(p) {
    for (;;) {
      if (p.abandon) return null;
      let r;
      try { r = await appeler(url(p.id, p.n, "/finir"), { method: "POST" }, 0); }
      catch (e) { p.retardFinir = true; majCommandes(p); await dormir(RENVOI_MS); continue; }
      if (r.status >= 500) { p.retardFinir = true; majCommandes(p); await dormir(RENVOI_MS); continue; }
      const j = await r.json().catch(() => ({}));
      if (r.ok) return j.video;
      abandonner(p, j.erreur || `Erreur ${r.status}`);
      return null;
    }
  }

  // Le serveur a refusé (4xx) : la prise s'arrête ici, ce qui a été reçu reste. On demande quand même à le finir (sans
  // attendre) pour qu'il ne reste pas « en cours », puis le message du serveur s'affiche tel quel.
  function abandonner(p, message) {
    if (p.abandon || S.prise !== p) return;
    p.abandon = true;
    const { id, n } = p;
    fermerTout(p);
    if (n != null) appeler(url(id, n, "/finir"), { method: "POST" }, 0).catch(() => {});
    toast(message, null, 10_000);
    recharger();
  }

  // Annulée avant le premier morceau (« Annuler », ou le partage s'arrête pendant le 3-2-1) : la prise vide est finie
  // puis supprimée (on ne supprime jamais une prise encore « en cours »), et on revient au panneau de départ.
  async function annulerAvantDepart(p, message) {
    if (S.prise !== p || p.abandon || !(p.phase === "depart" || p.phase === "compte")) return;
    p.abandon = true;
    const { id, n } = p;
    await repli(p, message);
    if (n != null) await jeterPriseVide(id, n);
  }

  // Finie d'abord (ce n'est plus « en cours »), puis supprimée : le serveur ne refuse pas de supprimer une prise en cours.
  async function jeterPriseVide(id, n) {
    try {
      const r = await appeler(url(id, n, "/finir"), { method: "POST" }, 0);
      if (r.ok) await appeler(url(id, n), { method: "DELETE" });
    } catch (e) { /* la prise vide se périme toute seule */ }
    recharger();
  }

  // Tout ce que la prise a ouvert : minuteurs, enregistreurs, caméra, micro, partage, son, fenêtre, barre, bulle.
  function fermerTout(p) {
    p.phase = "fin";
    p.minuteurs.forEach(clearInterval);
    clearInterval(p.vivantId);
    if (p.worker) { p.worker.terminate(); p.worker = null; }
    if (p.workerUrl) { URL.revokeObjectURL(p.workerUrl); p.workerUrl = null; }
    for (const x of p.pistes) {
      x.rec.ondataavailable = null;
      x.rec.onerror = null;
      try { if (x.rec.state !== "inactive") x.rec.stop(); } catch (e) { /* déjà arrêté */ }
    }
    fermerAppareils(p);
    if (p.son) p.son.ctx.close().catch(() => {});
    if (p.fenetre) {
      const f = p.fenetre;
      p.fenetre = null;
      try { f.close(); } catch (e) { /* déjà fermée */ }
    }
    for (const el of [p.barre, p.bulle, $("#compte-page")]) if (el) el.remove();
    p.barre = p.bulle = p.ui = null;
    if (S.prise === p) S.prise = null;
  }

  /* ================================================================== la revue */
  function fermerRevue() {
    const lecteur = $("#rev-lecteur");
    lecteur.pause();
    lecteur.removeAttribute("src");
    lecteur.load();
    $("#revue-video").hidden = true;
    S.revue = null;
  }

  // Une prise finie se lit ici. Rendue avec une erreur (la vidéo n'a pas pu être réparée, aucune image reçue), elle n'a
  // pas de lecteur : le message du serveur à sa place, et « Refaire » seulement s'il n'y a rien à garder. Une prise
  // irréparable qui a reçu des images (`brut`) a son fichier brut dans le dossier : « Refaire » l'effacerait, alors
  // que le message dit de ne pas la supprimer.
  // La VSL de l'analyse est mise en pause : sinon elle joue sous la revue et se superpose à la prise qu'on juge.
  function revoir(id, video) {
    const vsl = $("#video");
    if (vsl) vsl.pause();
    S.revue = { id, video };
    const erreur = video.erreur || "";
    const gardee = video.etat === "gardee";
    const brut = !!erreur && ((video.pistes || {})[video.principale] || {}).morceaux > 0;
    const lecteur = $("#rev-lecteur");
    lecteur.hidden = !!erreur;
    if (erreur) { lecteur.removeAttribute("src"); lecteur.load(); }
    else lecteur.src = `/media/${id}/videos/${video.n}/${video.principale}.mp4`;
    $("#rev-erreur").textContent = erreur;
    $("#rev-erreur").hidden = !erreur;
    $("#rev-champs").hidden = !!erreur || gardee;
    $("#rev-titre").value = video.titre || "";
    $("#rev-garder").hidden = !!erreur || gardee;
    $("#rev-refaire").hidden = gardee || brut;
    $("#rev-garder").disabled = false;
    $("#rev-refaire").disabled = false;
    confirmerRefaire().annuler();
    montrerRefaire();
    $("#revue-video").hidden = false;
  }

  async function garder() {
    const { id, video } = S.revue;
    const bouton = $("#rev-garder");
    bouton.disabled = true;
    try {
      await api(url(id, video.n), {
        method: "PUT", headers: JSON_ENTETES,
        body: JSON.stringify({ titre: $("#rev-titre").value, garder: true }),
      });
    } catch (e) {
      bouton.disabled = false;
      return toast(phraseErreur(e), null, 6000);
    }
    fermerRevue();
    toast("Vidéo gardée.");
    recharger();
  }

  // « Refaire » met la prise à la corbeille et rouvre le panneau d'enregistrement : deux clics, comme « Supprimer ».
  function montrerRefaire() {
    const b = $("#rev-refaire"), arme = confirmerRefaire().armee("refaire");
    b.classList.toggle("confirmer", arme);
    b.textContent = arme ? "Confirmer ?" : "Refaire";
  }

  async function refaire() {
    const verdict = confirmerRefaire().clic("refaire");
    if (verdict === "ignorer") return;
    if (verdict === "armer") {
      montrerRefaire();
      setTimeout(montrerRefaire, 3100);
      return;
    }
    montrerRefaire();
    const { id, video } = S.revue;
    $("#rev-refaire").disabled = true;
    try {
      await api(url(id, video.n), { method: "DELETE" });
    } catch (e) {
      $("#rev-refaire").disabled = false;
      return toast(phraseErreur(e), null, 6000);
    }
    fermerRevue();
    recharger();
    ouvrir(id);
  }

  /* ================================================================== la liste « Mes vidéos » */
  const BADGES = { enregistrement: ["En cours", "encours"], a_decider: ["À décider", "decider"], gardee: ["Gardée", "gardee"], interrompue: ["Interrompue", "interrompue"] };
  // Deux clics pour supprimer (ou refaire) : « Confirmer ? » reste 3 s, et un second clic avant 700 ms est ignoré (un
  // double clic de la main). Le délai et l'état armé vivent dans notes.js : un redessin de la liste relit `armee`.
  const lent = (fabrique) => { let x = null; return () => (x ||= fabrique()); };
  const confirmerPrise = lent(() => window.NotesVSL.confirmation());
  const confirmerRefaire = lent(() => window.NotesVSL.confirmation());
  const MSG_PRISE_SUPPRIMEE = "Vidéo supprimée, gardée 7 jours";
  const SUIVI_TRANSCRIPTION_MS = 2000;   // tant qu'une transcription tourne, la liste se relit à ce rythme

  const TRANSCRIPTION = "transcription.md";   // le fichier écrit par le serveur dans le dossier de la prise
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
  const dureeLongue = (secondes) => {
    const t = Math.max(0, Math.round(secondes || 0));
    return `${Math.floor(t / 60)} min ${String(t % 60).padStart(2, "0")}`;
  };
  const enMo = (octets) => (octets > 0 && octets < 1e5 ? "< 0,1 Mo" : `${((octets || 0) / 1e6).toFixed(1).replace(".", ",")} Mo`);
  const quand = (iso) => {
    const d = new Date(iso);
    return isNaN(d) ? "" : d.toLocaleString("fr-FR", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
  };

  // `uneEnCours` : une transcription tourne quelque part dans la liste (le serveur n'en lance qu'une à la fois).
  function carteVideo(v, uneEnCours) {
    const [libelle, classe] = BADGES[v.etat] || [v.etat, ""];
    const tr = window.TranscriptionPrises.etat(v, uneEnCours, Date.now());
    const enCoursDePrise = v.etat === "enregistrement";
    const lisible = !enCoursDePrise && !v.erreur;                    // un fichier à lire : ni en cours, ni sans image
    const actions = enCoursDePrise ? "" : `<div class="mv-actions">
        ${lisible ? '<button type="button" class="bouton petit" data-act="lire">Lire</button>' : ""}
        ${lisible && v.etat !== "gardee" ? '<button type="button" class="bouton petit principal" data-act="garder">Garder</button>' : ""}
        <button type="button" class="bouton petit fantome" data-act="renommer">Renommer</button>
        <button type="button" class="bouton petit fantome" data-act="dossier">Ouvrir le dossier</button>
        ${tr.bouton ? `<button type="button" class="bouton petit fantome" data-act="transcrire"${tr.desactive ? " disabled" : ""}>${tr.bouton}</button>` : ""}
        <button type="button" class="mv-suppr${confirmerPrise().armee(v.n) ? " confirmer" : ""}" data-act="supprimer">${confirmerPrise().armee(v.n) ? "Confirmer ?" : "Supprimer"}</button>
      </div>`;
    return `<article class="mv-carte" data-n="${v.n}">
      <div class="mv-vignette"><img src="/media/${esc(S.idListe)}/videos/${v.n}/vignette.jpg" alt=""></div>
      <div class="mv-corps">
        <div class="mv-tete"><div class="mv-titre">${esc(v.titre)}</div><span class="mv-badge ${classe}">${libelle}</span></div>
        <div class="mv-meta">${esc(dureeLongue(v.duree))} · ${enMo(v.taille)} · ${esc(quand(v.cree))}</div>
        ${v.erreur ? `<p class="mv-erreur">${esc(v.erreur)}</p>` : ""}
        ${actions}
        ${tr.texte ? `<p class="mv-transcription">${esc(tr.texte)}</p>` : ""}
        ${tr.erreur ? `<p class="mv-erreur">${esc(tr.erreur)}</p>` : ""}
        ${tr.lien ? `<p class="mv-transcription"><a href="/media/${esc(S.idListe)}/videos/${v.n}/${TRANSCRIPTION}" target="_blank" rel="noopener">Voir la transcription</a></p>` : ""}
      </div>
    </article>`;
  }

  // La liste, d'après S.videos : la plus récente en haut. Une vignette qui manque (prise sans image) laisse le fond sombre.
  function dessinerListe() {
    const liste = $("#liste-videos");
    if (!liste) return;
    const uneEnCours = window.TranscriptionPrises.unEnCours(S.videos);
    liste.innerHTML = S.videos.map((v) => carteVideo(v, uneEnCours)).join("");
    for (const img of liste.querySelectorAll("img")) img.addEventListener("error", () => { img.hidden = true; });
    $("#n-videos").textContent = S.videos.length;
    $("#vide-videos").hidden = S.videos.length > 0;
  }

  // `silencieux` : une relecture de fond (le suivi d'une transcription) qui rate ne montre pas de message, sinon un serveur
  // occupé en afficherait un toutes les 2 s. Rate-t-elle, le suivi reste programmé : une seule lecture manquée ne doit pas
  // laisser la carte figée sur « Transcription… » alors que c'est fini.
  async function chargerListe(silencieux = false) {
    const id = S.idListe;
    if (!id) return;
    const jeton = ++S.jetonListe;
    let reponse;
    try { reponse = await api(url(id)); }
    catch (e) {
      if (jeton === S.jetonListe) {
        if (!silencieux) toast(phraseErreur(e), null, 6000);
        suivreTranscription();
      }
      return;
    }
    if (jeton !== S.jetonListe || id !== S.idListe) return;          // une lecture plus récente, ou une autre analyse
    S.videos = reponse.videos.slice().sort((a, b) => b.n - a.n);
    dessinerListe();
    suivreTranscription();
  }

  // Tant qu'une transcription tourne, la liste se relit toute seule : la progression avance, et « Voir la transcription »
  // apparaît sans clic. Une seule relecture programmée à la fois ; pendant la saisie d'un titre elle attend (redessiner la
  // liste effacerait le champ). Une transcription finie ou en erreur n'en programme plus.
  function suivreTranscription() {
    if (S.suivi || !window.TranscriptionPrises.unEnCours(S.videos)) return;
    S.suivi = true;
    setTimeout(() => {
      S.suivi = false;
      if (S.renomme) suivreTranscription();
      else chargerListe(true);
    }, SUIVI_TRANSCRIPTION_MS);
  }

  // La page d'une analyse prête s'ouvre : sa liste se charge (celle d'une autre analyse est vidée d'abord).
  function monterListe(id) {
    if (S.idListe !== id) {
      S.idListe = id;
      S.videos = [];
      dessinerListe();
    }
    chargerListe();
  }
  function recharger() { chargerListe(); }

  // Une action de la liste : le serveur répond, puis la liste se relit, que l'action ait réussi ou non (un refus, ou une
  // prise qui n'existe plus, se voit alors tel que c'est sur le disque).
  async function agir(requete, apres) {
    try { await requete(); }
    catch (e) { toast(phraseErreur(e), null, 6000); recharger(); return false; }
    if (apres) apres();
    recharger();
    return true;
  }
  const changerPrise = (n, corps) => api(url(S.idListe, n), { method: "PUT", headers: JSON_ENTETES, body: JSON.stringify(corps) });

  // Le titre devient un champ, sur le modèle de `editerEnLigne` (app.js) : Entrée ou un clic ailleurs enregistre, Échap annule.
  function renommer(carte, prise) {
    const titre = $(".mv-titre", carte);
    const champ = document.createElement("input");
    champ.type = "text";
    champ.className = "mv-edition";
    champ.maxLength = 120;
    champ.value = prise.titre || "";
    titre.replaceWith(champ);
    champ.focus();
    champ.select();
    S.renomme = true;
    let fini = false;
    const finir = (garder) => {
      if (fini) return;
      fini = true;
      S.renomme = false;
      const v = champ.value.trim();
      if (garder && v && v !== prise.titre) agir(() => changerPrise(prise.n, { titre: v }));
      else dessinerListe();
    };
    champ.addEventListener("keydown", (e) => {
      e.stopPropagation();
      if (e.key === "Enter") { e.preventDefault(); finir(true); }
      if (e.key === "Escape") { e.preventDefault(); finir(false); }
    });
    champ.addEventListener("blur", () => finir(true));
  }

  // Les boutons « Supprimer » de la liste, d'après ce qui est armé (un seul à la fois).
  function montrerArmement() {
    for (const b of document.querySelectorAll('#liste-videos button[data-act="supprimer"]')) {
      const arme = confirmerPrise().armee(Number(b.closest(".mv-carte").dataset.n));
      b.classList.toggle("confirmer", arme);
      b.textContent = arme ? "Confirmer ?" : "Supprimer";
    }
  }

  // Supprimer met la prise à la corbeille (7 jours) : le toast propose de la remettre.
  function supprimer(bouton, n) {
    const verdict = confirmerPrise().clic(n);
    if (verdict === "ignorer") return;
    if (verdict === "armer") {
      montrerArmement();
      setTimeout(montrerArmement, 3100);
      return;
    }
    bouton.disabled = true;
    const id = S.idListe;
    let nom = null;
    agir(async () => { nom = (await api(url(id, n), { method: "DELETE" })).corbeille; },
      () => { if (nom) toast(MSG_PRISE_SUPPRIMEE, { libelle: "Annuler", faire: () => remettre(nom) }, 9000); });
  }

  // Whisper tourne dans un processus à part côté serveur ; la réponse rend la prise « en cours », et la liste se relit
  // ensuite (agir) puis se suit toute seule (suivreTranscription). Un refus (« une transcription tourne déjà… ») s'affiche tel quel.
  function transcrire(bouton, n) {
    bouton.disabled = true;
    agir(() => api(url(S.idListe, n, "/transcrire"), { method: "POST" }));
  }

  async function remettre(nom) {
    try {
      await api("/api/corbeille/restaurer", { method: "POST", headers: JSON_ENTETES, body: JSON.stringify({ nom }) });
    } catch (e) { toast(phraseErreur(e), null, 6000); }
    recharger();
  }

  function actionCarte(e) {
    const bouton = e.target.closest("button[data-act]");
    if (!bouton) return;
    const carte = bouton.closest(".mv-carte");
    const prise = S.videos.find((v) => v.n === Number(carte.dataset.n));
    if (!prise) return;
    switch (bouton.dataset.act) {
      case "lire": return revoir(S.idListe, prise);
      case "renommer": return renommer(carte, prise);
      case "supprimer": return supprimer(bouton, prise.n);
      case "transcrire": return transcrire(bouton, prise.n);
      case "dossier": return void api(url(S.idListe, prise.n, "/dossier"), { method: "POST" }).catch((e) => toast(phraseErreur(e), null, 6000));
      case "garder":
        bouton.disabled = true;
        return void agir(() => changerPrise(prise.n, { garder: true }), () => toast("Vidéo gardée."));
    }
  }

  /* ================================================================== l'interface publique */
  const enCours = () => !!S.prise;
  const etat = () => ({
    enCours: !!S.prise, file: S.prise ? tailleFile(S.prise) : 0, n: S.prise ? S.prise.n : null, mode: S.prise ? S.prise.mode : null,
    fileMax: S.prise ? S.prise.fileMax : 0, vivant: S.prise ? (S.prise.worker ? "worker" : "minuteur") : null,
  });

  function brancher(outils) {
    if (branche) return;
    branche = true;
    ({ api, toast, phraseErreur } = outils);
    for (const b of document.querySelectorAll("#enr-mode button")) {
      b.onclick = () => { appliquerMode(b.dataset.mode); garderChoix(); };
    }
    $("#enr-camera").onchange = () => {
      if (S.prise) return;
      const v = $("#enr-camera").value;
      garderAppareil("camera", v || AUCUNE);
      montrerMessage(""); activerLancer(); ouvrirApercu();
    };
    $("#enr-micro").onchange = () => { if (S.prise) return; garderAppareil("micro", $("#enr-micro").value); montrerMessage(""); ouvrirApercu(); };
    $("#enr-bulle").onchange = garderChoix;
    $("#enr-lancer").onclick = lancer;
    $("#enr-fermer").onclick = () => { if (!S.prise) fermerPanneau(); };
    $("#rev-garder").onclick = garder;
    $("#rev-refaire").onclick = refaire;
    $("#rev-fermer").onclick = () => { fermerRevue(); recharger(); };
    $("#liste-videos").addEventListener("click", actionCarte);
    window.addEventListener("beforeunload", (e) => {
      if (!enCours()) return;
      e.preventDefault();
      e.returnValue = "";
    });
  }

  window.Enregistreur = { brancher, ouvrir, enCours, revoir, etat, monterListe };
})();
