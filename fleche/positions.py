"""Positions et sorties douteuses : à l'enregistrement, et à la relecture des anciennes parties."""
import numpy as np

HALF = 167               # demi-panneau du jeu, en pixels des parties enregistrées (demi-échelle)
DOOR, AROUND = 80, 60    # porte « à côté » de la sortie ; mur vu « autour » d'elle


def debout(avant, centre, panneau):
    """Ta position quand un panneau semble ouvert (`panneau` : son décalage, en pixels écran).

    Le bord du panneau est parfois lu alors que la map n'a pas bougé : on garde la lecture la plus proche de ta
    position d'avant. `avant` : None si elle est trop vieille pour compter."""
    decale = centre + (panneau, 0)
    if panneau and avant is not None and np.linalg.norm(centre - avant) < np.linalg.norm(decale - avant):
        return centre
    return decale


def decalages(trajet):
    """Correction à ajouter à chaque point d'un trajet enregistré, là où la position a sauté d'un demi-panneau."""
    trajet = np.asarray(trajet)
    out = np.zeros((len(trajet), 2), int)
    for i in range(1, len(trajet)):
        dx, dy = (int(v) for v in trajet[i] - trajet[i - 1])
        if HALF - 27 < abs(dx) < HALF + 28 and abs(dy) < 40:
            saut = HALF if dx > 0 else -HALF
            back = any(HALF - 27 < -np.sign(dx) * x < HALF + 28 for x in np.diff(trajet[i:, 0]))
            if i <= 2 and not back and not out[:i].any():
                out[:i, 0] += saut   # la partie a commencé panneau ouvert : c'est le début qui est décalé
            else:
                out[i:, 0] -= saut
    return out


def porte_pres(point, portes):
    return any(np.linalg.norm(np.subtract(door, point)) < DOOR for door in portes)


def perdue(sortie, portes, carte):
    """Vrai si ni porte ni mur vu près de la sortie : la position s'est perdue en quittant la zone."""
    x, y = (int(v) for v in sortie)
    around = carte[max(0, y - AROUND):max(0, y + AROUND + 1), max(0, x - AROUND):max(0, x + AROUND + 1)]
    return not porte_pres(sortie, portes) and not (around > 0).any()


def portail(parti_vers, sortie, portes):
    """Parti vers la ville sans porte à côté : un portail, pas une sortie de la zone."""
    return "town" in (parti_vers or "") and not porte_pres(sortie, portes)
