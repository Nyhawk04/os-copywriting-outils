"""Les tests ne lisent jamais les réglages du Mac : ils ont les leurs."""
import reglages

reglages.FICHIER = reglages.ICI / "tests" / "reglages_essai.json"
