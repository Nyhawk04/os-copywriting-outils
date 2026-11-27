# Deux outils pour ton OS Copywriting

Ce dépôt contient deux outils qui rangent ce que tu étudies dans ton OS Copywriting, dans le dossier `a-moi/` (le tien : les
mises à jour de l'OS n'y touchent jamais). Tu les récupères une fois, et tu les mets à jour en une commande.

| Outil | Ce qu'il fait | Son mode d'emploi |
|---|---|---|
| **Analyse VSL** (`analyse-vsl/`) | Tu colles le lien d'une VSL. L'app la télécharge, la transcrit, la traduit en français, te laisse la commenter au timecode, puis range la fiche d'analyse dans ton swipe. | [analyse-vsl/README.md](analyse-vsl/README.md) |
| **/swiper-tunnel** (`swiper-tunnel/`) | Une commande de Claude Code. Tu donnes le lien d'un tunnel de vente : elle récupère ses pages de vente, le texte de ses vidéos, ses publicités et ses emails quand c'est possible, et range la carte du tunnel et ses fiches dans ton swipe. | [swiper-tunnel/README.md](swiper-tunnel/README.md) |

Chaque outil dit, dans son README, ce qu'il récupère vraiment et ce qu'il ne récupère pas.

## Ce qu'il te faut

Un Mac, [Claude Code](https://code.claude.com/docs/fr/setup) connecté à ton compte, et ton OS Copywriting. Le reste (Homebrew,
Google Chrome, les outils de téléchargement) est détaillé dans le README de chaque outil.

## Récupérer le dépôt (une seule fois)

Ouvre l'application **Terminal** (touches `Cmd` + `Espace`, tape « Terminal », Entrée), puis colle cette ligne et appuie sur Entrée.
Elle télécharge tout ce dépôt dans un dossier `outils-os-copywriting`, dans ton dossier personnel :

```
git clone https://github.com/Nyhawk04/os-copywriting-outils.git ~/outils-os-copywriting
```

Si le Mac propose d'installer les « outils de développement en ligne de commande », accepte : `git` en fait partie. Puis relance la
ligne ci-dessus.

Installe ensuite l'outil que tu veux, en suivant son README (une ligne à coller) :

- Analyse VSL : `bash ~/outils-os-copywriting/analyse-vsl/installer.sh`
- /swiper-tunnel : `bash ~/outils-os-copywriting/swiper-tunnel/installer.sh`

## Mettre à jour

Quand une nouvelle version sort, tu la récupères avec :

```
cd ~/outils-os-copywriting && git pull
```

`/swiper-tunnel` est alors à jour. Pour Analyse VSL, relance aussi son installeur (il saute ce qui est déjà fait, et redémarre l'app sur
le nouveau code) :

```
bash ~/outils-os-copywriting/analyse-vsl/installer.sh
```

Tes analyses, tes réglages et tes tunnels ne sont pas dans le dépôt : une mise à jour ne les touche pas.

**Ne supprime pas** le dossier `outils-os-copywriting` : tes analyses et tes réglages d'Analyse VSL y vivent. Et ne modifie pas ses
fichiers : un `git pull` s'arrêterait sur le conflit.
