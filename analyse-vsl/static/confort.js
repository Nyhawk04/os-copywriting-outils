/* Les décisions du confort de travail, en fonctions pures (aucun écran, aucun réseau) : quelle touche la page laisse à la
   vidéo, quand le transcript défile, ce que la bibliothèque filtre et trie, comment Tab tourne dans une fenêtre. Chargé
   avant app.js ; tests/confort_pur.js l'essaie sous node. Seule `brancherFenetres` touche à la page : le focus, Échap et le
   clic sur le fond des fenêtres (Enregistrer, la revue d'une prise, Réglages).

   `window.Confort` : laVideoGardeSaTouche(touche, balise), doitDefiler({suivre, vue, saut, maintenant, molette}),
   decalageVers(rectElement, rectListe, marge), commentaireCourant(commentaires, t), aTropDeLignes(total, visible),
   normaliser(texte), filtrer(liste, q), trier(liste, tri), compteur(n, total, filtre), lireBibliotheque(texte),
   prochainFocus({n, index, arriere}), clicSurLeFond(appui, clic), brancherFenetres(document), et les constantes
   GRACE_MOLETTE_MS, MAX_LIGNES_COMMENTAIRE, TRIS. */
(() => {
  const GRACE_MOLETTE_MS = 4000;       // après un coup de molette de l'utilisateur, la lecture ne fait pas défiler le transcript
  const MAX_LIGNES_COMMENTAIRE = 8;    // un commentaire plus long se replie derrière « Voir tout »
  const TRIS = ["recentes", "titre", "duree"];
  const MAX_RECHERCHE = 200;
  const TOUCHES_DE_LA_VIDEO = [" ", "ArrowLeft", "ArrowRight"];   // celles qu'une vidéo qui a le focus gère déjà seule

  /* ------------------------------------------------------------------ les touches */
  // Sur la vidéo, Espace et les flèches jouent, mettent en pause et avancent déjà : la page les ferait une seconde fois.
  const laVideoGardeSaTouche = (touche, balise) => String(balise || "").toUpperCase() === "VIDEO" && TOUCHES_DE_LA_VIDEO.includes(touche);

  /* ------------------------------------------------------------------ le transcript suit la vidéo */
  // `saut` : l'utilisateur vient de choisir un moment (frise, puce, timecode, flèche) : il veut le voir, la molette n'y
  // change rien. Sans saut (la lecture avance), la molette de l'utilisateur garde la main 4 s. La pause n'entre pas en compte.
  function doitDefiler({ suivre, vue, saut, maintenant, molette }) {
    if (!suivre || vue !== "transcript") return false;
    return !!saut || maintenant - molette >= GRACE_MOLETTE_MS;
  }

  /* ------------------------------------------------------------------ les listes */
  // De combien de pixels faire défiler la liste pour montrer un élément (positif : vers le bas), 0 s'il se voit déjà.
  // Un élément plus haut que la liste s'aligne sur son haut. Les deux arguments sont des getBoundingClientRect.
  function decalageVers(el, liste, marge = 8) {
    const haut = el.top - (liste.top + marge);
    const bas = el.bottom - (liste.bottom - marge);
    if (haut < 0) return haut;
    return bas > 0 ? Math.min(bas, haut) : 0;
  }

  // Le commentaire en cours : le dernier dont le timecode est passé (0,05 s de marge, comme pour les paragraphes : un saut
  // sur un commentaire le rend courant). Rend son id, ou null avant le premier.
  function commentaireCourant(commentaires, t) {
    let meilleur = null;
    for (const c of commentaires || []) if (c.t <= t + 0.05 && (!meilleur || c.t >= meilleur.t)) meilleur = c;
    return meilleur ? meilleur.id : null;
  }

  // Le texte dépasse-t-il ce qui reste visible (les 8 lignes) ? Un pixel de tolérance pour l'arrondi des hauteurs.
  const aTropDeLignes = (hauteurTotale, hauteurVisible) => hauteurTotale > hauteurVisible + 1;

  /* ------------------------------------------------------------------ la bibliothèque */
  // Sans accents, sans majuscules, espaces compactés : « Étienne  DUPONT » et « etienne dupont » sont le même texte.
  const normaliser = (texte) => String(texte ?? "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase().replace(/\s+/g, " ").trim();

  // Tout ce qu'on peut chercher dans une analyse, normalisé une fois par fiche (la liste est relue toutes les 2 s, ses fiches changent).
  const CHAMPS = ["titre", "auteur", "url", "remarques_texte"];
  const FOINS = new WeakMap();
  const foin = (m) => {
    if (!FOINS.has(m)) FOINS.set(m, normaliser(CHAMPS.map((c) => m[c] ?? "").join("\n")));
    return FOINS.get(m);
  };

  // Les analyses qui contiennent TOUS les mots de la recherche, chacun n'importe où (titre, auteur, lien, remarques).
  function filtrer(liste, q) {
    const mots = normaliser(q).split(" ").filter(Boolean);
    return mots.length ? liste.filter((m) => mots.every((mot) => foin(m).includes(mot))) : [...liste];
  }

  // Une copie triée : « recentes » (la plus récente d'abord), « titre » (A à Z, sans tenir compte des accents ; le lien
  // quand il n'y a pas de titre), « duree » (la plus longue d'abord, celles sans durée à la fin). Un tri inconnu = récentes.
  function trier(liste, tri) {
    const copie = [...liste];
    if (tri === "titre") {
      const nom = (m) => normaliser(m.titre || m.url);
      return copie.sort((a, b) => nom(a).localeCompare(nom(b), "fr"));
    }
    if (tri === "duree") return copie.sort((a, b) => (b.duree || 0) - (a.duree || 0));
    const date = (m) => String(m.cree || "");
    return copie.sort((a, b) => (date(a) < date(b) ? 1 : date(a) > date(b) ? -1 : 0));
  }

  // « 12 analyses » ; avec une recherche : « 3 analyses sur 12 ».
  function compteur(n, total, filtre) {
    const mot = (k) => `${k} analyse${k > 1 ? "s" : ""}`;
    return filtre ? `${mot(n)} sur ${total}` : mot(total);
  }

  // Ce que la page a gardé de la recherche et du tri. Absent, illisible ou inconnu : les valeurs de départ.
  function lireBibliotheque(texte) {
    let j;
    try { j = JSON.parse(texte); } catch (e) { j = null; }
    if (!j || typeof j !== "object" || Array.isArray(j)) j = {};
    return { q: typeof j.q === "string" ? j.q.slice(0, MAX_RECHERCHE) : "", tri: TRIS.includes(j.tri) ? j.tri : "recentes" };
  }

  /* ------------------------------------------------------------------ les fenêtres */
  // Où va le focus quand Tab est pressé dans une fenêtre qui compte `n` éléments focalisables et dont l'élément `index`
  // a le focus (-1 : la fenêtre elle-même, ou autre chose). null : le navigateur fait ce qu'il fait ; sinon l'index à
  // focaliser (-1 : la fenêtre elle-même, quand elle ne contient rien de focalisable).
  function prochainFocus({ n, index, arriere }) {
    if (n === 0) return -1;
    if (index < 0) return arriere ? n - 1 : 0;
    if (!arriere && index === n - 1) return 0;
    if (arriere && index === 0) return n - 1;
    return null;
  }

  // Un clic ferme la fenêtre s'il est tombé sur le fond ET que le bouton y avait été enfoncé : une sélection de texte
  // commencée dans la carte et relâchée sur le fond ne la ferme pas.
  const clicSurLeFond = (appui, clic) => !!appui && appui === clic && !!clic.classList && clic.classList.contains("modale");

  const SELECTEUR_FOCUS = 'a[href], button, input, select, textarea, video[controls], [tabindex]:not([tabindex="-1"])';

  // Les fenêtres (`.modale`) : le focus entre dans la carte à l'ouverture et revient où il était à la fermeture, Tab y reste,
  // Échap et un clic sur le fond la ferment. Elle se ferme par son bouton « Fermer » : ce bouton sait déjà ce qu'il faut
  // défaire (et refuse de fermer le panneau d'enregistrement pendant une prise). Les ouvertures et fermetures se lisent sur
  // l'attribut `hidden`, donc aucun code d'ouverture n'a à y penser.
  function brancherFenetres(doc) {
    const fenetres = [...doc.querySelectorAll(".modale")];
    if (!fenetres.length || typeof MutationObserver !== "function") return;
    const avant = new Map();   // fenêtre ouverte → l'élément qui avait le focus avant elle
    const carte = (f) => f.querySelector(".modale-carte");
    const focalisables = (c) => [...c.querySelectorAll(SELECTEUR_FOCUS)].filter((e) => !e.disabled && e.getClientRects().length > 0);

    function ouverte(f) {
      avant.set(f, doc.activeElement);
      const c = carte(f);
      (c.querySelector("[data-focus-initial]") || c).focus({ preventScroll: true });
    }
    function fermee(f) {
      const retour = avant.get(f);
      avant.delete(f);
      const actif = doc.activeElement;
      // Le focus ne revient que s'il n'est allé nulle part d'autre depuis : on ne le vole pas à un geste plus récent.
      if (retour && retour.isConnected && typeof retour.focus === "function" && (!actif || actif === doc.body || f.contains(actif))) {
        retour.focus({ preventScroll: true });
      }
    }
    const suivre = (f) => {
      if (!f.hidden && !avant.has(f)) ouverte(f);
      else if (f.hidden && avant.has(f)) fermee(f);
    };
    const fermer = (f) => {
      const b = f.querySelector(".modale-tete .icone");
      if (b && !b.disabled) b.click();
    };

    const observateur = new MutationObserver((suites) => suites.forEach((s) => suivre(s.target)));
    for (const f of fenetres) {
      observateur.observe(f, { attributes: true, attributeFilter: ["hidden"] });
      suivre(f);
    }

    doc.addEventListener("keydown", (e) => {
      const f = fenetres.find((x) => !x.hidden);
      if (!f || e.isComposing) return;
      if (e.key === "Escape") {
        e.preventDefault();
        e.stopPropagation();   // la page, derrière, ne reçoit pas cet Échap (il remettrait l'outil « Sélection »)
        fermer(f);
      } else if (e.key === "Tab") {
        const c = carte(f), liste = focalisables(c);
        const suite = prochainFocus({ n: liste.length, index: liste.indexOf(doc.activeElement), arriere: e.shiftKey });
        if (suite === null) return;
        e.preventDefault();
        (suite < 0 ? c : liste[suite]).focus();
      }
    }, true);

    let appui = null;
    doc.addEventListener("mousedown", (e) => { appui = e.target; }, true);
    doc.addEventListener("click", (e) => {
      const debut = appui;
      appui = null;
      if (clicSurLeFond(debut, e.target)) fermer(e.target);
    }, true);
  }

  const API = {
    GRACE_MOLETTE_MS, MAX_LIGNES_COMMENTAIRE, TRIS,
    laVideoGardeSaTouche, doitDefiler, decalageVers, commentaireCourant, aTropDeLignes,
    normaliser, filtrer, trier, compteur, lireBibliotheque, prochainFocus, clicSurLeFond, brancherFenetres,
  };
  if (typeof module !== "undefined" && module.exports) module.exports = API;
  else window.Confort = API;
})();
