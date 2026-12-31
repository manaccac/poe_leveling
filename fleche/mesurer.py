"""Sur les zones quittées à pied : à quelle fréquence chaque flèche montrait la bonne direction.

« Juste » = à moins de 60° de la direction que tu as réellement suivie ensuite.
"""
import glob
import json

import numpy as np

import croquis


def close(a, b):
    return abs((a - b + 180) % 360 - 180) <= 60


totals = {}
for name in sorted(glob.glob("atlas/*/*.json")):
    visit = json.load(open(name, encoding="utf-8"))
    if not visit.get("affichages") or not visit["sortie"]:
        continue
    path = [np.array(p) for p in visit["trajet"]]
    counts = {"flèche": [0, 0], "ancienne aux mêmes moments": [0, 0], "habituelle (tout)": [0, 0]}
    index = 0
    for position, sketch, usual in visit["affichages"]:
        position = np.array(position)
        while index < len(path) - 1 and np.linalg.norm(path[index] - position) > 3:
            index += 1
        if np.linalg.norm(np.array(visit["sortie"]) - position) < 75:
            continue  # déjà à la porte
        ahead = next((q for q in path[index + 1:] if np.linalg.norm(q - position) > 60), path[-1])
        truth = croquis.bearing(position, ahead)
        for key, value in (("flèche", sketch), ("ancienne aux mêmes moments", usual if sketch is not None else None),
                           ("habituelle (tout)", usual)):
            if value is not None:
                counts[key][0] += close(value, truth)
                counts[key][1] += 1
    print(f"{visit['nom']} ({visit['zone']}) :",
          " ; ".join(f"{k} {good}/{all_}" for k, (good, all_) in counts.items()))
    for key, (good, all_) in counts.items():
        total = totals.setdefault(key, [0, 0])
        total[0] += good
        total[1] += all_
for key, (good, all_) in totals.items():
    print(f"TOTAL {key} : {good}/{all_}" + (f" = {100 * good // all_} %" if all_ else ""))
