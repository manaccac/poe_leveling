"""Lecture du journal Client.txt du jeu (lecture seule)."""
import re
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2]))

import i18n  # noqa: E402

CANDIDATES = [
    r"C:\Program Files (x86)\Steam\steamapps\common\Path of Exile\logs\Client.txt",
    r"C:\Program Files\Steam\steamapps\common\Path of Exile\logs\Client.txt",
    r"C:\Program Files (x86)\Grinding Gear Games\Path of Exile\logs\Client.txt",
]

# Les motifs exigent le préfixe système : un message de chat ne peut pas les imiter.
# Cette ligne DEBUG est la même dans toutes les langues ; les autres sont dans i18n/log/<langue>.json.
AREA = re.compile(r'\[DEBUG Client \d+\] Generating level (\d+) area "([^"]+)"')


# Écran de sélection du personnage (ligne du moteur, ou lancement du jeu) : ensuite, ce peut être un autre perso.
SCREEN = re.compile(r"\[INFO Client \d+\] \[SCENE\] Set Source \[\(unknown\)\]|\*\*\*\*\* LOG FILE OPENING \*\*\*\*\*")


def parse(line):
    """Renvoie (type, données) ou None."""
    if m := AREA.search(line):
        return "area", (m[2], int(m[1]))
    if SCREEN.search(line):
        return "screen", None
    if m := i18n.pattern("level").search(line):
        return "level", (m[1], m[2], int(m[3]))
    if m := i18n.pattern("joined").search(line):
        return "joined", m[1]
    if m := i18n.pattern("death").search(line):
        return "death", m[1]
    if i18n.pattern("quest_total").search(line):
        return "passives_start", None
    if m := i18n.pattern("quest_line").search(line):
        return "passive", (m[2], int(m[1]))
    return None


class LogReader:
    def __init__(self, path, offset=0):
        self.path = Path(path)
        self.offset = offset

    def read(self):
        """Nouveaux évènements depuis le dernier appel."""
        return [event for event in map(parse, self.read_lines()) if event]

    def read_lines(self):
        try:
            size = self.path.stat().st_size
            if size < self.offset:  # journal vidé ou remplacé
                self.offset = 0
            if size == self.offset:
                return []
            with self.path.open("rb") as handle:
                handle.seek(self.offset)
                data = handle.read()
        except OSError:
            return []
        end = data.rfind(b"\n") + 1  # on laisse la ligne incomplète pour la prochaine fois
        self.offset += end
        return data[:end].decode("utf-8", errors="replace").split("\n")
