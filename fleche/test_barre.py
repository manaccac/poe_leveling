"""Nom lu sur la barre de vie : correspondance et lecture réelle par Windows d'un texte dessiné."""
import cv2
import numpy as np

import barre_vie

assert barre_vie.match(["THE KINGI THE MISTS"], ["The King in the Mists"]) == "The King in the Mists"
assert barre_vie.match(["MERVEIL, THE SIREN"], ["Merveil"]) == "Merveil"
assert barre_vie.match(["CAPTAIN ARTERI"], ["Arteri"]) == "Arteri"
assert barre_vie.match(["OAK"], ["Oak"]) == "Oak"
assert barre_vie.match(["Daresso's Dream", "Goatman", ""], ["Daresso", "Oak"]) is None

image = np.zeros((1080, 1920, 3), np.uint8)
cv2.putText(image, "BRUTUS, LORD INCARCERATOR", (690, 60), cv2.FONT_HERSHEY_TRIPLEX, 1.1, (150, 210, 230), 2)
reader = barre_vie.Reader.__new__(barre_vie.Reader)
reader.process, reader.path = None, barre_vie.Path(barre_vie.tempfile.gettempdir()) / "essai_barre.png"
strip = cv2.resize(image[0:barre_vie.BOTTOM, barre_vie.LEFT:barre_vie.RIGHT], None, fx=2, fy=2)
lines = reader.read(strip)
assert barre_vie.match(lines, ["Brutus"]) == "Brutus", lines
reader.process.kill()
print("barre de vie OK", lines)
