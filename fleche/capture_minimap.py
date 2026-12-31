"""Capture passive pour tester la reconnaissance : lit Client.txt et photographie la fenêtre du jeu.

N'envoie aucune touche ni clic. Ne capture que si Path of Exile est au premier plan,
toutes les 4 secondes dans une zone de campagne. S'arrête après 3 heures.
"""
import ctypes
import re
import time
from ctypes import wintypes
from pathlib import Path

from PIL import ImageGrab

LOG = Path(r"C:\Program Files (x86)\Steam\steamapps\common\Path of Exile\logs\Client.txt")
OUT = Path(__file__).resolve().parent / "captures"
AREA = re.compile(rb'Generating level \d+ area "([12]_\d+_[^"]+)" with seed (\d+)')
user32 = ctypes.windll.user32


def game_box():
    """Rectangle de la fenêtre du jeu si elle est au premier plan, sinon None."""
    hwnd = user32.GetForegroundWindow()
    title = ctypes.create_unicode_buffer(64)
    user32.GetWindowTextW(hwnd, title, 64)
    if title.value != "Path of Exile":
        return None
    rect = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    return rect.left, rect.top, rect.right, rect.bottom


def main():
    user32.SetProcessDPIAware()
    OUT.mkdir(exist_ok=True)
    offset, zone, entered, last, count = max(0, LOG.stat().st_size - 200_000), None, 0.0, 0.0, 0
    end = time.time() + 3 * 3600
    while time.time() < end and count < 600:
        with LOG.open("rb") as handle:
            handle.seek(offset)
            data = handle.read()
        offset += data.rfind(b"\n") + 1
        if b"Generating level" in data:
            matches = AREA.findall(data)
            last_line = data[data.rfind(b"Generating level"):]
            zone = None
            if matches and AREA.match(last_line) and b"town" not in matches[-1][0]:
                zone, entered = (matches[-1][0].decode(), matches[-1][1].decode()), time.time()
                print("zone", zone[0], flush=True)
        now = time.time()
        if zone and now - entered >= 3 and now - last >= 4:
            box = game_box()
            if box:
                ImageGrab.grab(bbox=box, all_screens=True).save(OUT / f"{zone[0]}__{zone[1]}__{int(now - entered):02}s.png")
                count, last = count + 1, now
        time.sleep(0.5)
    print("terminé,", count, "captures")


if __name__ == "__main__":
    main()
