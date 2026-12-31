"""Évite de pointer vers un mur : la flèche se tourne vers la direction libre la plus proche."""
import numpy as np

RAY = 80         # distance libre voulue devant toi (pixels de mosaïque)
NEARBY = 110     # sans mur vu à cette distance, on ne corrige rien
TURNS = (0, 15, -15, 30, -30, 45, -45)


def corridor(walls, here, cap):
    """Cap libre le plus proche de `cap` (à 45° près) ; `cap` si aucun mur n'est vu ; None si tout est fermé."""
    x, y = (int(v) for v in here)
    if min(x, y) < NEARBY or max(x, y) >= len(walls) - NEARBY or np.count_nonzero(
            walls[y - NEARBY:y + NEARBY, x - NEARBY:x + NEARBY]) < 150:
        return cap
    steps = np.arange(12, RAY)   # les tout premiers pixels sont ton perso
    for turn in TURNS:
        a = np.radians(cap + turn)
        xs, ys = (x + steps * np.cos(a)).astype(int), (y - steps * np.sin(a)).astype(int)
        if np.count_nonzero(walls[ys, xs]) <= 1:
            return (cap + turn) % 360
    return None
