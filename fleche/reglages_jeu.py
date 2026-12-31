"""Réglages du jeu que la flèche exige, lus dans le fichier de configuration de PoE.

Avec d'autres réglages la map est mal lue : on le dit, et on n'enregistre rien (donc rien n'est partagé).
Un réglage absent du fichier n'est pas signalé : on ne sait pas ce qu'il vaut."""
import ctypes
from pathlib import Path

# clé du fichier, nom dans Options > Map, sorte, test de la valeur
REGLES = (("show_corner_map", "Show Corner Map", "coche", lambda v: v == "true"),
          ("auto_recenter_map", "Auto-Center Map", "coche", lambda v: v == "true"),
          ("minimap_geometry_alpha", "Landscape Transparency", "gauche", lambda v: float(v) <= 0.15),
          ("minimap_walkability_alpha", "Map Transparency", "droite", lambda v: float(v) >= 0.85),
          ("minimap_zoom", "Map Zoom", "gauche", lambda v: float(v) <= 0.1))
_lu = (None, {})


def fichier():
    buffer = ctypes.create_unicode_buffer(260)
    ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buffer)   # « Documents », même déplacé
    return Path(buffer.value or Path.home() / "Documents") / "My Games" / "Path of Exile" / "production_Config.ini"


def lire(path):
    """{clé: valeur} du fichier, relu seulement quand il change."""
    global _lu
    try:
        stamp = (str(path), path.stat().st_mtime_ns)
        if stamp != _lu[0]:
            raw = path.read_bytes()
            text = raw.decode("utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig", errors="replace")
            _lu = (stamp, dict(line.strip().split("=", 1) for line in text.splitlines() if "=" in line))
    except OSError:
        return {}
    return _lu[1]


def probleme(shape, path=None):
    """Premier réglage à corriger : (sorte, nom), ou None. `shape` est celle de l'image capturée."""
    if tuple(shape[:2]) != (1080, 1920):
        return "taille", ""
    values = lire(path or fichier())
    for key, name, kind, good in REGLES:
        try:
            if key in values and not good(values[key]):
                return kind, name
        except ValueError:
            pass
    return None
