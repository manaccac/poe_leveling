import tempfile
from pathlib import Path

import reglages_jeu
from capture_minimap import AREA

GOOD = "show_corner_map=true\nauto_recenter_map=true\nminimap_geometry_alpha=0\nminimap_walkability_alpha=1\nminimap_zoom=0\n"
temp = Path(tempfile.mkdtemp())


def check(text, shape=(1080, 1920, 3), name="c.ini", encoding="utf-8"):
    (temp / name).write_text(text, encoding=encoding)
    return reglages_jeu.probleme(shape, temp / name)


assert check(GOOD) is None
assert check(GOOD, name="b.ini", encoding="utf-16") is None
assert check(GOOD.replace("zoom=0", "zoom=0.7"), name="d.ini") == ("gauche", "Map Zoom")
assert check(GOOD.replace("walkability_alpha=1", "walkability_alpha=0.4"), name="e.ini") == ("droite", "Map Transparency")
assert check(GOOD.replace("show_corner_map=true", "show_corner_map=false"), name="f.ini") == ("coche", "Show Corner Map")
assert check(GOOD, shape=(1440, 2560, 3), name="g.ini")[0] == "taille"
assert check("", name="h.ini") is None and reglages_jeu.probleme((1080, 1920), temp / "absent") is None

# seules les zones de la campagne comptent : ni maps de fin de jeu, ni refuge, ni Labyrinth, ni delve
for area in ("MapWorldsStrand", "HideoutOasis", "Labyrinth_Airlock", "1_Labyrinth_boss_3", "Delve_Main"):
    assert not AREA.match(f'Generating level 83 area "{area}" with seed 5'.encode()), area
assert AREA.match(b'Generating level 2 area "1_1_2" with seed 5')
print("réglages OK")
