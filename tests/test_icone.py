"""« Tout fermer » arrête les deux programmes, et l'icône passe à l'autre quand celui qui la montre se ferme."""
import subprocess
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from i18n.icone import kernel32  # noqa: E402

NOM = f"essai-{uuid.uuid4().hex}"   # jamais le vrai nom : ton outil peut tourner pendant l'essai
CODE = f"""
import sys, tkinter as tk
sys.path.insert(0, {str(ROOT)!r})
from i18n import icone
root = tk.Tk(); root.withdraw()
tray = icone.Icone(root, root.destroy, {NOM!r})
last = [None]
def tell():
    if (tray.icon is not None) != last[0]:
        last[0] = tray.icon is not None; print("icône" if last[0] else "sans", flush=True)
    root.after(50, tell)
tell()
root.after(20000, lambda: sys.exit(3))
def read():
    import threading
    threading.Thread(target=lambda: (sys.stdin.readline(), asked.append(1)), daemon=True).start()
asked = []; read()
def quit():
    if asked: tray.stop(); root.destroy()
    else: root.after(50, quit)
quit()
root.mainloop()
"""


def start():
    return subprocess.Popen([sys.executable, "-X", "utf8", "-c", CODE], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            encoding="utf-8")


first = start()
assert first.stdout.readline().strip() == "icône"
second, third = start(), start()
assert second.stdout.readline().strip() == third.stdout.readline().strip() == "sans"   # une seule icône
first.stdin.write("\n")
first.stdin.flush()
assert first.wait(10) == 0
time.sleep(1.5)
signal = kernel32.CreateEventW(None, True, False, f"{NOM}-fermer")
kernel32.SetEvent(signal)   # ce que fait « Tout fermer »
assert second.wait(10) == 0 and third.wait(10) == 0
said = [p.stdout.read().split() for p in (second, third)]
assert sorted(map(len, said)) == [0, 1] and ["icône"] in said, said   # un seul des deux a repris l'icône
print("icône et fermeture OK")
