# Analyse VSL

Colle le lien d'une VSL. L'app télécharge la vidéo, la transcrit et la traduit. Tu annotes le transcript et la page de vente,
puis tu ranges l'analyse dans le swipe file de ton OS Copywriting.

La vidéo et sa transcription restent sur ton Mac. Le texte part chez Claude pour la traduction et le résumé.

## Dans l'app

- **Elle télécharge la VSL** : YouTube, X, Vimeo, les pages avec un lecteur VTurb, et les sites que connaît yt-dlp. Une vidéo protégée (DRM) ne se télécharge pas.
- **Elle transcrit et traduit** : l'original et le français sont côte à côte, calés sur la vidéo.
- **Tu commentes** : un commentaire au timecode, un surlignage, une note, un dessin.
- **Tu annotes aussi la landing** : l'app photographie la page de vente entière, avec l'offre cachée jusqu'au pitch sur les pages VTurb.
- **Tu te filmes** pendant que tu commentes, si tu veux. Le bouton « Transcrire » met ta prise par écrit, sur ton Mac.
- **Tu exportes** une fiche PDF avec tes annotations.
- **Tu ranges** l'analyse dans ton OS Copywriting. La fiche reprend tes remarques mot pour mot : ce que tu reprends, ce que tu évites, tes décisions. Elle mesure la VSL (mots par minute, part de la vidéo passée avant le prix, puis avant la garantie) et la met face à ce que dit la page de vente.
- **Tu retrouves une analyse** en tapant un mot de son titre ou de tes remarques. La touche « ? » liste les raccourcis du clavier.

## Ce qu'il te faut

