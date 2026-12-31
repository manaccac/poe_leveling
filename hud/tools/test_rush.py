"""Le mode rush suit le vrai rush d'acte 1 et garde un trajet praticable : `python hud/tools/test_rush.py`."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "hud" / "hud"), str(ROOT)]
from route import AREAS, Tracker, load_route  # noqa: E402

PLAYED = ["1_1_1", "1_1_2", "1_1_3", "1_1_4_1", "1_1_5", "1_1_6", "1_1_7_1", "1_1_7_2",
          "1_1_8", "1_1_9", "1_1_11_1", "1_1_11_2", "1_2_1"]
normal, rush = load_route(), load_route(rush=True)
zones = [leg.target for leg in Tracker(rush).legs if leg.act == 1 and "town" not in leg.target]
assert zones == PLAYED[:-1], zones
assert not any("Fairgraves" in s.source or "Strongbox" in s.source or "{trial}" in s.source for s in rush if s.act == 1)
assert any("Brutus" in s.source for s in rush) and any("Merveil" in s.source for s in rush)


def blocked(steps):
    """Les « à pied » vers une zone qui ne touche pas celle où l'on est."""
    bad, zone = set(), "1_1_1"
    for step in steps:
        if step.target and step.on_foot and step.target != zone:
            if step.target not in AREAS[zone]["connection_ids"] and zone not in AREAS[step.target]["connection_ids"]:
                bad.add((zone, step.target))
        zone = step.target or zone
        if (step.logout or "{portal|use}" in step.source) and step.act <= 10:
            zone = f"{1 if step.act <= 5 else 2}_{step.act}_town"
    return bad


assert not blocked(rush) - blocked(normal), blocked(rush) - blocked(normal)
text = "\n".join(s.source for s in rush)
for needed in ("Vaal Oversoul", "The Weaver", "The Apex", "Sewer Keys", "Ribbon Spool", "Dominus", "Deshret's Banner",
               "King Kaom", "Daresso", "Malachai, The", "Overseer Krow", "Avarius}", "Sign of Purity", "Dishonoured Queen",
               "The Black Flag", "Brine King", "Obsidian Key", "Greust", "Firefly", "Arakaali", "Doedre the Vile",
               "Sun Orb", "Moon Orb", "Solaris, Eternal", "Basilisk Acid", "Trarthan Powder", "The Depraved Trinity",
               "Plaguewing", "Avarius, Reassembled", "Kitava"):
    assert needed in text, needed
assert not any(word in text for word in ("{trial}", "{ascend", "Abberath", "Ryslatha", "Yugul", "Vilenta", "Gruthkul"))
for act in range(2, 11):
    print("acte", act, ":", sum(leg.act == act for leg in Tracker(normal).legs), "->", sum(leg.act == act for leg in Tracker(rush).legs), "zones")
tracker = Tracker(load_route())      # activer le rush en cours de route garde l'avancement
for i, leg in enumerate(tracker.legs[1:7], 1):
    tracker.arrive(i)
progress = tracker.snapshot()
other = Tracker(rush)
other.restore(progress)
assert other.legs[other.current].act == 1
print("rush OK :", len(zones), "zones à l'acte 1")

# vu en jeu : acte 1 rejoué alors que le guide était à l'acte 2
for steps in (normal, rush):
    tracker = Tracker(steps)
    tracker.jump_to_act(2)
    for zone in ("1_1_town", "1_1_5"):                     # une zone isolée au milieu de l'acte : un détour
        tracker.enter(zone)
    assert tracker.legs[tracker.current].act == 2
    tracker.enter("1_1_2")                                 # The Coast, première zone : l'acte recommence
    assert tracker.legs[tracker.current].target == "1_1_2"
    tracker.enter("1_1_3")
    assert tracker.legs[tracker.current].target == "1_1_3", tracker.legs[tracker.current].target
    tracker.enter("1_1_4_1")
    assert tracker.legs[tracker.current].target == "1_1_4_1"
    tracker.jump_to_act(2)
    tracker.enter("1_1_town")                              # un passage en ville d'avant ne recule rien
    assert tracker.legs[tracker.current].act == 2
print("acte rejoué OK")
