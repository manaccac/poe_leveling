"""Toutes les tailles d'écran donnent la même image 1920x1080, et l'affichage retombe au bon endroit."""
import cv2
import numpy as np

import direction
import ecran

direction.note = lambda message: None
SIZES = {(1280, 720): 0, (1366, 768): 0, (1600, 900): 0, (1920, 1080): 0, (2560, 1440): 0, (3840, 2160): 0,
         (1920, 1200): -96, (2560, 1600): -96, (1024, 768): -240, (2560, 1080): 320, (3440, 1440): 330, (5120, 1440): 960}
for (width, height), margin in SIZES.items():
    view = ecran.Ecran((100, 50, 100 + width, 50 + height))   # le jeu n'est pas forcément dans le coin du bureau
    assert view.marge == margin, (width, height, view.marge)
    image = np.zeros((height, width, 3), np.uint8)
    x, y = view.place(1100, 300)
    cv2.circle(image, (x - 100, y - 50), view.taille(12), (255, 255, 255), -1)
    read = view.lire(image)
    assert read.shape == (1080, 1920, 3), (width, height, read.shape)
    ys, xs = np.nonzero(read[..., 0] > 128)
    assert abs(xs.mean() - 1100) < 1.5 and abs(ys.mean() - 300) < 1.5, (width, height, xs.mean(), ys.mean())
    x, y = view.place(960, 540)
    assert abs(x - 100 - width / 2) <= 1.5 and abs(y - 50 - height / 2) <= 1, (width, height, x, y)   # toujours au milieu

full = np.random.default_rng(1).integers(0, 255, (1080, 1920, 3), np.uint8)
assert np.array_equal(ecran.Ecran().lire(full), full)   # en 1080p, rien ne change

# un panneau est collé au bord du vrai écran ; les zones d'interface se resserrent en 16:10
before = list(direction.MASKED)
for width, height in ((1920, 1080), (2560, 1440), (3440, 1440), (1920, 1200)):
    direction.fit((0, 0, width, height))
    k = height / 1080
    for edge, way in ((663 * k, direction.PANEL), (width - 663 * k, -direction.PANEL)):
        image = np.zeros((height, width, 3), np.uint8)
        image[:, int(edge):] = 90
        assert direction.open_panel(direction.view.lire(image)) == way, (width, height, way)
direction.fit((0, 0, 1920, 1200))
assert direction.MASKED[0] == (0, 0, 496, 200) and direction.MASKED[1] == (1384, 0, 1920, 420), direction.MASKED
direction.fit((0, 0, 2560, 1440))
assert direction.MASKED == before
print("tailles d'écran OK")
