"""Fabrique l'icône « Analyse VSL » du Bureau : une petite app Mac qui lance `lancer.sh`.

    python3 raccourci/creer_raccourci.py            # pose ~/Desktop/Analyse VSL.app
    python3 raccourci/creer_raccourci.py --sortie <dossier>

L'app est un AppleScript compilé (osacompile) : un double-clic lance le serveur s'il dort, puis ouvre
l'app dans Chrome. Elle ne contient que le chemin de `lancer.sh` : si le dossier de l'atelier bouge,
on relance ce script. Le dessin de l'icône est `raccourci/icone.png`, refait à chaque passage.
"""
import argparse
import plistlib
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ATELIER = Path(__file__).resolve().parent.parent
LANCEUR = ATELIER / "lancer.sh"
ICONE = Path(__file__).resolve().parent / "icone.png"
NOM = "Analyse VSL.app"

ACCENT = (91, 91, 214)        # --accent de l'app (#5b5bd6)
ACCENT_SOMBRE = (52, 52, 150)
ROUGE = (229, 72, 77)         # le rond de « ● Enregistrer »
POLICES = ["/System/Library/Fonts/Supplemental/Arial Bold.ttf", "/System/Library/Fonts/Helvetica.ttc"]


def dessiner(chemin):
    """Un carré arrondi aux proportions des icônes macOS : un écran avec le triangle de lecture, « VSL » dessous."""
    t = 1024
    fond = Image.new("RGB", (t, t))
    d = ImageDraw.Draw(fond)
    for y in range(t):                                   # dégradé vertical
        k = y / (t - 1)
        d.line([(0, y), (t, y)], fill=tuple(round(a + (b - a) * k) for a, b in zip(ACCENT, ACCENT_SOMBRE)))
    masque = Image.new("L", (t, t), 0)
    ImageDraw.Draw(masque).rounded_rectangle([100, 100, 924, 924], radius=185, fill=255)
    img = Image.new("RGBA", (t, t), (0, 0, 0, 0))
    img.paste(fond, (0, 0), masque)

    d = ImageDraw.Draw(img)
    blanc = (255, 255, 255, 255)
    d.rounded_rectangle([232, 250, 792, 590], radius=44, outline=blanc, width=34)     # l'écran
    d.polygon([(458, 335), (458, 505), (602, 420)], fill=blanc)                        # lecture
    d.ellipse([706, 196, 836, 326], fill=ROUGE + (255,), outline=blanc, width=14)      # enregistrement
    police = next((ImageFont.truetype(p, 190) for p in POLICES if Path(p).exists()), None)
    if police is None:
        sys.exit("Aucune police trouvée pour écrire « VSL ».")
    boite = d.textbbox((0, 0), "VSL", font=police)
    d.text(((t - (boite[2] - boite[0])) / 2 - boite[0], 650 - boite[1]), "VSL", font=police, fill=blanc)
    img.save(chemin)


def icns(png, sortie):
    with tempfile.TemporaryDirectory() as tmp:
        jeu = Path(tmp) / "icone.iconset"
        jeu.mkdir()
        source = Image.open(png)
        for cote in (16, 32, 128, 256, 512):
            source.resize((cote, cote), Image.LANCZOS).save(jeu / f"icon_{cote}x{cote}.png")
            source.resize((cote * 2, cote * 2), Image.LANCZOS).save(jeu / f"icon_{cote}x{cote}@2x.png")
        subprocess.run(["iconutil", "-c", "icns", str(jeu), "-o", str(sortie)], check=True, timeout=60)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--sortie", default=str(Path.home() / "Desktop"))
    app = Path(parser.parse_args().sortie) / NOM
    if app.exists():
        shutil.rmtree(app)          # une ancienne version de ce même raccourci
    lanceur = str(LANCEUR).replace("\\", "\\\\").replace('"', '\\"')
    script = (
        "try\n"
        f'  do shell script "/bin/bash " & quoted form of "{lanceur}"\n'
        "on error texte\n"
        '  display alert "Analyse VSL ne démarre pas" message texte\n'
        "end try\n"
    )
    subprocess.run(["osacompile", "-o", str(app), "-e", script], check=True, timeout=60)

    dessiner(ICONE)
    ressources = app / "Contents" / "Resources"
    icns(ICONE, ressources / "applet.icns")
    # Depuis macOS 14, osacompile pose aussi un Assets.car qui l'emporte sur applet.icns : on le retire.
    (ressources / "Assets.car").unlink(missing_ok=True)
    info = app / "Contents" / "Info.plist"
    with open(info, "rb") as f:
        plist = plistlib.load(f)
    plist.pop("CFBundleIconName", None)
    plist["CFBundleIconFile"] = "applet"
    plist["CFBundleName"] = "Analyse VSL"
    with open(info, "wb") as f:
        plistlib.dump(plist, f)
    # Les retouches cassent le sceau de la signature : on resigne sur place, sans identité (comme osacompile).
    subprocess.run(["codesign", "--force", "--deep", "-s", "-", str(app)], check=True, timeout=60)
    subprocess.run(["touch", str(app)], check=True, timeout=10)
    print(f"Raccourci posé : {app}")


if __name__ == "__main__":
    main()
