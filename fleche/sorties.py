"""Calcule sorties.json : de quel côté de l'entrée se trouve la sortie, zone par zone, d'après les plans.

Une zone n'est gardée que si au moins 3 plans donnent une sortie et que 70 % vont du même côté.
"""
import json

import numpy as np

import croquis

out = {}
for zone in sorted({p.stem.rsplit(" ", 1)[0] for p in croquis.LAYOUTS.glob("*.jpg")}):
    caps = np.radians([croquis.bearing(l.entrance, e) for l in croquis.layouts(zone) for e in l.exits])
    if len(caps) < 3:
        continue
    mean = np.angle(np.exp(1j * caps).mean())
    agree = int(sum(abs(np.angle(np.exp(1j * (caps - mean)))) <= np.radians(60)))
    if agree / len(caps) >= 0.7:
        out[zone] = [int(round(np.degrees(mean))) % 360, agree, len(caps)]
(croquis.ROOT / "sorties.json").write_text(json.dumps(out), encoding="utf-8")
print(len(out), "zones", "| The Coast", out.get("1_1_2"))
