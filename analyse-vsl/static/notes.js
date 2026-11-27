/* Ce qui protège le travail de l'utilisateur, en fonctions pures (aucun écran, aucun réseau) : la fusion des notes de
   deux onglets, les suppressions qu'on peut annuler, et le double clic des boutons « Supprimer ». Chargé avant app.js ;
   tests/fusion_notes.js l'essaie sous node.

   `window.NotesVSL` : fusionner(base, mien, leur), identiques(a, b), adopter(cible, source), retirer(notes, liste,
   predicat), remettre(notes, retires), confirmation(), libelleSuppression(commentaires, videos). */
(() => {
  const LISTES = ["commentaires", "surlignages", "objets"];
  const copie = (x) => JSON.parse(JSON.stringify(x));
  const uid = () => Math.random().toString(36).slice(2, 9) + Date.now().toString(36).slice(-4);

  // Le JSON d'une valeur, clés triées et clés vides ignorées : deux objets qui disent la même chose donnent le même texte.
  function stable(x) {
    if (Array.isArray(x)) return "[" + x.map(stable).join(",") + "]";
    if (x && typeof x === "object") {
      return "{" + Object.keys(x).filter((k) => x[k] !== undefined).sort().map((k) => JSON.stringify(k) + ":" + stable(x[k])).join(",") + "}";
    }
    return JSON.stringify(x);
  }
  const egaux = (a, b) => stable(a) === stable(b);
  const identiques = (a, b) => LISTES.every((cle) => egaux(a[cle] || [], b[cle] || []));

  /* ------------------------------------------------------------------ fusion de deux onglets */
  // `base` : les notes telles que cette page les a lues ou enregistrées la dernière fois ; `mien` : ce qu'elle a
  // maintenant ; `leur` : ce que l'autre onglet a enregistré depuis. Par liste et par id :
  //   - ajouté d'un côté ou de l'autre : gardé ;
  //   - supprimé d'un côté et inchangé de l'autre : supprimé ;
  //   - supprimé d'un côté et modifié de l'autre : gardé (on ne perd jamais une modification) ;
  //   - modifié des deux côtés, différemment : la mienne ; pour un commentaire, la leur est ajoutée avec un nouvel id.
  // Sans base (null), rien ne compte comme supprimé : les deux côtés s'additionnent.
  function fusionnerListe(base, mien, leur, nouvelId, commentaires) {
    const B = new Map((base || []).map((x) => [x.id, x]));
    const M = new Map(mien.map((x) => [x.id, x]));
    const L = new Map(leur.map((x) => [x.id, x]));
    const sortie = [];
    for (const x of mien) {
      const b = B.get(x.id), l = L.get(x.id);
      if (!l) {   // les autres ne l'ont plus (ou ne l'ont jamais eu)
        if (!B.has(x.id) || !egaux(b, x)) sortie.push(copie(x));   // ajouté ou modifié chez moi : gardé
        continue;
      }
      const moi = !egaux(b, x), eux = !egaux(b, l);
      sortie.push(copie(eux && !moi ? l : x));
      if (moi && eux && commentaires && !egaux(x, l)) sortie.push({ ...copie(l), id: nouvelId() });
    }
    for (const l of leur) {   // ce que je n'ai pas : ajouté chez eux, ou supprimé chez moi mais modifié chez eux
      if (!M.has(l.id) && (!B.has(l.id) || !egaux(B.get(l.id), l))) sortie.push(copie(l));
    }
    return sortie;
  }

  function fusionner(base, mien, leur, nouvelId = uid) {
    const sortie = { version: 1 };
    for (const cle of LISTES) {
      sortie[cle] = fusionnerListe(base ? base[cle] : null, mien[cle] || [], leur[cle] || [], nouvelId, cle === "commentaires");
    }
    return sortie;
  }

  // Met `cible` (les notes de la page) au contenu de `source` sans changer les objets qui existaient déjà : un éditeur
  // ouvert sur un commentaire ou une note continue d'écrire dans le bon objet.
  function adopter(cible, source) {
    for (const cle of LISTES) {
      const anciens = new Map((cible[cle] || []).map((x) => [x.id, x]));
      const nouveaux = (source[cle] || []).map((src) => {
        const x = anciens.get(src.id);
        if (!x) return copie(src);
        for (const k of Object.keys(x)) if (!(k in src)) delete x[k];
        return Object.assign(x, copie(src));
      });
      if (!cible[cle]) cible[cle] = [];
      cible[cle].splice(0, cible[cle].length, ...nouveaux);
    }
    cible.version = 1;
    return cible;
  }

  /* ------------------------------------------------------------------ suppressions qu'on peut annuler */
  // Enlève de `notes[liste]` (sur place) les éléments pour lesquels `predicat` est vrai, et rend ce qui est parti avec
  // sa place d'origine : de quoi le remettre exactement.
  function retirer(notes, liste, predicat) {
    const partis = [], restes = [];
    notes[liste].forEach((element, index) => (predicat(element) ? partis.push({ cle: liste, index, element }) : restes.push(element)));
    notes[liste].splice(0, notes[liste].length, ...restes);
    return partis;
  }

  // Remet ce que `retirer` a enlevé, à sa place (ou à la fin si la liste est devenue plus courte), sans toucher au reste.
  // Un élément dont l'id est déjà là n'est pas remis une seconde fois.
  function remettre(notes, retires) {
    for (const { cle, index, element } of [...retires].sort((a, b) => a.index - b.index)) {
      if (notes[cle].some((x) => x.id === element.id)) continue;
      notes[cle].splice(Math.min(index, notes[cle].length), 0, element);
    }
  }

  /* ------------------------------------------------------------------ double clic des boutons Supprimer */
  const DELAI_MIN = 700;    // un second clic plus tôt est un double clic de la main, pas une confirmation
  const DELAI_MAX = 3000;   // passé ce délai le bouton redevient « Supprimer »

  // Un bouton à la fois : le premier clic arme (« Confirmer ? »), le second le confirme, sauf avant 700 ms (ignoré, le
  // bouton reste armé). `armee(cle)` dit si le bouton doit s'afficher armé : un redessin de la liste le relit au lieu
  // de le perdre. `maintenant` est la pendule (remplacée dans les essais).
  function confirmation(maintenant = Date.now) {
    let courante = null;
    const armee = (cle) => !!courante && courante.cle === cle && maintenant() - courante.depuis < DELAI_MAX;
    return {
      armee,
      clic(cle) {
        if (!armee(cle)) {
          courante = { cle, depuis: maintenant() };
          return "armer";
        }
        if (maintenant() - courante.depuis < DELAI_MIN) return "ignorer";
        courante = null;
        return "confirmer";
      },
      annuler() { courante = null; },
    };
  }

  // « Supprimer aussi 37 commentaires et 1 vidéo (53 min) ? » : ce que la suppression emporte avec elle.
  function libelleSuppression(commentaires, videos) {
    const pluriel = (n, mot) => `${n} ${mot}${n > 1 ? "s" : ""}`;
    const morceaux = [];
    if (commentaires > 0) morceaux.push(pluriel(commentaires, "commentaire"));
    if (videos && videos.nombre > 0) morceaux.push(`${pluriel(videos.nombre, "vidéo")} (${Math.max(1, Math.round(videos.duree / 60))} min)`);
    return morceaux.length ? `Supprimer aussi ${morceaux.join(" et ")} ?` : "Confirmer ?";
  }

  const API = { fusionner, identiques, adopter, retirer, remettre, confirmation, libelleSuppression };
  if (typeof module !== "undefined" && module.exports) module.exports = API;
  else window.NotesVSL = API;
})();
