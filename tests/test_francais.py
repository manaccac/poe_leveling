"""Le français doit afficher exactement ce qu'il affichait avant le multilingue : `python tests/test_francais.py`."""
import gzip
import json
from pathlib import Path

import capture
import i18n

i18n.choose(ui="fr", client="en")
before = json.loads(gzip.decompress((Path(__file__).parent / "francais_avant.json.gz").read_bytes()))
now = capture.capture()
# seuls ajouts voulus : les deux sous-menus de langue
start, end = now["menus"].index("Nouveau personnage (repartir à zéro)") + 1, now["menus"].index("Langue du jeu") + 1
del now["menus"][start:end]
now["menus"].remove("✘ Partager mes parties (anonyme)")   # ajout voulu : le partage
now["menus"].remove("✘ Mode rush : le plus court")     # ajout voulu : le mode rush

# ajout voulu : les zones à plan unique ont une direction fixe (et Kaom's Dream monte, pas en haut à droite)
hints = json.loads((Path(__file__).parent.parent / "fleche" / "consignes.json").read_text(encoding="utf-8"))
for zone, hint in hints.items():
    if hint.get("fixe"):
        before["consignes"].pop(zone, None)
        now["consignes"].pop(zone, None)


def before_town(screen):
    """Sans les lignes ajoutées depuis : le personnage suivi et la destination en ville."""
    return [text for text in screen if not str(text).startswith(("👤 ", "🧭 "))]


added = 0
for key in ("ecrans True", "ecrans False"):
    screens = [before_town(s) for s in now[key]]
    added += sum(len(a) - len(b) for a, b in zip(now[key], screens))
    now[key] = screens
assert added, "aucune destination affichée en ville"


def differences(a, b, where):
    if type(a) is type(b) is list and len(a) == len(b):
        for i, (x, y) in enumerate(zip(a, b)):
            yield from differences(x, y, f"{where}[{i}]")
    elif type(a) is type(b) is dict and a.keys() == b.keys():
        for key in a:
            yield from differences(a[key], b[key], f"{where}.{key}")
    elif a != b:
        yield f"{where}\n    avant : {a!r}\n    après : {b!r}"


found = list(differences(before, now, ""))
assert not found, f"{len(found)} différence(s)\n" + "\n".join(found[:15])
print("français identique OK :", len(before["ecrans True"]) + len(before["ecrans False"]), "écrans")
