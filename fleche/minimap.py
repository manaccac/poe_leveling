"""Isole les contours de la map dans les captures (1920x1080) et recolle les images d'une même zone."""
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent
# Zones de l'interface à ignorer : (x0, y0, x1, y1)
MASKED = [(0, 0, 400, 200), (1480, 0, 1920, 420), (0, 850, 560, 1080), (1360, 880, 1920, 1080),
          (0, 1040, 1920, 1080), (0, 400, 600, 640)]


GLOW = 225   # un trait de map ne dépasse pas ~195 de clarté ; les auras et les sorts montent à 255


def thin(mask, image):
    """Garde les traits longs et fins, hors interface, auras et sorts."""
    for x0, y0, x1, y1 in MASKED:
        mask[y0:y1, x0:x1] = 0
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask, 8)
    size = np.maximum(stats[:, 2], stats[:, 3])
    fill = stats[:, 4] / np.maximum(1, stats[:, 2] * stats[:, 3])
    keep = (size >= 30) & (fill < 0.35)
    keep[0] = False
    glow = np.bincount(labels[(image.max(axis=2) > GLOW) & (mask > 0)], minlength=count)
    keep &= glow < 0.08 * stats[:, 4]
    ys, xs = np.nonzero(labels)   # cadre d'une étiquette d'objet : tout est sur le bord de sa boîte
    k = labels[ys, xs]
    side = np.minimum(np.minimum(xs - stats[k, 0], stats[k, 0] + stats[k, 2] - 1 - xs),
                      np.minimum(ys - stats[k, 1], stats[k, 1] + stats[k, 3] - 1 - ys))
    keep &= np.bincount(k[side <= 3], minlength=count) < 0.85 * stats[:, 4]
    return keep[labels]


def borders(image):
    """Bords bleus épais de la partie explorée : le signe sûr que la map est affichée."""
    blue = image[..., 0].astype(np.int16) - image[..., 2]
    # « plus bleu que son voisinage » : insensible à la teinte du décor
    local = blue - cv2.medianBlur(np.clip(blue + 128, 0, 255).astype(np.uint8), 11).astype(np.int16) + 128
    return thin(((local > 22) & (blue > 5) & (image[..., 0] > 80)).astype(np.uint8), image)


def lines(source):
    """Pixels des traits de map (chemin ou image BGR) : bords bleus épais et murs violets fins."""
    image = source if isinstance(source, np.ndarray) else cv2.imdecode(np.fromfile(source, np.uint8), 1)
    return (borders(image) | violet(image)).astype(np.uint8) * 255


def unexplored(image, mask):
    """Parmi les traits lus, ceux qui bordent l'inexploré : bleus (vert bien au-dessus du rouge), les murs sont violets."""
    found = mask > 0
    small = cv2.resize(image, None, fx=0.25, fy=0.25, interpolation=cv2.INTER_AREA)
    around = cv2.resize(cv2.medianBlur(small, 5), (image.shape[1], image.shape[0]))
    green, red = (image[..., k].astype(np.int16) - around[..., k] for k in (1, 2))
    tint = cv2.blur(np.where(found, green - red, 0).astype(np.float32), (9, 9))
    return found & (tint > 14 * cv2.blur(found.astype(np.float32), (9, 9)))


def violet(image):
    """Murs violets : plus clairs et plus violets (moins de vert) que leur voisinage."""
    b, g, r = (image[..., i].astype(np.int16) for i in range(3))
    brighter = b - cv2.medianBlur(image[..., 0], 11).astype(np.int16)
    tint = np.minimum(b, r) - g
    tint -= cv2.medianBlur(np.clip(tint + 128, 0, 255).astype(np.uint8), 11).astype(np.int16) - 128
    mask = (brighter > 14) & (tint > 6) & (b - g > 10) & (b >= r) & (b > 70)
    # sur fond bleu nuit le violet ne ressort plus : la couleur du trait elle-même (221 images de 14 zones : 204 situées, contre 174)
    wall = (np.abs(b - 165) <= 32) & (np.abs(g - 142) <= 24) & (np.abs(r - 137) <= 24) & (b - g >= 8)
    mask = (mask | (wall & (brighter > 14))).astype(np.uint8)
    return thin(cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8)), image)


def stitch(paths):
    """Recale chaque image sur la mosaïque (translation seule). Renvoie mosaïque et positions."""
    canvas = np.zeros((4000, 4000), np.float32)
    position, placed = (1040, 1460), []
    for path in paths:
        mask = lines(path)
        soft = (cv2.dilate(mask, np.ones((7, 7))) > 0).astype(np.float32)
        if np.count_nonzero(mask) < 600:  # map pas encore dessinée ou masquée
            placed.append((path.name, None, 0.0))
            continue
        if canvas.any():
            x, y = position
            pad = 500
            window = canvas[y - pad:y + 1080 + pad, x - pad:x + 1920 + pad]
            result = cv2.matchTemplate(np.minimum(window, 1), soft, cv2.TM_CCORR)
            _, peak, _, where = cv2.minMaxLoc(result)
            quality = peak / max(1.0, min(float(soft.sum()), float(window.sum())))
            if quality < 0.4:
                if soft.sum() > canvas.sum():  # base trop petite : on repart de cette image
                    canvas[:] = 0
                    canvas[1460:2540, 1040:2960] = soft
                    position = (1040, 1460)
                placed.append((path.name, None, round(quality, 2)))
                continue
            position = (x - pad + where[0], y - pad + where[1])
        else:
            quality = 1.0
        x, y = position
        canvas[y:y + 1080, x:x + 1920] = np.maximum(canvas[y:y + 1080, x:x + 1920], soft)
        placed.append((path.name, position, round(float(quality), 2)))
    return canvas, placed


if __name__ == "__main__":
    out = Path(sys.argv[1])
    for zone in ("1_1_4_1", "1_1_5", "1_1_6"):
        canvas, placed = stitch(sorted((ROOT / "captures").glob(f"{zone}__*.png")))
        ys, xs = np.nonzero(canvas > 0.2)
        crop = (np.minimum(canvas[ys.min():ys.max() + 1, xs.min():xs.max() + 1], 1) * 255).astype(np.uint8)
        cv2.imwrite(str(out / f"mosaic_{zone}.png"), crop)
        print(zone, "recalées", sum(p is not None for _, p, _ in placed), "/", len(placed), crop.shape,
              [q for _, _, q in placed])
