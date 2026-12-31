"""Vérifie la ligne dorée : jamais « sors vers » une zone où aucune porte ne mène."""
import json
import tempfile
from pathlib import Path

import quetes
import i18n

i18n.choose(ui="fr", client="en")
folder = Path(tempfile.mkdtemp())
quetes.STATE, quetes.HUD = folder / "etat.json", folder / "hud.json"


NAMES = {quetes.name_of(zone): zone for zone in reversed(quetes.AREAS)}   # le premier acte d'abord


def hud(zone, target, words, visited=()):
    how, name = words.split(" vers ")
    suite = {"zone": zone, "cible": target, "mode": {"sors": "sortie", "waypoint": "waypoint"}[how], "vers": NAMES[name]}
    quetes.HUD.write_text(json.dumps({"suite": suite, "progress_v3": {"visited": list(visited)}}), encoding="utf-8")
    return quetes.line(quetes.Quest().follow(zone))


assert hud("1_4_2", "1_4_3_1", "sors vers The Mines Level 1") == "tue Voll → prends l'étendard → TP ou déco → The Mines Level 1"
assert hud("1_3_5", "1_2_14_3", "sors vers The Ancient Pyramid") == "TP ou déco → The Ancient Pyramid"   # hors du trajet
assert "sors vers The Crossroads" in hud("1_2_2", "1_2_3", "sors vers The Crossroads")   # vraie porte : inchangé
assert "waypoint vers The Riverways" in hud("1_2_3", None, "waypoint vers The Riverways")
arena, seen = "waypoint vers The Grand Arena", ["1_4_3_3", "1_4_4_1", "1_4_4_3"]
assert hud("1_4_4_3", None, arena, seen) == "tue King Kaom → TP ou déco → Daresso's Dream"   # l'arène n'est pas ouverte
assert hud("1_4_3_3", None, arena, seen) == "sors vers Daresso's Dream"
assert hud("1_4_4_3", None, arena, [*seen, "1_4_5_1", "1_4_5_2"]) == "tue King Kaom → TP ou déco → The Grand Arena"
assert hud("1_2_4", None, "waypoint vers The Riverways", ["1_2_7"]) == "tue Kraityn → TP ou déco → The Riverways"
assert hud("2_6_11", None, "waypoint vers The Riverways").startswith("tue Ryslatha")
assert hud("2_6_11", None, "waypoint vers The Beacon") == "TP ou déco → The Beacon"   # pas de waypoint dans cette zone
# vu en jeu : le HUD avait décroché et la flèche montrait le waypoint au lieu de King Kaom (ou de Brutus)
for zone, before, target, words in (("1_4_4_3", "1_4_4_1", None, "waypoint vers Highgate"),
                                    ("1_1_7_2", "1_1_7_1", "1_1_town", "sors vers Lioneye's Watch")):
    quest = quetes.Quest()
    step = quest.enter(zone, before)
    hud(zone, target, words)
    at = quest.at
    assert quest.follow(zone) is None and quest.at == at, (zone, step)
quest = quetes.Quest()
assert "parle à Weylam" in quetes.line(next(leg for leg in quest.legs if leg["zone"] == "2_6_14"))
assert sum(len(leg.get("livres", [])) for leg in quest.legs) == 24   # tous les livres de la campagne
abberath = next(i for i, leg in enumerate(quest.legs) if {"type": "tue", "nom": "Abberath"} in leg["faire"])
assert quetes.line(quest.legs[abberath]) == "tue Abberath → TP ou déco → livre (Bestel) → Prisoner's Gate"
quest.at = abberath
assert quest.books("2_6_town") == "parle à Bestel : un livre (+1 passif)"
quest, wrong = quetes.Quest(), []
for i, leg in enumerate(quest.legs):
    text = quetes.line(leg) or ""
    assert "rentre en ville" not in text, text
    if quest.next(i) and "town" not in leg["zone"] and not quetes.touch(leg["zone"], quest.next(i)):
        wrong.append(text)
assert not wrong, wrong
print("ligne dorée OK")

# vu en jeu : acte 1 rejoué avec un HUD resté à l'acte 2, la flèche annonçait « TP ou déco → The Caverns »
suite = {"zone": "1_1_3", "cible": "1_2_14_2", "mode": "sortie", "vers": "1_2_14_2"}
quetes.HUD.write_text(json.dumps({"suite": suite}), encoding="utf-8")
assert quetes.Quest().follow("1_1_3") is None
quest = quetes.Quest()
assert quest.ahead("1_1_3", "1_2_14_2") and not quest.ahead("1_1_11_2", "1_2_1")   # fin d'acte
assert not quest.ahead("1_2_14_3", "1_3_1") and not quest.ahead("1_2_3", "1_1_town")
print("HUD d'un autre acte ignoré OK")
