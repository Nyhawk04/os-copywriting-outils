# /swiper-tunnel

Tu donnes à Claude Code le lien d'un tunnel de vente que tu admires. Il en récupère ce qu'il peut (pages de vente, texte des
vidéos, publicités, emails), le range dans ton OS Copywriting, et en tire une carte : dans quel ordre les pièces arrivent,
ce que chacune fait au lecteur, et un squelette réutilisable par famille de pièces.

Tout est rangé dans le dossier `a-moi/swipe-tunnels/` de ton OS Copywriting. Ce dossier est le tien : les mises à jour de l'OS
n'y touchent jamais.

## Ce que la commande récupère, et ce qu'elle ne récupère pas

| Ce qu'on cherche | Récupéré ? | Ce qu'il faut |
|---|---|---|
| **Pages de vente** | Oui, tout seul : le texte, des images de la page entière, un PDF. L'offre cachée plus bas dans la page et les questions repliées sont dépliées. | Google Chrome. Un site qui bloque les robots, ou une page derrière un achat, ne se capture pas : la commande le dit. |
| **Vidéos** | Le texte parlé, si la plateforme a des sous-titres automatiques (surtout YouTube). La vidéo elle-même n'est pas gardée. | Rien d'autre. Beaucoup de lecteurs de pages de vente n'ont pas de sous-titres : la vidéo va alors dans la liste des « trous ». L'app Analyse VSL, dans ce même dépôt, sait les transcrire. |
| **Publicités** | En partie : les textes et les visuels des pubs trouvées dans la bibliothèque publicitaire publique de Meta (sans compte). Jamais la vidéo d'une pub. | Un nom d'annonceur ou un mot-clé à chercher. Seules les premières pubs affichées sont capturées. |
| **Emails** | **Pas tout seul.** Les emails d'un tunnel n'existent que dans la boîte de celui qui s'y est inscrit. | Toi : tu t'inscris au tunnel avec une adresse, puis tu branches cette boîte une fois (voir plus bas). Sans boîte branchée, tu colles le texte des emails dans Claude Code et il les range. |

Un tunnel en cours se démonte vite : une page d'inscription ou un replay peut disparaître en deux jours. Rien ne surveille le
tunnel à ta place : lance la commande dès que tu le trouves.

## Ce qu'il te faut

- un Mac, avec [Google Chrome](https://www.google.com/chrome/) ;
- [Claude Code](https://code.claude.com/docs/fr/setup), connecté à ton compte ;
- ton OS Copywriting (le dossier qui contient `swipe/`, `regles/` et `CLAUDE.md`) ;
- [Homebrew](https://brew.sh), qui installe les deux outils dont la commande a besoin (yt-dlp et node). Tu l'as déjà ? L'installeur
  s'en sert tout seul. Sinon, suis les deux lignes de son site dans l'application **Terminal** (pas Claude Code : Homebrew demande
  le mot de passe de ton Mac).

## Installer

Tu as déjà récupéré le dépôt (la page d'accueil du dépôt explique comment). Dans le Terminal :

```
bash ~/outils-os-copywriting/swiper-tunnel/installer.sh
```

L'installeur vérifie ton Mac, installe ce qui manque, et branche la commande sur Claude Code. Il ne touche ni à ton OS ni à tes
tunnels. Il demande quelques minutes la première fois, presque rien ensuite. Si l'une des étapes s'arrête, relance la même ligne :
elle reprend où elle en était.

## Utiliser

1. Ouvre Claude Code **dans le dossier de ton OS Copywriting** (si Claude Code était déjà ouvert avant l'installation, relance-le).
2. Tape `/swiper-tunnel` suivi du lien du tunnel :

   > /swiper-tunnel https://exemple.com/la-page-d-inscription

3. Claude identifie la pièce, remonte et descend la chaîne, puis te montre **un tableau de ce qu'il a trouvé et la liste de ce qui
   manque**. Il ne range rien avant ton accord.
4. Tu valides, il écrit les fiches, la carte, l'INDEX, puis les squelettes.

Ce que tu retrouves ensuite dans ton OS :

```
a-moi/swipe-tunnels/
  INDEX.md                  une ligne par fiche, tous tunnels confondus
  <marque>-<nom>-2026/
    _carte.md               l'ordre, les transitions, les trous, l'analyse d'ensemble
    01-pub-….md, 02-…       une fiche par pièce, dans l'ordre du tunnel
    templates/              un squelette à remplir par famille de pièces
    bruts/                  ce qui a été récupéré, tel quel (pages, vidéos, emails)
```

Pour que ton rédacteur (le skill `redacteur`) puise dans ces fiches, dis-lui de chercher aussi dans `a-moi/swipe-tunnels/` :
il ne lit par défaut que le dossier `swipe/`.

## Brancher ta boîte email (seulement si tu veux les emails automatiquement)

1. Crée une adresse **dédiée** à tes inscriptions de swipe (une boîte Gmail gratuite suffit) et inscris-toi aux tunnels avec elle.
   Ta boîte personnelle n'a rien à faire ici.
2. Dans le dossier de ton OS, lance dans le Terminal :

   ```
   python3 ~/.claude/skills/swiper-tunnel/scripts/lire_boite_swipe.py --preparer
   ```

   Il crée un fichier `~/.swiper-tunnel/boite.env`, hors de ce dépôt, lisible par toi seul. Ouvre-le : il explique, ligne par
   ligne, où trouver le mot de passe d'application de Gmail (jamais ton mot de passe habituel).
3. Vérifie la connexion :

   ```
   python3 ~/.claude/skills/swiper-tunnel/scripts/lire_boite_swipe.py --test
   ```

La lecture se fait en **lecture seule** : le serveur de messagerie lui-même refuse toute écriture. Aucun email ne peut être
marqué lu, déplacé ou supprimé. Une autre messagerie que Gmail : le fichier montre où changer le serveur.

## Mettre à jour

```
cd ~/outils-os-copywriting && git pull
```

La commande est branchée sur ce dossier : elle est à jour dès le `git pull`. Relance Claude Code pour qu'il la relise. Si la page
d'accueil du dépôt ou une nouvelle version demande de relancer l'installeur, relance-le : il est sans danger, il saute ce qui est déjà fait.
Ne modifie pas les fichiers du dépôt : un `git pull` s'arrêterait sur le conflit.

## Si ça coince

| Ce que tu vois | Ce que tu fais |
|---|---|
| `/swiper-tunnel` n'existe pas dans Claude Code | Relance Claude Code. Puis relance `installer.sh` et lis sa dernière ligne. |
| « je ne trouve pas ton OS Copywriting » | Ouvre Claude Code dans le dossier de ton OS (celui qui contient `swipe/`). |
| « le site bloque la capture automatique » | Ce site se défend contre les robots. Ouvre la page dans Chrome, enregistre-la en PDF, et donne le fichier à Claude. |
| « Pas de texte récupéré » pour une vidéo | La vidéo n'a pas de sous-titres automatiques. Transcris-la avec l'app Analyse VSL, ou laisse-la dans les trous. |
| YouTube refuse | Dans le Terminal : `brew upgrade yt-dlp` |
| « connexion refusée » à la boîte email | C'est le mot de passe d'application qui est en cause, pas ton mot de passe habituel : recrée-le. |

## Le droit

Ce que tu swipes appartient à son auteur. Les fiches servent à étudier et à t'inspirer ; les squelettes ne gardent rien du texte
d'origine. Ne republie jamais une page, une vidéo ou un email tels quels.
