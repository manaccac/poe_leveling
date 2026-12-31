"""PoELeveling.exe : lance le HUD et la flèche. Le code et tes données restent dans le dossier app/ à côté."""
import ctypes
import runpy
import subprocess
import sys
from pathlib import Path

APP = (Path(sys.executable).parent / "app") if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
ROLES = {"hud": APP / "hud" / "hud" / "app.py", "fleche": APP / "fleche" / "direction.py"}


def moi():
    return [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, __file__]


def main():
    args = sys.argv[1:]
    if not args:   # double-clic : un processus par fenêtre, comme les deux .bat
        for role in ROLES:
            subprocess.Popen(moi() + [role])
        return
    verifier = args[0] == "verifier"
    role = args[1] if verifier else args[0]
    script = ROLES[role]
    sys.path.insert(0, str(script.parent))
    if verifier:   # charge tout sans ouvrir de fenêtre
        runpy.run_path(str(script), run_name="verification")
        (APP / f"verification-{role}.txt").write_text("OK", encoding="utf-8")
        return
    verrou = ctypes.windll.kernel32.CreateMutexW(None, False, f"PoELeveling-{role}")
    if ctypes.windll.kernel32.GetLastError() == 183:   # déjà lancé
        return
    sys.argv = [str(script)] + args[1:]
    runpy.run_path(str(script), run_name="__main__")
    del verrou


if __name__ == "__main__":
    main()
