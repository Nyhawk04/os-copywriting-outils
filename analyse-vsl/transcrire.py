#!/usr/bin/env python3
"""Transcrit un fichier audio avec Whisper (mlx, local) et écrit le résultat en JSON.

Lancé dans un processus à part par pipeline.py : Whisper prend 2 à 3 Go de mémoire,
et le processus qui les tient meurt avec la transcription, au lieu de les garder
dans le serveur de l'app pendant des heures.

Usage : python3 transcrire.py <audio.wav> <sortie.json>
"""
import json
import sys

MODELE = "mlx-community/whisper-large-v3-turbo"


def main():
    audio, sortie = sys.argv[1], sys.argv[2]
    import mlx_whisper  # importé ici : l'import seul coûte plusieurs secondes

    resultat = mlx_whisper.transcribe(
        audio,
        path_or_hf_repo=MODELE,
        word_timestamps=True,
        condition_on_previous_text=False,  # évite les boucles de phrases répétées
        verbose=None,
    )
    segments = []
    for s in resultat.get("segments", []):
        texte = (s.get("text") or "").strip()
        if not texte:
            continue
        segments.append({
            "debut": round(float(s["start"]), 2),
            "fin": round(float(s["end"]), 2),
            "texte": texte,
            "mots": [
                {"m": w["word"], "d": round(float(w["start"]), 2), "f": round(float(w["end"]), 2)}
                for w in s.get("words", []) or []
            ],
        })
    with open(sortie, "w", encoding="utf-8") as f:
        json.dump({"langue": resultat.get("language", ""), "segments": segments}, f, ensure_ascii=False)


if __name__ == "__main__":
    main()
