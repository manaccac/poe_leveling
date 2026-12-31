"""Suit le couloir : plus court chemin entre les murs, de toi jusqu'à la partie pas encore découverte.

Tout est en pixels de mosaïque (demi-échelle). La grille de recherche est 3 fois plus petite.
"""
import math
from collections import deque

import cv2
import numpy as np

CELL = 3
REVEAL = 80     # au-delà de cette distance de ton trajet : « pas encore exploré » (pixels de map)
AHEAD = 60      # on montre la direction du point situé à cette distance le long du chemin
NEIGHBOURS = [(1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)]


class Path:
    def __init__(self):
        self.target = None  # sortie de zone explorée visée la dernière fois

    def heading(self, walls, path, start):
        """(cap écran en degrés) vers l'inexploré, ou None. `walls` : masque 0/1 ; `path` : ton trajet."""
        path = np.asarray(path, float)
        here = path[-1]
        margin = REVEAL + 20
        low = np.floor(path.min(axis=0) - margin).astype(int)
        high = np.ceil(path.max(axis=0) + margin).astype(int)
        size = high - low
        canvas = np.zeros((size[1], size[0]), np.uint8)
        x0, y0 = np.maximum(low, 0)
        x1, y1 = np.minimum(high, (walls.shape[1], walls.shape[0]))
        canvas[y0 - low[1]:y1 - low[1], x0 - low[0]:x1 - low[0]] = walls[y0:y1, x0:x1] > 0
        # les petits traits isolés sont surtout des effets, pas des murs
        count, labels, stats, _ = cv2.connectedComponentsWithStats(canvas, 8)
        keep = np.maximum(stats[:, 2], stats[:, 3]) >= 45
        keep[0] = False
        canvas = cv2.dilate(keep[labels].astype(np.uint8), np.ones((5, 5), np.uint8))
        walked = np.zeros(canvas.shape, np.uint8)
        line = (path - low).astype(np.int32)
        cv2.polylines(walked, [line], False, 1, 5)
        canvas[walked > 0] = 0                      # là où tu as marché, il n'y a pas de mur
        away = cv2.distanceTransform(1 - walked, cv2.DIST_L2, 3)
        small = (size[0] // CELL, size[1] // CELL)
        blocked = cv2.resize(canvas * 255, small, interpolation=cv2.INTER_AREA) > 60
        away = cv2.resize(away, small, interpolation=cv2.INTER_AREA)

        height, width = blocked.shape
        first = (min(height - 1, int((here[1] - low[1]) / CELL)), min(width - 1, int((here[0] - low[0]) / CELL)))
        parent = {first: None}
        queue, border = deque([first]), np.zeros(blocked.shape, np.uint8)
        while queue:
            y, x = queue.popleft()
            if away[y, x] >= REVEAL:
                border[y, x] = 1                    # on sort de l'exploré : on s'arrête là
                continue
            for dy, dx in NEIGHBOURS:
                ny, nx = y + dy, x + dx
                if 0 <= ny < height and 0 <= nx < width and not blocked[ny, nx] and (ny, nx) not in parent:
                    parent[(ny, nx)] = (y, x)
                    queue.append((ny, nx))

        count, labels, stats, centers = cv2.connectedComponentsWithStats(border, 8)
        origin = (np.asarray(start, float) - low) / CELL
        best, value = None, 0.0
        for index in range(1, count):
            if stats[index, 4] < 4:                 # fente entre deux murs
                continue
            center = centers[index] * CELL + low
            # ouverture large et loin de l'entrée ; on reste sur celle qu'on visait déjà
            score = min(stats[index, 4], 40) * (1 + np.linalg.norm(centers[index] - origin))
            if self.target is not None and np.linalg.norm(center - self.target) < 100:
                score *= 1.6
            if score > value:
                best, value = index, score
        if best is None:
            self.target = None
            return None
        self.target = centers[best] * CELL + low
        ys, xs = np.nonzero(labels == best)
        nearest = np.argmin((xs - centers[best][0]) ** 2 + (ys - centers[best][1]) ** 2)
        node, route = (int(ys[nearest]), int(xs[nearest])), []
        while node is not None:
            route.append(node)
            node = parent[node]
        y, x = route[::-1][min(len(route) - 1, AHEAD // CELL)]
        aim = np.array((x, y)) * CELL + low
        return math.degrees(math.atan2(here[1] - aim[1], aim[0] - here[0])) % 360
