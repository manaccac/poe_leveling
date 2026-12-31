"""Écrit directions.json : pour chaque plan, l'entrée, la ou les sorties et le cap à suivre.

Les valeurs viennent des icônes dessinées sur les images. Une fiche corrigée à la main
(avec "a_la_main": true) n'est pas écrasée. `python annoter.py <dossier>` fait aussi des planches à relire.
"""
import json
import sys
from pathlib import Path

import cv2
import numpy as np

import croquis

PATH = croquis.ROOT / "directions.json"


def main():
    old = croquis.overrides()
    notes, pictures, missing = {}, [], []
    for path in sorted(croquis.LAYOUTS.glob("* *.jpg")):
        if old.get(path.stem, {}).get("a_la_main"):
            notes[path.stem] = old[path.stem]
            continue
        layout = croquis.Layout(path)
        if layout.entrance is None or not layout.exits:
            if "_" in layout.name:
                missing.append(path.stem)
            continue
        notes[path.stem] = {"entree": list(layout.entrance), "sorties": [list(e) for e in layout.exits],
                            "caps": [round(croquis.bearing(layout.entrance, e)) for e in layout.exits]}
        picture = croquis.read(path)
        for end in layout.exits:
            cv2.arrowedLine(picture, layout.entrance, end, (0, 0, 255), 4, tipLength=0.08)
        cv2.putText(picture, path.stem, (8, 28), 0, 0.9, (0, 255, 255), 2)
        pictures.append(cv2.resize(picture, (300, 300)))
    PATH.write_text("{\n" + ",\n".join(f"{json.dumps(k)}: {json.dumps(v)}" for k, v in notes.items()) + "\n}\n",
                    encoding="utf-8")
    print(len(notes), "plans annotés ;", len(missing), "plans détaillés sans entrée ou sortie lisible")
    print(missing)
    if len(sys.argv) > 1:
        for n in range(0, len(pictures), 48):
            tiles = pictures[n:n + 48]
            tiles += [np.zeros_like(tiles[0])] * (48 - len(tiles))
            sheet = np.vstack([np.hstack(tiles[i:i + 8]) for i in range(0, 48, 8)])
            cv2.imwrite(str(Path(sys.argv[1]) / f"annot_{n // 48:02}.png"), sheet)


if __name__ == "__main__":
    main()
