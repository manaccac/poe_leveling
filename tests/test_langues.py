"""Anglais et espagnol : `python tests/test_langues.py`."""
import json
import re
import tempfile
from pathlib import Path

import capture
import i18n
from log import parse

route, quetes, ROOT = capture.route, capture.quetes, capture.ROOT
folder = Path(tempfile.mkdtemp())
i18n.SETTINGS_FILE = folder / "reglages.json"   # ne pas toucher à tes réglages
read = lambda kind, code: json.loads((ROOT / "i18n" / kind / f"{code}.json").read_text(encoding="utf-8"))

# Chaque langue a les mêmes textes et les mêmes variables que le français.
french = read("lang", "fr")


def variables(value):
    words = json.dumps(value, ensure_ascii=False)
    return sorted(set(re.findall(r"\{[a-z]+\}|\{dir\|\d+\}|\\\d", words)))


for code in i18n.languages():
    other = read("lang", code)
    assert other["textes"].keys() == french["textes"].keys(), (code, other["textes"].keys() ^ french["textes"].keys())
    for key, value in french["textes"].items():
        assert variables(other["textes"][key]) == variables(value), (code, key)
    assert other["consignes"].keys() == french["consignes"].keys(), code
    assert other["fleches"].keys() == french["fleches"].keys(), code
for part in ("connecteurs", "indices", "imperatifs"):
    assert [list(x)[0] for x in read("lang", "es")[part]] == [list(x)[0] for x in french[part]], part
print("fichiers de langue OK :", ", ".join(i18n.languages()))

# Ce que l'overlay décide ne dépend pas de la langue ; ce qu'il montre, si.
FRENCH = re.compile(r"\b(Tuer|Prendre|Rendre|Parler|Aller|tue|prends|sors|vers|Acte|quête|gemmes|zone inconnue)\b")
decided, shown = {}, {}
for code in ("fr", "en", "es"):
    i18n.choose(ui=code, client="en")
    self = capture.hud()
    state = []
    for i, leg in enumerate(self.tracker.legs):
        self.tracker.skip_to(i)
        self.state.data.update(area=leg.target, area_level=route.AREAS.get(leg.target, {}).get("level", 1), level=10)
        for compact in (True, False):
            self.state.data["compact"] = compact
            self.draw()
        suite = self.next_exit()
        quetes.HUD = folder / "hud.json"
        quetes.HUD.write_text(json.dumps({"suite": suite}), encoding="utf-8")
        quetes.STATE = folder / "etape.json"
        quest = quetes.Quest()
        quest.at = None
        found = quest.follow(leg.target)
        wanted = quetes.wanted(found)
        state.append([suite, found, wanted])
    self.menu()
    decided[code] = state
    quest = quetes.Quest()
    shown[code] = [str(t) for t in capture.take()] + [quetes.line(leg) or "" for leg in quest.legs]
    shown[code] += [capture.dynamique.text(None, {"zone": zone}) for zone in french["consignes"]]
    assert not [t for t in shown[code] if re.search(r"\{[a-z_|]+\}", t)], code
assert decided["fr"] == decided["en"] == decided["es"]
for code in ("en", "es"):
    left = [t for t in shown[code] if FRENCH.search(t) and t not in ("● Français", "   Français",
                                                                    "   Français (level and passives not read)",
                                                                    "   Français (sin nivel ni pasivas)")]
    assert not left, (code, len(left), left[:5])
assert "tue Hillock → sors vers Lioneye's Watch" in shown["fr"]
assert "kill Hillock → exit to Lioneye's Watch" in shown["en"]
assert "mata a Hillock → sal hacia Lioneye's Watch" in shown["es"]
assert "Find and kill Hillock" not in shown["es"] and "• Kill Hillock" in shown["en"] and "• Mata a Hillock" in shown["es"]
print("fr, en, es : mêmes décisions, textes traduits OK")

# Client non vérifié : la zone reste détectée, les autres messages ne sont lus qu'en anglais.
area = '2026/12/31 1 a [DEBUG Client 1] Generating level 2 area "1_1_2" with seed 1'
level = "2026/12/31 1 a [INFO Client 1] : Bob (Witch) is now level 5"
for code in ("en", "es", "fr", "ru"):
    i18n.choose(client=code)
    assert parse(area) == ("area", ("1_1_2", 2)) and parse(level) == ("level", ("Bob", "Witch", 5)), code
    assert i18n.log_supported() == (code == "en"), code
    assert route.area_name("1_1_2") == "The Coast"   # pas de nom officiel connu : l'anglais
i18n.choose(ui="es", client="es")
self = capture.hud()
self.state.data.update(area="1_1_2", area_level=2, level=3, compact=True)
self.draw()
assert i18n.t("journal_non_lu") in capture.take()
assert i18n.pattern("slain", name="Bob (x)").search("2026/12/31 1 a [INFO Client 1] : Bob (x) has been slain.")
print("repli du client non vérifié OK")

# Les réglages sont deux, enregistrés, et relus ; une langue sans fichier tombe sur l'anglais.
i18n.choose(ui="es", client="en", save=True)
assert json.loads(i18n.SETTINGS_FILE.read_text(encoding="utf-8")) == {"ui": "es", "client": "en"}
i18n.choose(ui="fr")
i18n._stamp = None
i18n.refresh()
assert (i18n.ui(), i18n.client()) == ("es", "en")
i18n.choose(ui="de")
assert i18n.t("acte", acte=2) == "Act 2" and i18n.tn("passifs", 2) == "★ +2 passives"
assert route.render("Kill {kill|Hillock}") == "Kill Hillock"
assert [i18n.plural_form("ru", n) for n in (1, 2, 5, 11, 21, 22)] == ["one", "few", "many", "many", "one", "few"]
assert [i18n.plural_form(c, 0) for c in ("fr", "pt-BR", "en", "es", "de")] == ["one", "one", "other", "other", "other"]
print("réglages et repli OK")
