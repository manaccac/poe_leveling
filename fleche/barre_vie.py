"""Lit le nom sur la barre de vie en haut de l'écran : le combat a commencé, le boss est donc tout près.

La lecture est faite par Windows (ocr_windows.ps1), dans un fil à part pour ne pas ralentir la flèche.
Les noms attendus sont en anglais : un jeu dans une autre langue ne sera pas reconnu.
"""
import atexit
import difflib
import json
import os
import queue
import re
import subprocess
import tempfile
import threading
from pathlib import Path

import cv2

SCRIPT = Path(__file__).parent / "ocr_windows.ps1"
LEFT, RIGHT, BOTTOM = 620, 1300, 110    # la barre, sur un écran 1920x1080 ; notre texte commence plus bas


def letters(text):
    return re.sub(r"[^a-z]", "", text.lower())


def match(lines, wanted):
    """Le boss de `wanted` écrit sur une de ces lignes (à une lettre ou deux près), ou None.

    La ligne entière doit être son nom : « Daresso's Dream » sur une porte n'est pas Daresso.
    """
    for line in lines:
        read = letters(line.split(",")[0])
        for name in wanted:
            full = letters(name)
            if read == full or read.endswith(full) and len(full) >= 6 and len(read) - len(full) <= 8:
                return name   # « Captain Arteri » pour Arteri
            if len(full) >= 6 and difflib.SequenceMatcher(None, read, full).ratio() >= 0.85:
                return name
    return None


class Reader:
    """Un lecteur Windows gardé ouvert. `look` rend le boss reconnu et l'endroit où tu étais, ou None."""

    def __init__(self):
        self.wanted_images, self.found = queue.Queue(maxsize=1), queue.Queue()
        self.process, self.broken = None, False
        self.path = Path(tempfile.gettempdir()) / f"poeleveling_barre_{os.getpid()}.png"
        threading.Thread(target=self.run, daemon=True).start()

    def look(self, image, wanted, context):
        if not self.broken and not self.wanted_images.full():
            strip = image[0:BOTTOM, LEFT:RIGHT]
            self.wanted_images.put((cv2.resize(strip, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC), wanted, context))
        return None if self.found.empty() else self.found.get()

    def read(self, image):
        if self.process is None:
            self.process = subprocess.Popen(
                ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(SCRIPT), "-Server"],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, encoding="utf-8",
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            atexit.register(self.process.kill)
        cv2.imwrite(str(self.path), image)
        self.process.stdin.write(f"{self.path}\n")
        self.process.stdin.flush()
        answer = json.loads(self.process.stdout.readline())
        return [line["text"] for line in answer] if isinstance(answer, list) else []

    def run(self):
        while True:
            image, wanted, context = self.wanted_images.get()
            try:
                name = match(self.read(image), wanted)
            except (OSError, ValueError):
                self.broken = True   # pas de lecteur sur ce PC : on s'en tient aux répliques
                return
            if name:
                self.found.put((name, context))
