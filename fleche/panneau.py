"""Les croquis de départ à l'écran : images avec la direction dessinée, moins il en reste plus elles sont grandes."""
import math

import cv2
import numpy as np

import croquis

LEFT, TOP = 10, 205
COLUMNS_MAX = 4


def arrows(sketch_layouts):
    """Caps à dessiner sur un croquis : ceux des plans détaillés qui lui correspondent."""
    caps = []
    for layout in sketch_layouts:
        for end in layout.exits:
            cap = croquis.bearing(layout.entrance, end)
            if all(abs((cap - other + 180) % 360 - 180) > 25 for other in caps):
                caps.append(cap)
    return caps


def picture(path, caps):
    """Le croquis avec une flèche partant de son entrée pour chaque cap possible."""
    image = croquis.read(path).copy()
    entries = [c for nature, c, _ in croquis.boxes(image) if nature == "entrée"]
    start = entries[0] if entries else (300, 300)
    for cap in caps:
        end = (int(start[0] + 210 * math.cos(math.radians(cap))), int(start[1] - 210 * math.sin(math.radians(cap))))
        end = tuple(int(v) for v in np.clip(end, 25, 575))
        cv2.arrowedLine(image, start, end, (0, 215, 255), 16, tipLength=0.2)
    return image


class Gallery:
    """Compose l'image du panneau (BGR) pour les croquis encore possibles."""

    def __init__(self, guide):
        self.guide = guide
        self.cache = {n: picture(path, arrows([l for l in guide.layouts if l.sketch == n]))
                      for n, path in guide.sketches.items()}

    def render(self, alive, chosen):
        count = len(alive)
        if not count:
            return None
        side = 170 if count <= 2 else 130 if count <= 4 else 105
        columns = min(count, 2 if count <= 4 else COLUMNS_MAX)
        rows = math.ceil(count / columns)
        sheet = np.full((rows * side, columns * side, 3), (15, 17, 20), np.uint8)
        scores = self.guide.scores()
        for index, number in enumerate(alive):
            tile = cv2.resize(self.cache[number], (side - 6, side - 6), interpolation=cv2.INTER_AREA)
            text = f"{number}" + (f"  {round(100 * scores[number])}%" if scores[number] is not None else "")
            cv2.putText(tile, text, (6, 17), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1, cv2.LINE_AA)
            y, x = index // columns * side, index % columns * side
            color = (93, 255, 93) if number in chosen else (84, 179, 224)
            cv2.rectangle(sheet, (x, y), (x + side - 1, y + side - 1), color, 3 if number in chosen else 1)
            sheet[y + 3:y + side - 3, x + 3:x + side - 3] = tile
        return sheet
