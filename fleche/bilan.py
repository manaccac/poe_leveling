"""Pour chaque zone quittée à pied : écart entre la flèche affichée et la sortie réellement prise."""
import glob
import json
import math
import re

import numpy as np

visits = {}
for f in glob.glob("atlas/*/*.json"):
    v = json.load(open(f, encoding="utf-8"))
    visits[v["zone"]] = v  # une visite par zone dans cette partie
zone, rows = None, {}
for line in open("direction.log", encoding="utf-8"):
    if line[:8] < "10:48:25":
        continue
    if m := re.search(r" zone (\S+) depuis", line):
        zone = m[1]
    m = re.search(r"direction \((\d+), ['\"](.+?)['\"]\) pos \[(-?\d+), (-?\d+)\].*entrée (.+)$", line)
    if m and zone in visits:
        rows.setdefault(zone, []).append((line[:8], int(m[1]), m[2], np.array((int(m[3]), int(m[4]))), m[5]))
for zone, shown in rows.items():
    v = visits[zone]
    start = np.array(v["trajet"][0])
    exit_ = (np.array(v["sortie"]) - start) * 2
    errors = []
    for when, angle, reason, pos, entrance in shown:
        to = exit_ - pos
        if np.linalg.norm(to) < 150:
            continue  # déjà à la porte
        truth = math.degrees(math.atan2(-to[1], to[0])) % 360
        errors.append((abs((angle - truth + 180) % 360 - 180), reason, when, angle, round(truth), pos.tolist(), entrance))
    good = sum(e[0] <= 60 for e in errors)
    print(f"{v['nom']}: {good}/{len(errors)} affichages à moins de 60° ; sortie relative {exit_.tolist()}")
    for reason in sorted({e[1] for e in errors}):
        mine = [e[0] for e in errors if e[1] == reason]
        print(f"   {reason}: {sum(x <= 60 for x in mine)}/{len(mine)} justes, écart médian {int(np.median(mine))}°")
    for e in errors[::max(1, len(errors) // 8)]:
        print("    ", e[2], "affiché", e[3], "vrai", e[4], "pos", e[5], "entrée", e[6], e[1])
