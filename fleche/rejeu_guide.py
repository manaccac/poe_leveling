"""Rejoue les parties enregistrées, dans l'ordre, avec le vrai code de décision (Guide + dynamique).

Chaque partie n'a droit qu'aux précédentes. La map est redécouverte autour du trajet ; les plans d'internet sont
comparés avec le retard mesuré en jeu. Trois mesures par flèche affichée :
  porte  : la sortie du plan retenu est à moins de 130 px de la vraie sortie (la suite de la route)
  cap    : à 45° de la vraie sortie, à vol d'oiseau
  suivi  : à 60° du sens réellement pris ensuite
"""
import glob
import json
import sys
import types
from collections import Counter, defaultdict
from multiprocessing import Pool
from pathlib import Path

import cv2
import numpy as np

import appris
import croquis
import dynamique
from guide import Guide

# sortie prise vers une zone annexe : la suite de la route a été vue dans une autre partie de la même instance
SAME_INSTANCE = {"20261230-130055_727955247": [178, 81]}


def play(name):
    cv2.setNumThreads(1)
    file = Path(name)
    visit = json.loads(file.read_text(encoding="utf-8"))
    if not visit["portes"] or visit["portes"][0] != visit["entree"]:
        return visit, file.stem, None, []
    exits = [SAME_INSTANCE[file.stem]] if file.stem in SAME_INSTANCE else appris.exits_of(visit)
    goal = np.array(exits[0], float) if exits else None
    walls = (cv2.imdecode(np.fromfile(name[:-5] + "_carte.png", np.uint8), 0) > 128).astype(np.uint8)
    walk = np.array(visit["trajet"], float)
    entry = np.array(visit["entree"], float)
    guide, rows = Guide(visit["zone"], file.stem), []
    pending = None
    for i in range(1, len(walk)):
        seen = np.zeros(walls.shape, np.uint8)
        cv2.polylines(seen, [np.vstack([entry, walk[:i + 1]]).astype(np.int32)], False, 1, 180)
        here = types.SimpleNamespace(canvas=walls & seen, path=list(walk[:i + 1] * 2), entrance=entry * 2)
        shot = guide.snapshot(here)
        guide.compare_own(shot)
        # en jeu, une comparaison aux plans prend du temps : 5 s la recherche complète, 2 s autour du calage connu
        if pending and i >= pending[0]:
            guide.compare_plans(pending[1])
            pending = None
        if not pending and guide.own_streak < dynamique.OWN_STREAK:
            pending = (i + (2 if guide.rounds % 4 else 5), shot)
        guess = dynamique.estimate(guide, walk[i])
        if goal is not None and np.linalg.norm(walk[i] - goal) < 75:
            if visit["zone"] in appris.ARENAS:
                break       # la suite se passe dans l'arène
            continue
        after = next((q for q in walk[i + 1:] if np.linalg.norm(q - walk[i]) > 60), None)
        if after is None:
            continue
        row = {"dit": 0}
        if guess["cap"] is not None:
            row = {"dit": 1, "mien": int(guess["deja_vu"]),
                   "faux_layout": int(goal is not None and np.linalg.norm(guess["but"] - goal) >= 130) if guess["but"] is not None else 0,
                   "suivi": int(dynamique.gap(guess["cap"], croquis.bearing(walk[i], after)) <= 60)}
            if goal is not None:
                row["cap"] = int(dynamique.gap(guess["cap"], croquis.bearing(walk[i], goal)) <= 45)
                row["porte"] = int(guess["but"] is not None and np.linalg.norm(guess["but"] - goal) < 130)
        rows.append(row)
    return visit, file.stem, guess["nom"], rows


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    zones, visits = defaultdict(Counter), Counter()
    only = sys.argv[1:]
    names = [f for f in sorted(glob.glob('atlas/*/*.json')) if not only or any(o in f for o in only)]
    with Pool(6) as pool:
        for visit, stem, plan, rows in pool.map(play, names, chunksize=1):
            total = Counter({"moments": len(rows)})
            for row in rows:
                total.update(row)
            print(f"{visit['nom']:22} {stem[9:15]} {str(plan):32} {dict(total)}")
            zones[visit["nom"]].update(total)
            visits[visit["nom"]] += 1
            visits[visit["nom"], "avec"] += total["dit"] > 0
    print()
    for zone, t in zones.items():
        print(f"{zone:22} parties {visits[zone, 'avec']}/{visits[zone]} avec flèche | flèche {t['dit']}/{t['moments']} moments"
              f" | bonne porte {t['porte']} | cap {t['cap']} | sens suivi {t['suivi']}")
    print("TOTAL", dict(sum(zones.values(), Counter())))
