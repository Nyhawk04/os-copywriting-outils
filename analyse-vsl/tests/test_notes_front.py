"""Tests de la partie navigateur qui protège le travail : la fusion des notes de deux onglets, les suppressions qu'on peut
annuler, le double clic des boutons « Supprimer » (static/notes.js), puis la sauvegarde et la corbeille de static/app.js
et les boutons de « Mes vidéos » (static/enregistreur.js).

Des scripts Node écrivent une ligne JSON par scénario ; ce test les lance et vérifie que chaque scénario attendu a
tourné et réussi. Sans `node` sur le Mac, le test saute : le reste de la suite ne dépend pas de lui.
"""
import json
import shutil
import subprocess
import unittest
from pathlib import Path

ICI = Path(__file__).resolve().parent
NODE = shutil.which("node")

FUSION = {
    "fusion : rien n'a changé nulle part",
    "fusion : les ajouts des deux côtés sont gardés, dans les trois listes",
    "fusion : supprimé chez moi et inchangé chez eux = supprimé",
    "fusion : supprimé chez eux et inchangé chez moi = supprimé",
    "fusion : supprimé chez moi et modifié chez eux = gardé, avec leur version",
    "fusion : supprimé chez eux et modifié chez moi = gardé, avec ma version",
    "fusion : supprimé des deux côtés = supprimé",
    "fusion : modifié d'un seul côté, on prend ce côté",
    "fusion : modifié des deux côtés, un objet garde la mienne et rien n'est ajouté",
    "fusion : modifié des deux côtés, un commentaire garde le mien et ajoute le leur avec un nouvel id",
    "fusion : modifié pareil des deux côtés, aucun doublon",
    "fusion : un commentaire ajouté chez moi garde sa place, ceux des autres s'ajoutent à la fin",
    "fusion : une base inconnue ne supprime rien (les deux côtés comptent comme des ajouts)",
    "fusion : un groupe de surlignages supprimé chez moi, dont une note a été changée chez eux, revient par ce membre",
    "fusion : les arguments ne sont pas modifiés et le résultat ne partage rien avec eux",
    "fusion : la clé version vaut 1, et rev ou enregistre ne passent pas dans le résultat",
    "fusion : l'identifiant par défaut du commentaire ajouté est neuf",
    "fusion : deux fusions de suite sur le même état donnent le même résultat",
    "identiques : l'ordre des clés n'y change rien, une valeur oui",
    "adopter : les objets déjà présents gardent leur identité, le contenu et l'ordre suivent la source",
    "retirer : enlève sur place et rend ce qui est parti avec sa place",
    "remettre : les éléments reviennent exactement, à leur place, quoi qu'on ait fait entre-temps",
    "remettre : un groupe de surlignages, plusieurs listes d'un coup, et aucun doublon au second appel",
    "remettre : une place qui n'existe plus (liste raccourcie) met l'élément à la fin",
    "confirmation : un premier clic arme, un second clic avant 700 ms est ignoré, un autre après confirme",
    "confirmation : un ignoré ne repousse pas le délai de 700 ms ni celui de 3 s",
    "confirmation : après 3 s sans second clic le bouton se désarme",
    "confirmation : un autre bouton prend la place, le premier est désarmé",
    "confirmation : annuler désarme",
    "confirmation : les clés peuvent être des nombres (le numéro d'une prise)",
    "libellé de suppression : cite les commentaires et la vidéo, accorde le pluriel",
}

APPLICATION = {
    "ouverture : l'envoi porte le rev lu, puis celui que le serveur vient de rendre",
    "409 : la page fusionne avec le disque, renvoie avec le nouveau rev, et le dit",
    "409 : ce que l'autre onglet a supprimé (et que je n'ai pas touché) disparaît ici aussi",
    "409 : l'historique d'annulation est vidé quand la fusion a apporté quelque chose",
    "409 : l'historique est gardé quand la fusion n'a rien changé",
    "409 après une reprise de la copie de secours : rien de ce que la page montre n'est supprimé",
    "ouverture : des notes reprises de la copie de secours sont annoncées",
    "409 qui dure : la page n'insiste pas à l'infini et dit que ce n'est pas enregistré",
    "409 qui dure : après la pause de 3 s le nouvel essai refusionne, et enregistre quand le disque s'est calmé",
    "une erreur réseau garde l'ancien comportement : « Non enregistré », nouvel essai",
    "annuler une suppression : le commentaire revient tel quel, même après d'autres modifications",
    "annuler une suppression : un second clic sur « Annuler » ne remet rien en double",
    "annuler une suppression : tout le groupe de surlignages revient, avec sa note",
    "annuler une suppression : l'objet supprimé revient seul, le reste n'est pas touché",
    "annuler une suppression : la page de dessins revient (traits et formes), pas la note",
    "annuler une suppression : n'efface pas l'historique général, la suppression s'y ajoute comme un `modifier`",
    "bibliothèque : le bouton dit ce que la suppression emporte (commentaires et vidéo)",
    "bibliothèque : sans commentaire ni vidéo, « Confirmer ? »",
    "bibliothèque : un second clic avant 700 ms est ignoré, un autre après supprime",
    "bibliothèque : après la suppression, le toast dit « gardée 7 jours » et Annuler remet l'analyse",
    "bibliothèque : le redessin de la liste pendant la confirmation garde le bouton armé",
    "bibliothèque : sans second clic, le bouton redevient « Supprimer » après 3 s",
    "bibliothèque : armer un second bouton désarme le premier",
    "bibliothèque : un refus du serveur (l'analyse tourne) s'affiche, rien ne disparaît, le bouton redevient « Supprimer »",
    "Analyser : le bouton est désactivé pendant l'envoi, et un second envoi n'en lance pas une deuxième",
    "Réglages : « Corbeille : N éléments, X Go » et le bouton Vider",
    "Réglages : un élément au singulier, une petite corbeille sous 0,1 Go, une corbeille vide sans bouton",
    "Réglages : Vider se fait en deux clics, le second avant 700 ms est ignoré",
    "Réglages : sans second clic, Vider redevient « Vider » après 3 s",
    "version : le code a changé sur le disque depuis le démarrage, un toast dit de relancer l'app",
    "version : la même empreinte au démarrage et sur le disque, aucun toast",
    "version : une app d'avant cette route (404) ou injoignable ne montre ni toast ni erreur",
    "version : une seule demande par chargement de la page, aucun sondage",
    "analyse en erreur sans titre : le titre n'est plus « Analyse en cours… »",
    "analyse qui tourne encore sans titre : « Analyse en cours… » reste",
}

