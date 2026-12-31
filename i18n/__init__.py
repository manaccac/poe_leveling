"""Langues, partagé par le HUD (hud/) et la flèche (fleche/).

Deux réglages séparés, dans reglages.json à la racine :
  ui     : langue de l'interface (lang/<code>.json)
  client : langue du jeu, pour les noms officiels (game/<code>.json) et les messages de Client.txt (log/<code>.json)
Ce qui manque dans une langue est montré en anglais.
"""
import json
import re
from pathlib import Path

FOLDER = Path(__file__).resolve().parent
SETTINGS_FILE = FOLDER.parent / "reglages.json"
DEFAULTS = {"ui": "fr", "client": "en"}   # comportement d'avant : interface française, jeu en anglais

_settings, _stamp, _files = dict(DEFAULTS), None, {}


def _load(kind, code):
    key = kind, code
    if key not in _files:
        path = FOLDER / kind / f"{code}.json"
        _files[key] = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    return _files[key]


def refresh():
    """Relit reglages.json s'il a changé (le HUD et la flèche tournent chacun de leur côté)."""
    global _stamp
    try:
        stamp = SETTINGS_FILE.stat().st_mtime_ns
        if stamp != _stamp:
            found = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
            _settings.update({k: found[k] for k in DEFAULTS if isinstance(found.get(k), str)})
            _stamp = stamp
    except (OSError, ValueError, AttributeError):
        pass


def choose(ui=None, client=None, save=False):
    _settings.update({k: v for k, v in (("ui", ui), ("client", client)) if v})
    if save:
        SETTINGS_FILE.write_text(json.dumps(_settings, indent=1), encoding="utf-8")


def ui():
    return _settings["ui"]


def client():
    return _settings["client"]


# --- interface -------------------------------------------------------------
def t(key, **values):
    """Texte d'interface ; les variables sont entre accolades dans le gabarit."""
    for code in (ui(), "en", "fr"):
        found = _load("lang", code).get("textes", {}).get(key)
        if found is not None:
            break
    else:
        return key
    if isinstance(found, str) and values:
        return found.format(**values)
    return found


def plural_form(code, n):
    if code == "ru":
        if n % 10 == 1 and n % 100 != 11:
            return "one"
        return "few" if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14 else "many"
    return "one" if n == 1 or (n == 0 and code in ("fr", "pt-BR")) else "other"


def tn(key, n, **values):
    """Comme `t`, avec la forme du pluriel qui va avec `n`."""
    code = ui() if key in _load("lang", ui()).get("textes", {}) else "en"
    forms = _load("lang", code).get("textes", {}).get(key) or t(key)
    form = forms.get(plural_form(code, n)) or forms.get("other") or next(iter(forms.values()))
    return form.format(n=n, **values)


def section(name):
    """Table de traduction du trajet (connecteurs, indices…) ; vide en anglais, la langue de la source."""
    found = _load("lang", ui()).get(name)
    return _load("lang", "en").get(name, []) if found is None else found


def consigne(zone):
    """Phrase courte de la zone, ou None."""
    return section("consignes").get(zone) or _load("lang", "en").get("consignes", {}).get(zone)


def languages():
    """{code: nom} des langues d'interface disponibles."""
    return {p.stem: _load("lang", p.stem).get("nom", p.stem) for p in sorted((FOLDER / "lang").glob("*.json"))}


# --- jeu -------------------------------------------------------------------
def game(kind, key, default=None):
    """Nom officiel dans la langue du client (`kind` : areas, quests, gems, npcs, names, recipes)."""
    return _load("game", client()).get(kind, {}).get(key) or (key if default is None else default)


def client_languages():
    """{code: (nom, messages du journal connus ?)}."""
    out = {}
    for path in sorted((FOLDER / "log").glob("*.json")):
        found = _load("log", path.stem)
        out[path.stem] = found.get("nom", path.stem), bool(found.get("motifs"))
    return out


def log_supported():
    return client_languages().get(client(), ("", False))[1]


_patterns = {}


def pattern(kind, **values):
    """Motif compilé d'un message de Client.txt ; ceux du client anglais si on ne connaît pas les siens."""
    source = _load("log", client()).get("motifs", {}).get(kind) or _load("log", "en")["motifs"][kind]
    for key, value in values.items():
        source = source.replace("{%s}" % key, re.escape(value))
    if source not in _patterns:
        _patterns[source] = re.compile(source)
    return _patterns[source]


refresh()
