"""Sauts de position dus aux panneaux du jeu, et sorties qu'il ne faut pas apprendre."""
import numpy as np

import positions

here, right = np.array((1000, 500)), -334
# panneau vraiment ouvert : la map a glissé, la lecture corrigée est la plus proche de la position d'avant
assert tuple(positions.debout(here, here + (350, 0), right)) == (1016, 500)
# panneau « vu » mais map immobile : on ne corrige pas
assert tuple(positions.debout(here, here + (10, 0), right)) == (1010, 500)
# rien à comparer, ou pas de panneau : comme avant
assert tuple(positions.debout(None, here, right)) == (666, 500)
assert tuple(positions.debout(here, here + (334, 0), 0)) == (1334, 500)

# anciennes parties : saut à la fin, aller-retour au milieu, départ panneau ouvert
fix = lambda path: (np.array(path) + positions.decalages(path)).tolist()
assert fix([[700, 400], [750, 400], [790, 405], [620, 408]])[-1] == [787, 408]
assert fix([[100, 0], [130, 0], [300, 0], [330, 0], [170, 0]]) == [[100, 0], [130, 0], [133, 0], [163, 0], [170, 0]]
assert fix([[500, 0], [333, 0], [360, 0]]) == [[333, 0], [333, 0], [360, 0]]
assert fix([[0, 0], [60, 0], [120, 5]]) == [[0, 0], [60, 0], [120, 5]]

walls = np.zeros((400, 400), np.uint8)
walls[100, 100] = 1
assert not positions.perdue([130, 110], [], walls) and positions.perdue([300, 300], [], walls)
assert not positions.perdue([300, 300], [[310, 300]], walls)   # une porte à côté suffit
assert positions.portail("1_1_town", [300, 300], [[10, 10]]) and not positions.portail("1_1_town", [300, 300], [[310, 300]])
assert not positions.portail("1_1_3", [300, 300], []) and not positions.portail(None, [300, 300], [])
print("positions et sorties OK")
