"""Taille de l'écran : toute capture est ramenée à une image 1920x1080, celle que la flèche sait lire.

L'interface de PoE grandit avec la hauteur de l'image et reste centrée : on met la hauteur à 1080, puis on garde
les 1920 pixels du milieu (écran large) ou on ajoute du noir sur les côtés (16:10, 4:3)."""
import cv2
import numpy as np

LARGEUR, HAUTEUR = 1920, 1080


class Ecran:
    """La fenêtre du jeu : passe de ses pixels à l'image 1920x1080, et retour."""

    def __init__(self, box=(0, 0, LARGEUR, HAUTEUR)):
        self.box = tuple(box)
        left, top, right, bottom = self.box
        self.echelle = (bottom - top) / HAUTEUR
        # largeur du jeu une fois sa hauteur à 1080 ; marge : ce qui dépasse de chaque côté (négatif : ce qui manque)
        self.largeur = round((right - left) / self.echelle)
        self.marge = (self.largeur - LARGEUR) // 2

    def place(self, x, y):
        """Point de l'image 1920x1080 -> point du bureau."""
        return round(self.box[0] + (x + self.marge) * self.echelle), round(self.box[1] + y * self.echelle)

    def taille(self, value):
        return max(1, round(value * self.echelle))

    def lire(self, image):
        """La capture de la fenêtre, en 1920x1080."""
        if image.shape[0] != HAUTEUR:
            way = cv2.INTER_AREA if image.shape[0] > HAUTEUR else cv2.INTER_CUBIC
            image = cv2.resize(image, (self.largeur, HAUTEUR), interpolation=way)
        if self.marge > 0:
            image = image[:, self.marge:self.marge + LARGEUR]
        missing = LARGEUR - image.shape[1]
        if missing > 0:
            left = min(missing, max(0, -self.marge))
            image = cv2.copyMakeBorder(image, 0, 0, left, missing - left, cv2.BORDER_CONSTANT)
        return np.ascontiguousarray(image[:, :LARGEUR])

    def caches(self, zones):
        """Zones d'interface à ignorer : sur un écran moins large, celles des bords se rapprochent du milieu."""
        gap = max(0, -self.marge)
        return [(x0 if x0 == 0 else x0 - gap if x1 == LARGEUR else x0, y0,
                 x1 if x1 == LARGEUR else x1 + gap if x0 == 0 else x1, y1) for x0, y0, x1, y1 in zones]
