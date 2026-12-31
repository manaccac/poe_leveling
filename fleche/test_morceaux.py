"""Signal de doute par morceaux, sur une map fabriquée. Lancer : python fleche/test_morceaux.py"""
import json
import tempfile
from pathlib import Path

import cv2
import numpy as np

import morceaux

with tempfile.TemporaryDirectory() as folder:
    zone = Path(folder) / "1_1_2"
    zone.mkdir()
    world = np.zeros((600, 900), np.uint8)
    for y in (240, 360):                                        # couloir vers la droite, murs dentelés
        cv2.polylines(world, [np.array([(x, y + (x * 37 % 41) - 20) for x in range(60, 860, 25)])], False, 255, 3)
    walk = [[x, 300] for x in range(90, 840, 30)]
    for i in range(3):
        cv2.imwrite(str(zone / f"2026010{i}_carte.png"), world)
        visit = {"zone": "1_1_2", "entree": walk[0], "sortie": walk[-1], "portes": [walk[0], walk[-1]], "trajet": walk,
                 "venait_de": "1_1_town", "parti_vers": "1_1_3"}
        (zone / f"2026010{i}.json").write_text(json.dumps(visit), encoding="utf-8")
    doubt = morceaux.Doubt(folder)
    here = np.array([400.0, 300.0])
    doubt.look("1_1_2", world, here)
    seen = doubt.last[2]
    assert seen is not None and morceaux.dynamique.gap(seen, morceaux.croquis.bearing(here, walk[-1])) <= 20, seen
    doubt.busy = True                                           # pas de calcul en plus pendant les vérifications
    assert not doubt.against("1_1_2", world, here, seen)
    assert doubt.against("1_1_2", world, here, (seen + 180) % 360)
    assert not doubt.against("1_1_3", world, here, (seen + 180) % 360)      # autre zone
    assert not doubt.against("1_1_2", world, here + 400, (seen + 180) % 360)   # trop loin de l'avis
print("doute par morceaux OK")