BOUTONS_MES_VIDEOS = {
    "Mes vidéos : un premier clic arme (« Confirmer ? »), rien n'est supprimé",
    "Mes vidéos : un second clic avant 700 ms est ignoré, un autre après supprime la prise",
    "Mes vidéos : après la suppression, le toast dit « gardée 7 jours » et Annuler remet la prise",
    "Mes vidéos : un redessin de la liste pendant la confirmation garde le bouton armé",
    "Mes vidéos : armer un second bouton désarme le premier",
    "Mes vidéos : sans second clic, le bouton redevient « Supprimer » après 3 s",
    "Mes vidéos : un refus du serveur s'affiche, la prise reste, le bouton redevient « Supprimer »",
    "Refaire : un premier clic demande « Confirmer ? », rien n'est supprimé",
    "Refaire : un second clic avant 700 ms est ignoré, un autre après supprime la prise",
    "Refaire : sans second clic, le bouton redevient « Refaire » après 3 s",
    "Refaire : ouvrir la revue d'une autre prise remet le bouton à « Refaire »",
    "Transcrire : chaque prise finie a son bouton actif, une prise abîmée n'en a pas, une ancienne prise se dessine sans erreur",
    "Transcrire : le clic lance la transcription, la carte dit « environ 2 min » et le bouton des autres prises est grisé",
    "Transcrire : tant qu'elle tourne la liste se relit toute seule toutes les 2 s, puis elle s'arrête quand c'est prêt",
    "Transcrire : une transcription déjà en cours quand la page s'ouvre est suivie sans clic",
    "Transcrire : pendant la saisie d'un titre la relecture attend (elle effacerait le champ), puis reprend",
    "Transcrire : une relecture qui rate ne coupe pas le suivi, la carte passe à « prête » dès que le serveur répond",
    "Mes vidéos : une lecture de la liste qui rate à l'ouverture le dit (un message), sans suivi quand rien ne tourne",
    "Transcrire : un refus du serveur s'affiche tel quel, rien ne tourne, le bouton reste « Transcrire »",
    "Transcrire : une erreur dite par le serveur s'affiche sur la carte, avec « Transcrire » pour relancer",
}


def lancer(script):
    """Les lignes JSON qu'écrit un script Node, et sa sortie d'erreur."""
    fini = subprocess.run([NODE, str(ICI / script)], capture_output=True, text=True, timeout=60, cwd=str(ICI.parent))
    lignes = [json.loads(l) for l in fini.stdout.splitlines() if l.startswith("{")]
    return lignes, fini.stderr


@unittest.skipUnless(NODE, "node n'est pas installé : la fusion des notes n'est pas essayée")
class TestFusionDesNotes(unittest.TestCase):
    def test_chaque_scenario_passe(self):
        lignes, erreur = lancer("fusion_notes.js")
        self.assertEqual(erreur, "")
        self.assertEqual({l["nom"] for l in lignes}, FUSION)
        self.assertEqual(len(lignes), len(FUSION))
        for l in lignes:
            with self.subTest(l["nom"]):
                self.assertTrue(l["ok"], l["detail"])


@unittest.skipUnless(NODE, "node n'est pas installé : la sauvegarde de la page n'est pas essayée")
class TestApplicationDansUnFauxNavigateur(unittest.TestCase):
    def test_chaque_scenario_passe(self):
        lignes, erreur = lancer("app_navigateur.js")
        self.assertEqual(erreur, "")
        self.assertEqual({l["nom"] for l in lignes}, APPLICATION)
        self.assertEqual(len(lignes), len(APPLICATION))
        for l in lignes:
            with self.subTest(l["nom"]):
                self.assertTrue(l["ok"], l["detail"])


@unittest.skipUnless(NODE, "node n'est pas installé : les boutons de « Mes vidéos » ne sont pas essayés")
class TestBoutonsDeMesVideos(unittest.TestCase):
    def test_chaque_scenario_passe(self):
        lignes, erreur = lancer("enregistreur_boutons.js")
        self.assertEqual(erreur, "")
        self.assertEqual({l["nom"] for l in lignes}, BOUTONS_MES_VIDEOS)
        self.assertEqual(len(lignes), len(BOUTONS_MES_VIDEOS))
        for l in lignes:
            with self.subTest(l["nom"]):
                self.assertTrue(l["ok"], l["detail"])


if __name__ == "__main__":
    unittest.main()
