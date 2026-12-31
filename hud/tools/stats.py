"""Toutes les stats de tes campagnes, tirées du journal du jeu, écrites dans STATS.md."""
import collections
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "hud"))

from log import AREA, CANDIDATES  # noqa: E402
import i18n  # noqa: E402
from route import area_name, is_town  # noqa: E402
from timer import clock, stamp  # noqa: E402

log = next(Path(p) for p in CANDIDATES if Path(p).exists())
runs, run, area, since, previous = [], None, None, None, ""


def close(moment):
    global area
    if run and area and moment:
        run["segments"].append((area, max(0, (moment - since).total_seconds()), run["act"]))
    area = None


for line in log.open(encoding="utf-8", errors="replace"):
    if "LOG FILE OPENING" in line:
        close(stamp(previous))
        continue
    if match := AREA.search(line):
        new, moment = match[2], stamp(line)
        close(moment)
        if new == "1_1_1":
            run = {"segments": [], "act": 1, "name": None, "class": "?", "level": 1, "date": moment,
                   "deaths": [], "done": False}
            runs.append(run)
        if run:
            if new.startswith("MapWorlds"):
                run = None
                continue
            if (m := re.match(r"[12]_(\d+)_", new)) and int(m[1]) == run["act"] + 1:
                run["act"] += 1
            if run["act"] == 11:
                run["done"], run = True, None
            else:
                area, since = new, moment
    elif run:
        if m := i18n.pattern("level").search(line):
            if run["name"] in (None, m[1]):
                run["name"], run["level"] = m[1], int(m[3])
                run["class"] = line.split(m[1] + " (", 1)[1].split(")")[0]
        elif run["name"] and i18n.pattern("slain", name=run["name"]).search(line):
            run["deaths"].append((run["act"], area_name(area) if area else "?"))
    if line[:1] == "2":
        previous = line
close(stamp(previous))
runs = [r for r in runs if r["segments"]]


def kind(a):
    if a.startswith("Hideout"):
        return "Hideout"
    if "Labyrinth" in a:
        return "Lab"
    return "Ville" if is_town(a) else "Zones"


def table(header, rows):
    return ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)] + \
           ["| " + " | ".join(map(str, row)) + " |" for row in rows] + [""]


def cell(seconds):
    return clock(seconds) if seconds else "–"


names = [f"{r['name'] or '?'} ({r['date']:%d/%m})" for r in runs]
out = ["# Mes stats de campagne", "",
       "Temps jeu ouvert (pauses et AFK compris). Source : Client.txt.", "", "## Vue d'ensemble", ""]
overview = []
for r, name in zip(runs, names):
    by = collections.Counter()
    visits = collections.Counter()
    for a, seconds, _ in r["segments"]:
        by[kind(a)] += seconds
        visits[kind(a)] += 1
    overview.append([name, r["class"], r["level"], "oui" if r["done"] else f"non (acte {r['act']})",
                     cell(sum(by.values())), cell(by["Zones"]), cell(by["Ville"]), cell(by["Hideout"]),
                     cell(by["Lab"]), visits["Ville"] + visits["Hideout"], len(r["deaths"])])
out += table(["Perso", "Classe", "Niv.", "Fini", "Total", "Zones", "Ville", "Hideout", "Lab",
              "Visites ville/HO", "Morts"], overview)

for title, want in (("Temps par acte", None), ("Ville par acte", "Ville"), ("Morts par acte", "deaths")):
    rows = []
    for act in range(1, 11):
        row = [act]
        for r in runs:
            if want == "deaths":
                reached = any(x == act for _, _, x in r["segments"])
                row.append(sum(a == act for a, _ in r["deaths"]) if reached else "–")
            else:
                row.append(cell(sum(s for a, s, x in r["segments"] if x == act and (not want or kind(a) == want))))
        rows.append(row)
    out += [f"## {title}", ""] + table(["Acte"] + names, rows)

out += ["## Temps par zone", "", "Cumul de tous les passages ; ☠ = morts dans la zone.", ""]
for act in range(1, 11):
    order = list(dict.fromkeys(area_name(a) for r in runs for a, _, x in r["segments"]
                               if x == act and kind(a) == "Zones"))
    rows = []
    for zone in order:
        row, times = [zone], []
        for r in runs:
            total = sum(s for a, s, x in r["segments"] if x == act and area_name(a) == zone)
            dead = sum(d == (act, zone) for d in r["deaths"])
            times += [total] if total > 20 else []
            row.append(cell(total) + (f" ☠{dead}" if dead else ""))
        rows.append(row + [cell(min(times, default=0))])
    out += [f"### Acte {act}", ""] + table(["Zone"] + names + ["Meilleur"], rows)

(ROOT / "STATS.md").write_text("\n".join(out), encoding="utf-8")
print("\n".join(out[:out.index("## Ville par acte")]))
deaths = collections.Counter(zone for r in runs for _, zone in r["deaths"])
print("zones les plus mortelles :", deaths.most_common(5))
print("total morts :", sum(deaths.values()), "| heures :", round(sum(s for r in runs for _, s, _ in r["segments"]) / 3600, 1))
