"""La flèche dit où courir : le chemin reconnu passe avant la porte vue. Essai dans la vraie boucle."""
import json
import queue
import tempfile
import threading
import time
from pathlib import Path

import numpy as np

import atlas
import direction
import dynamique
import i18n
import partage_layouts
import quetes

temp = Path(tempfile.mkdtemp())
i18n.SETTINGS_FILE, quetes.STATE, quetes.HUD = temp / "reglages.json", temp / "etape.json", temp / "hud.json"
i18n.choose(ui="fr")
say = json.loads((direction.ROOT.parent / "i18n" / "lang" / "fr.json").read_text(encoding="utf-8"))["textes"]

# textes : le chemin et la distance ; un boss n'est pas une sortie
known = {"niveau": "reconnu", "arrive": False, "reste": 600}
assert dynamique.text(known) == say["chemin_loin"]
assert dynamique.text({**known, "reste": 100}) == say["chemin_bientot"]
assert dynamique.text({**known, "arrive": True}) == say["sortie_la"]
assert dynamique.text(known, sortie=False) == say["sur"]

HERE, DOOR = np.array((1500, 1500)), np.array((2100, 1500))   # la porte est à droite
state = {"portes": [], "but": DOOR / 2}


class Still(direction.Tracker):
    """Joueur immobile sur une map lue sans erreur."""
    def feed(self, image):
        self.entrance, self.proven, self.blind = np.array((1400, 1700)), True, 0
        self.pixels = 0
        self.path.append(HERE)
        self.confirmed = [self.entrance, *state["portes"]]
        return True


log, notes = temp / "Client.txt", []
line = '2026/12/31 10:00:00 1 abc [DEBUG Client 1] Generating level 5 area "%s" with seed %d\n'
log.write_text(line % ("1_1_town", 1))
direction.LOG, direction.note, direction.Tracker = log, notes.append, Still
atlas.save = lambda *a, **k: None
partage_layouts.en_fond = lambda: None   # aucun réseau pendant l'essai
direction.cv2.imwrite = lambda *a: True
direction.np.savez_compressed = lambda *a, **k: None
direction.grab = lambda: np.zeros((1080, 1920, 3), np.uint8)
direction.reglages_jeu.probleme = lambda: None
direction.Guide.expects = lambda *a: True   # les plans mettent la sortie à cette porte, même sans partie enregistrée
direction.morceaux.Doubt.against = lambda *a: state.get("doute", False)
# le chemin reconnu part vers le haut : un détour avant la porte
direction.dynamique.estimate = lambda guide, here: {
    "cap": 90.0, "niveau": "reconnu", "nom": "essai", "note": 0.9, "but": state["but"], "reste": 600.0,
    "deja_vu": True, "arrive": False}

results = queue.Queue()
threading.Thread(target=direction.watch, args=(results,), daemon=True).start()
time.sleep(1)
with log.open("a") as handle:
    handle.write(line % ("1_1_2", 2))


def shown(**change):
    """(flèche, texte, sûr) du 3e affichage après le changement : la flèche a fini de tourner."""
    state.update(change)
    time.sleep(0.2)
    while not results.empty():
        results.get()
    for _ in range(5):
        angle, text, sure, _, _ = results.get(timeout=60)
    return angle and round(angle), text, sure


try:
    # map reconnue, porte pas encore vue : la flèche suit le détour
    assert shown() == (90, say["chemin_loin"], True), shown()
    # la porte apparaît là où le plan la met : la flèche garde le chemin, même si des morceaux doutent
    assert shown(portes=[DOOR], doute=True) == (90, say["chemin_loin"], True), shown()
    # doute sans porte vue : orange
    angle, _, sure = shown(portes=[])
    assert (angle, sure) == (90, False)
    # le guide vise une zone plus loin (ancienne zone rejouée) : la flèche mène à la sortie
    quetes.HUD.write_text(json.dumps({"suite": {"zone": "1_1_2", "cible": "1_1_9", "mode": "sortie", "vers": "1_1_9"}}))
    time.sleep(1.5)
    assert shown(doute=False) == (90, say["chemin_loin"], True), shown()
    assert any("quête d'après le HUD TP" in n for n in notes)
finally:
    errors = [n for n in notes if n.startswith("erreur")]
    assert not errors, errors[:3]
print("flèche sur le chemin OK")
