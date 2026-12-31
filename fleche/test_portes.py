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
