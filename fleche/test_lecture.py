"""Vérifie la lecture de l'écran : panneau ouvert, murs en zone sombre."""
import numpy as np

import cv2
import direction


def follow(film):
    """(suivi, position à chaque image, panneau à chaque image) d'une partie filmée."""
    data = np.load(direction.ROOT / "films" / f"{film}_photos.npz")
    tracker, places, panels = direction.Tracker(), [], []
    for photo in np.split(data["data"], np.cumsum(data["sizes"])[:-1]):
        image = np.zeros((1080, 1920, 3), np.uint8)
        image[200:900, 420:1500] = cv2.imdecode(photo, 1)
        tracker.feed(image)
        places.append(tracker.path[-1] if tracker.path else None)
        panels.append(tracker.panel)
    return tracker, places, panels


_, places, panels = follow("2_6_10/20261230-191149_1639590000")
assert panels[17:22] == [direction.PANEL] * 5 and not any(panels[:17] + panels[22:]), panels
steps = [np.linalg.norm(b - a) for a, b in zip(places[8:], places[9:])]
assert max(steps) < 200, steps   # ouvrir le waypoint ne te déplace pas
tracker, _, _ = follow("1_1_7_1/20261230-172915_3896621515")
assert len(tracker.path) > 15, len(tracker.path)   # murs lavande sur fond bleu nuit : 5 images situées avant, sur 29
tracker, places, _ = follow("2_6_15/20261231-083130_686804311")   # map affichée seulement à la 34e image
assert tracker.proven and np.linalg.norm(places[35] - tracker.path[0]) < 1, "la map doit repartir de zéro quand elle s'affiche"
print("panneau et murs sombres OK")
