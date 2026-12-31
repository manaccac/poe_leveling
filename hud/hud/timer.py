"""Chrono par acte, calculé à partir des horodatages du journal (runs passés compris)."""
import re
from datetime import datetime

from log import AREA, LogReader

import i18n

STAMP = re.compile(r"^(\d{4}/\d\d/\d\d \d\d:\d\d:\d\d)")
CAMPAIGN = re.compile(r"^[12]_(\d+)_")


def stamp(line):
    m = STAMP.match(line)
    return datetime.strptime(m[1], "%Y/%m/%d %H:%M:%S") if m else None


class RunTimer:
    def __init__(self, path):
        self.reader = LogReader(path)
        self.runs = []      # {"date", "character", "splits": {acte: secondes}, "act", "elapsed", "done"}
        self.run = None     # run en cours
        self.last = None    # dernier instant comptabilisé
        self.previous_line = ""

    def add_until(self, moment):
        if self.run and self.last and moment:
            self.run["elapsed"] += max(0, (moment - self.last).total_seconds())
        self.last = moment

    def feed(self, line):
        if "LOG FILE OPENING" in line:
            # Le jeu était fermé : on compte jusqu'à la dernière ligne d'avant, pas la coupure.
            self.add_until(stamp(self.previous_line))
            self.last = None
        elif area := AREA.search(line):
            self.enter(area[2], stamp(line))
        elif self.run and not self.run["character"] and (level := i18n.pattern("level").search(line)):
            self.run["character"] = level[1]
        if line[:1] == "2":
            self.previous_line = line

    def enter(self, area_id, moment):
        if area_id == "1_1_1":
            self.run = {"date": moment, "character": None, "splits": {}, "act": 1,
                        "elapsed": 0.0, "done": False}
            self.runs.append(self.run)
            self.last = moment
            return
        if not self.run:
            return
        if area_id.startswith("MapWorlds"):  # autre personnage : ce run est abandonné
            self.run, self.last = None, None
            return
        self.add_until(moment)
        if m := CAMPAIGN.match(area_id):
            act = int(m[1])
            if act == self.run["act"] + 1:
                done = sum(self.run["splits"].values())
                self.run["splits"][self.run["act"]] = self.run["elapsed"] - done
                self.run["act"] = act
                if act == 11:
                    self.run["done"] = True
                    self.run = None

    def update(self):
        for line in self.reader.read_lines():
            self.feed(line)

    def best(self, act):
        times = [r["splits"][act] for r in self.runs if r is not self.run and act in r["splits"]]
        return min(times, default=None)

    def current(self, now=None, idle_limit=300):
        """(acte, temps de l'acte, temps total) du run en cours, ou None."""
        if not self.run:
            return None
        live = 0
        if self.last and now:
            # Figé si le journal n'a pas bougé depuis un moment (jeu fermé).
            try:
                idle = now.timestamp() - self.reader.path.stat().st_mtime
            except OSError:
                idle = idle_limit
            if idle < idle_limit:
                live = max(0, (now - self.last).total_seconds())
        total = self.run["elapsed"] + live
        return self.run["act"], total - sum(self.run["splits"].values()), total


def clock(seconds):
    hours, rest = divmod(int(seconds), 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02}:{secs:02}" if hours else f"{minutes}:{secs:02}"
