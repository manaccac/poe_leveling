"""Consignes par zone, montrées quand la flèche se tait.

consignes.json dit ce que la flèche en tire (`cote` : angle à l'écran, `unique` : un seul chemin) ; les phrases sont
dans i18n/lang/<langue>.json, clé « consignes ». Acte 1 : d'après le Definitiv Guide (Cyclon), Maxroll et nos parties.
Autres actes : indices du trajet exile-leveling (HeartofPhos, licence MIT).
`python consignes.py` signale les zones dont le trajet donne un indice mais qui n'ont pas encore de consigne.
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent
AREAS = json.loads((ROOT / "areas.json").read_text(encoding="utf-8"))


def side(zone):
    """Vrai pour une zone annexe : un cul-de-sac relié à une seule autre zone."""
    return len(set(AREAS.get(zone, {}).get("connection_ids", []))) == 1


def main():
    found = {}
    for act in range(1, 11):
        here = step = None
        for line in (ROOT.parent / "hud/data/exile-leveling" / f"act-{act}.txt").read_text(encoding="utf-8").splitlines():
            move = re.search(r"\{(enter|waypoint)\|([^}]*)\}", line)
            tip = re.search(r"#sub (.*)", line)
            if tip:
                useful = re.search(r"dir\||follow|road|loop|opposite|pillars|stairs|shape|splashes|direction", tip[1], re.I)
                if step and step[0] and useful and "town" not in step[0] and "Corrupted" not in tip[1]:
                    found.setdefault(step[0], {}).setdefault(step[1], []).append(tip[1])
            elif move:
                step = (here, move[2]) if move[1] == "enter" and "➞" in line else None
                here = move[2]
            elif "{logout}" in line:
                here = step = None
            elif line.strip() and not line.strip().startswith("#"):
                step = None
    known = json.loads((ROOT / "consignes.json").read_text(encoding="utf-8"))
    print("sans consigne :", [z for z in found if z not in known])


if __name__ == "__main__":
    main()
