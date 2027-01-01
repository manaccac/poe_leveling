"""La suite donnée à la flèche : jamais un objectif laissé en retard ailleurs, et rien dans une zone hors du trajet."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "hud" / "hud"))

import route

# trajet suivi dans l'ordre : la flèche vise la même chose que le guide
for rush in (False, True):
    for bandit in ("Kill", "Alira"):
        guide = route.Tracker(route.load_route(True, True, bandit, rush))
        for i, leg in enumerate(guide.legs):
            guide.skip_to(i)
            guide.visited = {done.target for done in guide.legs[:i + 1]}
            shown, arrow = guide.next_move(leg.target), guide.next_move(leg.target, from_here=True)
            assert (shown and shown[:2]) == (arrow and arrow[:2]), (rush, bandit, leg.target)

# vu en jeu, en mode rush : passé de The Ledge à l'acte 2 sans faire la prison
guide = route.Tracker(route.load_route(True, True, "Kill", True))
guide.jump_to_area("1_1_2")
for zone in ("1_1_3", "1_1_4_1", "1_1_5", "1_1_town", "1_2_town", "1_2_2"):
    guide.enter(zone)
assert guide.next_move("1_2_2")[2].target == "1_1_7_2"                     # le pense-bête rappelle la prison
assert guide.next_move("1_2_2", from_here=True)[2].target == "1_2_3"       # la flèche continue vers The Crossroads
guide.enter("1_2_3")
assert guide.next_move("1_2_3", from_here=True)[2].target.startswith("1_2_")
guide.enter("1_2_6_1")                                                     # retirée par le rush : rien à en dire
assert guide.next_move("1_2_6_1", from_here=True) is None
print("suite pour la flèche OK")