| | |
|---|---|
| Mac | puce Apple (M1 ou plus récente), macOS 14 ou plus récent |
| Disque | 8 Go libres |
| Navigateur | [Google Chrome](https://www.google.com/chrome/) |
| Outils | [Homebrew](https://brew.sh) |
| Claude | [Claude Code](https://code.claude.com/docs/fr/setup), connecté à ton compte |
| OS Copywriting | le dossier de ton OS (celui qui contient `swipe/`), pour ranger les fiches |

L'app se sert de **ton** Claude Code pour traduire et pour résumer. Chaque analyse compte dans ton propre usage.

## Installer

### 1. Homebrew, dans le Terminal

Homebrew installe les outils dont l'app a besoin. Tu l'as déjà ? Passe à l'étape 2.

Sinon, ouvre l'application **Terminal** (pas Claude Code : Homebrew demande le mot de passe de ton Mac, et Claude Code ne peut pas le taper). Colle cette ligne et appuie sur Entrée :

```
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
```

Ton mot de passe ne s'affiche pas quand tu le tapes. C'est normal : tape-le et appuie sur Entrée.

À la fin, colle cette deuxième ligne. Elle apprend au Terminal où se trouve Homebrew :

```
echo 'eval "$(/opt/homebrew/bin/brew shellenv)"' >> ~/.zprofile && eval "$(/opt/homebrew/bin/brew shellenv)"
```

### 2. L'app

Tu as déjà récupéré le dépôt (la page d'accueil du dépôt explique comment : `git clone`, une seule fois). Dans le Terminal :

```
bash ~/outils-os-copywriting/analyse-vsl/installer.sh
```

Tu préfères Claude Code ? Ouvre-le et colle ce message :

> Lance cette commande, qui installe une app dans mon dossier personnel, puis dis-moi ce qui manque : `bash ~/outils-os-copywriting/analyse-vsl/installer.sh`

L'installation demande environ 15 minutes. À la fin, une icône **Analyse VSL** est sur ton Bureau. Double-clique dessus.

Si macOS demande l'autorisation d'accéder à un dossier, accepte : l'app lit son propre dossier.

## Brancher ton OS Copywriting

Sur l'accueil de l'app, ouvre **Réglages** et donne le chemin du dossier de ton OS Copywriting : celui qui contient `swipe/`, par
exemple `/Users/toi/OS-Copywriting`. Tu peux aussi y mettre ton prénom (il sert au titre « Remarques de … »).

Quand tu cliques sur **Ranger dans mon swipe**, l'app crée dans ton OS un dossier par VSL, dans `a-moi/swipe-vsl/` :

```
a-moi/swipe-vsl/
  INDEX.md                  une ligne par VSL rangée
  <marque>-<nom>/
    fiche.md                la fiche : tes remarques, les mesures, ce que tu reprends et ce que tu évites
    transcript.md           le transcript, original et français
    fiche-annotee.pdf       la fiche PDF avec tes annotations
    landing.md, prise-N.md  le texte de la page de vente, la transcription de tes prises filmées (s'il y en a)
```

Ce dossier est le tien : les mises à jour de l'OS n'y touchent jamais, et l'app n'écrit rien dans `swipe/`. Sans dossier OS réglé,
l'app marche : il manque seulement le bouton **Ranger dans mon swipe**.

Pour que ton rédacteur (le skill `redacteur`) puise dans ces fiches, dis-lui de chercher aussi dans `a-moi/swipe-vsl/` : il ne
lit par défaut que le dossier `swipe/`.

## Ce que l'app n'efface jamais

Dans la fiche rangée, tout ce que tu écris sous le titre **Mes ajouts** reste à toi. Un deuxième rangement ne refait que ce qui est
au-dessus. Garde ce titre : sans lui, l'app ne met plus la fiche à jour.

Une analyse ou une prise que tu supprimes part 7 jours dans la corbeille. Le bouton « Annuler », juste après, la remet. Passé ce
moment, demande à Claude Code de la sortir du dossier `data/.corbeille` de l'app.

**Ne supprime jamais le dossier du dépôt** (`outils-os-copywriting`), même pour repartir de zéro, et refuse si Claude Code te le propose.
Tes analyses (dans `analyse-vsl/data/`) et tes réglages (`analyse-vsl/reglages.json`) sont dedans, et rien ne les rattrape. Une mise à
jour les garde : ils sont exclus du dépôt.

## Mettre à jour

Le code vit dans un dépôt GitHub : tu as toujours la dernière version en une commande. Dans le Terminal :

```
cd ~/outils-os-copywriting && git pull && bash analyse-vsl/installer.sh
```

`git pull` télécharge la nouvelle version. `installer.sh` la met en place (il saute tout ce qui est déjà fait, donc il est
rapide) et redémarre l'app sur le nouveau code. Tes analyses et tes réglages restent en place.

Une analyse tourne encore ? L'app ne s'arrête pas en pleine tâche. Quand elle a fini, double-clique sur l'icône : elle passe à
la nouvelle version. L'app te prévient aussi toute seule quand une version plus récente est sur ton Mac.

Ne modifie pas les fichiers du dépôt : un `git pull` s'arrêterait sur le conflit.

## Si ça coince

| Ce que tu vois | Ce que tu fais |
|---|---|
| L'icône ne démarre pas l'app | Ouvre `analyse-vsl/data/serveur.log` et montre la fin à Claude Code |
| « Unsupported URL » | La page a un lecteur que l'app ne connaît pas : donne le lien direct de la vidéo |
| YouTube refuse le téléchargement | `brew upgrade yt-dlp` dans le Terminal |
| La traduction échoue | Ouvre Claude Code et vérifie que tu es connecté et que ton usage n'est pas épuisé |
| « Ranger dans mon swipe » dit que rien n'est réglé | Réglages, sur l'accueil : le dossier de ton OS (celui qui contient `swipe/`) |
| Tu as déplacé le dossier | Relance `bash analyse-vsl/installer.sh` depuis le nouveau dossier : l'icône est refaite |
| `git pull` refuse | Tu as modifié un fichier du dépôt. Demande à Claude Code de défaire ta modification, sans toucher à `data/` |

## Le droit

Cette app sert à étudier des VSL pour toi. La vidéo téléchargée appartient à sa marque : ne la republie pas.
