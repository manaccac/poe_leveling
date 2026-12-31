"""Compare les mosaïques réelles aux croquis : part du croquis retrouvée sur la map, toutes échelles."""
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent


def clue(path):
    image = cv2.imdecode(np.fromfile(path, np.uint8), 1)
    b, g, r = [image[..., i].astype(int) for i in range(3)]
    mask = ((np.minimum(np.minimum(b, g), r) > 110) | ((g > 150) & (r < 130) & (b < 130))).astype(np.uint8)
    mask[:6] = mask[-6:] = 0
    mask[:, :6] = mask[:, -6:] = 0
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask, 8)
    keep = np.maximum(stats[:, 2], stats[:, 3]) >= 30
    keep[0] = False
    ys, xs = np.nonzero(keep[labels])
    return keep[labels][ys.min():ys.max() + 1, xs.min():xs.max() + 1].astype(np.uint8) * 255


BINS = 6


def oriented(mask):
    """Découpe les traits en canaux selon leur direction."""
    soft = cv2.GaussianBlur(mask.astype(np.float32), (0, 0), 2)
    gx, gy = cv2.Sobel(soft, cv2.CV_32F, 1, 0), cv2.Sobel(soft, cv2.CV_32F, 0, 1)
    jxx, jyy, jxy = [cv2.GaussianBlur(v, (0, 0), 5) for v in (gx * gx, gy * gy, gx * gy)]
    angle = (0.5 * np.arctan2(2 * jxy, jxx - jyy)) % np.pi
    index = (angle / np.pi * BINS).astype(int) % BINS
    return [((mask > 0) & (index == i)).astype(np.uint8) for i in range(BINS)]


def near(channel):
    if not channel.any():
        return np.zeros(channel.shape, np.float32)
    return np.exp(-(cv2.distanceTransform(1 - channel, cv2.DIST_L2, 3) / 7) ** 2).astype(np.float32)


def best(observed, template):
    """(score, échelle) : moyenne harmonique « croquis retrouvé » et « map expliquée » dans son cadre."""
    pad = cv2.copyMakeBorder((observed > 0).astype(np.uint8), 300, 300, 300, 300, 0)
    seen = oriented(pad)
    fields = [near(c) for c in seen]
    total = pad.astype(np.float32)
    top = (0.0, 0.0)
    for scale in np.geomspace(0.5, 3.0, 40):
        small = cv2.resize(template, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        small = (small > 40).astype(np.uint8)
        if small.shape[0] >= pad.shape[0] or small.shape[1] >= pad.shape[1] or small.sum() < 200:
            continue
        parts = oriented(small)
        found = sum(cv2.matchTemplate(f, c.astype(np.float32), cv2.TM_CCORR)
                    for f, c in zip(fields, parts) if c.any()) / small.sum()
        inside = cv2.matchTemplate(total, np.ones(small.shape, np.float32), cv2.TM_CCORR)
        explained = sum(cv2.matchTemplate(c.astype(np.float32), near(p), cv2.TM_CCORR)
                        for c, p in zip(seen, parts) if p.any()) / np.maximum(inside, small.sum() * 0.5)
        both = 2 * found * explained / np.maximum(found + explained, 1e-6)
        top = max(top, (float(both.max()), float(scale)))
    return top


if __name__ == "__main__":
    mosaics = Path(sys.argv[1])
    for zone in ("1_1_4_1", "1_1_6"):
        observed = cv2.imread(str(mosaics / f"mosaic_{zone}.png"), 0)
        observed = cv2.ximgproc.thinning(observed) if hasattr(cv2, "ximgproc") else observed
        for path in sorted((ROOT / "layouts").glob(f"{zone} [0-9].jpg")):
            score, scale = best(observed, clue(path))
            print(path.stem, f"score {score:.2f}  échelle {scale:.2f}")
