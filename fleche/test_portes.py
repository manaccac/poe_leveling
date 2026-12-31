"""La flèche part toujours à l'opposé de l'entrée ; les portes ne servent qu'à situer cette entrée."""
import numpy as np
from direction import Tracker, label


def case(path, doors, walked=True):
    tracker = Tracker(walked)
    tracker.path = [np.array(point) for point in path]
    for door in doors:
        tracker.confirm(np.array(door))
    return label(tracker.direction()[0]).split()[1]


# suivi démarré tard, porte d'entrée derrière : ne pas la viser
assert case([(1500, 1000), (1700, 1100), (1900, 1150)], [(1100, 800)]) in ("droite", "bas-droite")
# porte vue devant : elle ne devient pas l'entrée, pas de demi-tour
assert case([(2000, 800), (1700, 1000), (1400, 1200)], [(1200, 1350)]) == "bas-gauche"
# une porte de côté ne détourne pas la flèche
assert case([(1500, 1000), (1800, 1000)], [(1450, 1000), (1500, 400)]) == "droite"
print("3 cas OK")

# la porte de sortie : une porte loin de l'entrée ; jamais l'entrée elle-même
tracker = Tracker()
tracker.path = [np.array((1500, 1000)), np.array((2000, 500))]
tracker.entrance = np.array((1460, 1130))
tracker.confirmed = [tracker.entrance]
assert tracker.exit_door() is None
tracker.confirmed.append(np.array((2120, 640)))
assert tuple(tracker.exit_door()) == (2120, 640)
assert tracker.exit_door([600]) is None  # bien plus proche que les sorties connues : zone annexe
tracker.path.append(np.array((2100, 620)))
assert tracker.exit_door() is not None  # tout près : on la montre encore
for _ in range(10):
    tracker.exit_door()
assert tracker.exit_door() is None  # restée à côté sans la prendre : plus visée
print("porte de sortie OK")

# une zone déjà faite est reconnue dans la vraie boucle de comparaison
import types
import appris, dynamique
from guide import Guide
records = appris.learned("1_1_2")
if len(records) >= 2:
    old, guide = records[1], Guide("1_1_2")
    way = np.array(old.entrance)
    here = types.SimpleNamespace(canvas=old.walls, path=list((old.walk + way) * 2), entrance=way * 2)
    guide.compare(guide.snapshot(here))
    assert dynamique.estimate(guide, way)["niveau"] != "reconnu"  # une seule comparaison ne suffit pas
    guide.compare(guide.snapshot(here))
    guess = dynamique.estimate(guide, way)
    assert guess["deja_vu"] and guess["niveau"] == "reconnu", guess
    print("layout déjà fait OK")

# une porte seule n'est visée que dans les zones où elle a tenu parole
import json as _json, tempfile
from pathlib import Path
root, appris.ROOT = appris.ROOT, Path(tempfile.mkdtemp())
def partie(zone, n, porte, sortie):
    folder = appris.ROOT / "atlas" / zone
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"essai{n}.json").write_text(_json.dumps({"entree": [0, 0], "portes": [[0, 0], porte], "sortie": sortie,
                                                        "parti_vers": "1_1_9", "venait_de": "1_1_3", "trajet": [[0, 0]]}))
for n in range(3):
    partie("1_1_5", n, [900, 0], [905, 0])
assert appris.lone_door("1_1_5") and not appris.lone_door("1_1_6")   # sans preuve : non
partie("1_1_5", 3, [900, 0], [-900, 0])
assert not appris.lone_door("1_1_5")                                 # une erreur sur quatre : trop
appris.ROOT = root
# Prisoner's Gate : on arrive de l'arène, sans porte derrière soi ; la porte vue devant est quand même la sortie
tracker = Tracker()
tracker.path = [np.array((1500, 1000)), np.array((1700, 900))]
tracker.confirm(np.array((2300, 600)))
assert tracker.entrance is None and tracker.exit_door() is None
tracker.no_entry = True
assert tuple(tracker.exit_door()) == (2300, 600) and tracker.entrance is None
tracker.walked = False   # arrivé par le waypoint : une porte peut mener n'importe où, on n'en vise aucune
assert tracker.exit_door() is None
print("porte seule OK")
