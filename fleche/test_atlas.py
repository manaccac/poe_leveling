"""Rejoue les captures de The Ledge et vérifie la fiche enregistrée (dans un dossier d'essai)."""
import json
import tempfile
from pathlib import Path

import cv2

import atlas
from direction import AREAS, ROOT, Tracker, on_foot

tracker = Tracker()
for path in sorted((ROOT / "captures").glob("1_1_5__*.png")):
    tracker.feed(cv2.imread(str(path)))
folder = Path(tempfile.mkdtemp())
stem = atlas.save(tracker, "1_1_5", "1_1_4_1", "1_1_6", "essai", on_foot("1_1_5", "1_1_6"), AREAS, folder)
visit = json.loads(stem.with_name(stem.name + ".json").read_text(encoding="utf-8"))
print(visit["nom"], "->", visit["destination"], "entrée", visit["entree"], "sortie", visit["sortie"])
assert visit["sortie"][0] > visit["entree"][0] and visit["sortie"][1] > visit["entree"][1]  # vers le bas à droite
(ROOT / "exemple_atlas.png").write_bytes(Path(f"{stem}.png").read_bytes())
print("fiche OK")
