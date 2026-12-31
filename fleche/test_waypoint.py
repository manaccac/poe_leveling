"""Vérifie sur des parties filmées : le waypoint lu sur la map, et la porte déjà prise quand tu reviens."""
import cv2
import numpy as np

import direction as d
import quetes


def film(zone, stem):
    photos = np.load(f"films/{zone}/{stem}_photos.npz")
    for data in np.split(photos["data"], np.cumsum(photos["sizes"])[:-1]):
        image = np.zeros((1080, 1920, 3), np.uint8)
        image[200:900, 420:1500] = cv2.imdecode(data, 1)
        yield image


def played(tracker, images):
    for image in images:
        tracker.feed(image)
    return tracker


there = played(d.Tracker(), film("1_2_3", "20261230-180859_3858113743"))
assert there.waypoint is not None and np.linalg.norm(there.waypoint - there.path[-1]) < 60, there.rings   # parti par lui
steps = np.linalg.norm(np.diff(np.array(there.path), axis=0), axis=1)
assert steps.max() < 200, steps   # le panneau du waypoint décale l'écran, pas le perso
nothing = played(d.Tracker(), film("1_2_2", "20261230-180831_1936172630"))
assert nothing.waypoint is None and not nothing.rings, "waypoint inventé dans The Old Fields"

wet = played(d.Tracker(), film("1_2_12", "20261230-182158_4068436854"))
wet.leave("1_2_11")
door = wet.door_to("1_2_11")
assert door is not None and np.linalg.norm(door - wet.path[-1]) < 60, door   # la porte vers The Vaal Ruins
assert wet.door_to("1_2_7") is None
wet.generation += 1   # map repartie de zéro : ses anciennes positions ne valent plus rien
assert wet.door_to("1_2_11") is None

assert quetes.to_waypoint({"mode": "waypoint"}) and not quetes.to_waypoint({"mode": "sortie"})
assert not quetes.to_waypoint(None) and not quetes.to_waypoint({"mode": None})
print("waypoint et porte déjà prise OK")
