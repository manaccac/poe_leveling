"""Ce que la règle actuelle aurait affiché sur les trajets enregistrés, comparé à la sortie prise."""
import glob
import json
import math

import numpy as np

from direction import Tracker

for f in sorted(glob.glob("atlas/*/*.json")):
    v = json.load(open(f, encoding="utf-8"))
    path = [np.array(p) * 2 for p in v["trajet"]]
    exit_ = np.array(v["sortie"]) * 2
    entrance = np.array(v["entree"]) * 2
    tracker = Tracker()
    tracker.entrance = None if np.array_equal(entrance, path[0]) else entrance
    errors = []
    for point in path:
        tracker.path.append(point)
        way = tracker.direction()
        if way is None or np.linalg.norm(exit_ - point) < 150:
            continue
        to = exit_ - point
        errors.append(abs((way[0] - math.degrees(math.atan2(-to[1], to[0])) + 180) % 360 - 180))
    print(f"{v['nom']}: {sum(e <= 60 for e in errors)}/{len(errors)} à moins de 60°, écart médian {int(np.median(errors))}°")
