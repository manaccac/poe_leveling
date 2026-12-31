"""Plusieurs zones à la suite dans la vraie boucle : chaque zone doit repartir d'une map vide et être enregistrée."""
import queue
import sys
import tempfile
import threading
import time
from pathlib import Path

import cv2
import numpy as np

import atlas
import direction
import tempfile
import quetes
quetes.STATE = quetes.Path(tempfile.mkdtemp()) / "etape.json"   # ne pas toucher à ta vraie étape de quête

ZONES = ["1_1_2", "1_1_3", "1_1_4_1", "1_1_5", "1_1_6"]
EACH = 9   # images par zone

photos = {}
for name in ZONES[:4]:
    file = max((direction.ROOT / "films" / name).glob("*_photos.npz"))
    data = np.load(file)
    photos[name] = np.split(data["data"], np.cumsum(data["sizes"])[:-1])[-EACH:]
photos["1_1_6"] = photos["1_1_5"]

temp = Path(tempfile.mkdtemp())
log, notes, now, errors = temp / "Client.txt", [], ["", 0], []
line = '2026/12/30 10:00:00 1 abc [DEBUG Client 1] Generating level 5 area "%s" with seed %d\n'
log.write_text(line % ("1_1_town", 1))
direction.LOG, direction.note = log, notes.append
saved, real = [], atlas.save
atlas.save = lambda tracker, *rest, **k: saved.append((rest[0], len(tracker.path))) or real(tracker, *rest, folder=temp)
direction.ROOT = type("Racine", (), {"__truediv__": lambda self, name: (temp if name == "films" else direction_root) / name})()
direction_root = Path(direction.__file__).resolve().parent
direction.cv2.imwrite = lambda *a: True
direction.np.savez_compressed = lambda *a, **k: None


def grab():
    pictures = photos.get(now[0])
    if not pictures or now[1] >= len(pictures):
        return None
    image = np.zeros((1080, 1920, 3), np.uint8)
    image[200:900, 420:1500] = cv2.imdecode(pictures[now[1]], 1)
    now[1] += 1
    return image


direction.grab = grab
threading.Thread(target=direction.watch, args=(queue.Queue(),), daemon=True).start()
time.sleep(1)
for seed, name in enumerate([*ZONES, "1_1_town"], 2):
    now[:] = ["", 0]
    with log.open("a") as handle:
        handle.write(line % (name, seed))
    time.sleep(1.5)
    now[:] = [name, 0]
    if name != "1_1_town":
        time.sleep(EACH + 1.5)
errors = [n for n in notes if n.startswith("erreur")]
assert not errors, errors[:2]
assert [zone for zone, _ in saved] == ZONES, saved
assert all(0 < points <= EACH for _, points in saved), saved   # aucune zone ne garde le trajet de la précédente
print("zones à la suite OK", saved)
