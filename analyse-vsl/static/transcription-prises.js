/* Transcription des prises : ce que « Mes vidéos » montre pour une prise (le bouton, la progression, le lien).
   Des fonctions pures, sans page ni réseau : le temps est un argument, pour qu'on puisse les essayer sous node
   (tests/transcription_pure.js). enregistreur.js les appelle à chaque dessin de la liste.

   L'état vient du serveur : `prise.transcription` = { etat: "en_cours" | "pret" | "erreur", detail, debut, duree_estimee }.
   Une prise sans cette clé (ancienne liste, ou jamais transcrite) n'a jamais été transcrite. */
(() => {
  const MS_MINUTE = 60_000;
  const MSG_ERREUR_PAR_DEFAUT = "La transcription n'a pas abouti : relance-la.";

  const tr = (prise) => (prise && prise.transcription && typeof prise.transcription === "object" ? prise.transcription : null);

  // Au moins une prise de la liste est en cours de transcription : le bouton des autres est alors grisé.
  const unEnCours = (prises) => Array.isArray(prises) && prises.some((p) => (tr(p) || {}).etat === "en_cours");

  // « Transcription… environ N min » : N est ce qui reste de l'estimation du serveur, arrondi à la minute au-dessus
  // (jamais « 0 min »). Une horloge en retard sur le serveur ne donne jamais plus que l'estimation. Passé l'estimation, on
  // ne promet plus de minutes. Un début ou une estimation illisibles : « Transcription… » seul, rien d'inventé.
  function progression(t, maintenantMs) {
    const debut = Date.parse(t.debut);
    const estimee = t.duree_estimee;
    if (!isFinite(debut) || typeof estimee !== "number" || !isFinite(estimee) || estimee < 0) return "Transcription…";
    const ecoule = Math.max(0, maintenantMs - debut);
    const reste = estimee * 1000 - ecoule;
    if (reste <= 0) return "Transcription… un peu plus longue que prévu";
    return `Transcription… environ ${Math.max(1, Math.ceil(reste / MS_MINUTE))} min`;
  }

  // Ce que la carte d'une prise montre : le libellé du bouton (null : pas de bouton), s'il est grisé (`uneEnCours` : une
  // transcription tourne déjà quelque part dans la liste), le texte de progression, la raison d'une erreur, et si le
  // lien « Voir la transcription » est là. Seule une prise finie et lisible se transcrit.
  function etat(prise, uneEnCours, maintenantMs) {
    const t = tr(prise);
    const vide = { bouton: null, desactive: false, texte: "", erreur: "", lien: false };
    if (!prise || prise.etat === "enregistrement" || prise.erreur) return vide;
    const sorti = { ...vide, bouton: "Transcrire", desactive: !!uneEnCours };
    if (!t) return sorti;
    if (t.etat === "en_cours") return { ...sorti, desactive: true, texte: progression(t, maintenantMs) };
    if (t.etat === "pret") return { ...sorti, bouton: "Retranscrire", lien: true };
    if (t.etat === "erreur") return { ...sorti, erreur: t.detail || MSG_ERREUR_PAR_DEFAUT };
    return sorti;
  }

  const API = { unEnCours, etat, progression };
  if (typeof module !== "undefined" && module.exports) module.exports = API;
  else window.TranscriptionPrises = API;
})();
