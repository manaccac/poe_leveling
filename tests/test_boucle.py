"""La boucle de la flèche sur un faux journal et des images vides : aucune erreur, dans les trois langues."""
import json
import queue
import sys
import tempfile
import threading
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "fleche"))

import atlas  # noqa: E402
import direction  # noqa: E402
import i18n  # noqa: E402
import quetes  # noqa: E402

temp = Path(tempfile.mkdtemp())
i18n.SETTINGS_FILE, quetes.STATE, quetes.HUD = temp / "reglages.json", temp / "etape.json", temp / "hud.json"
log, notes = temp / "Client.txt", []
line = '2026/12/31 10:00:00 1 abc [DEBUG Client 1] Generating level 5 area "%s" with seed %d\n'
log.write_text(line % ("1_1_town", 1))
direction.LOG, direction.note = log, notes.append
atlas.save = lambda *a, **k: None
direction.cv2.imwrite = lambda *a: True
direction.np.savez_compressed = lambda *a, **k: None
direction.grab = lambda: np.zeros((1080, 1920, 3), np.uint8)

results = queue.Queue()
threading.Thread(target=direction.watch, args=(results,), daemon=True).start()
time.sleep(1.5)


def shown():
    """(message, ligne dorée) du 3e affichage à venir : le premier peut dater d'avant le changement."""
    time.sleep(0.2)
    while not results.empty():
        results.get()
    for _ in range(3):
        _, message, _, todo, _ = results.get(timeout=60)
    return message, todo


def write(zone, seed):
    with log.open("a") as handle:
        handle.write(line % (zone, seed))


write("1_1_2", 2)
seen = {"fr": shown()}
# le HUD annonce la même suite : la flèche s'aligne sur lui
quetes.HUD.write_text(json.dumps({"suite": {"zone": "1_1_2", "cible": "1_1_3", "mode": "sortie", "vers": "1_1_3"}}))
shown()
armed = []
retarget = direction.Guide.retarget
direction.Guide.retarget = lambda self, wanted: armed.append(wanted) or retarget(self, wanted)
for code in ("en", "es"):   # changement de langue sans changer de zone
    i18n.choose(ui=code)
    seen[code] = shown()
assert not armed, armed   # changer de langue ne réarme pas un objectif déjà passé
write("1_1_town", 3)
time.sleep(3)
while not results.empty():
    _, message, _, todo, _ = results.get()
    town = message, todo
errors = [n for n in notes if n.startswith("erreur")]
assert not errors, errors[:3]
for code, golden in (("fr", "sors vers"), ("en", "exit to"), ("es", "sal hacia")):
    message, todo = seen[code]
    lang = json.loads((direction.ROOT.parent / "i18n" / "lang" / f"{code}.json").read_text(encoding="utf-8"))
    assert golden + " The Mud Flats" in todo, seen
    # consigne de la zone (seule ou « peut-être ») ou, après des images vides, « je ne vois plus la map »
    assert lang["consignes"]["1_1_2"] in message or message in (lang["textes"]["map_floue"], lang["textes"]["map_cachee"]), seen
assert town[0] == "", town
# le HUD dit où aller en sortant de la ville : la flèche l'affiche
i18n.choose(ui="fr")
quetes.HUD.write_text(json.dumps({"ville": {"zone": "1_1_town", "pnj": ["Nessa"], "livres": ["Tarkleigh"],
                                            "mode": "waypoint", "vers": "1_1_2", "puis": "1_1_3"}}))
for _ in range(20):
    _, message, _, todo, _ = results.get(timeout=60)
    if message:
        break
assert message == "voir Nessa · Waypoint → The Coast puis The Mud Flats" and "Tarkleigh" in todo, (message, todo)
print("boucle de la flèche OK")
