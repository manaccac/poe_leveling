"""Icône près de l'horloge (souvent dans les icônes cachées) : « Tout fermer » arrête le guide et la flèche.

Ce sont deux programmes : un signal Windows partagé les prévient tous les deux. Un seul montre l'icône ;
s'il se ferme (✕ ou F10), l'autre la reprend."""
import ctypes
from ctypes import wintypes

import i18n

NOM = "PoELeveling"
LIBRE = (0, 0x80)   # verrou obtenu, ou laissé par un programme arrêté
kernel32 = ctypes.WinDLL("kernel32")
kernel32.CreateEventW.argtypes = (wintypes.LPVOID, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR)
kernel32.CreateMutexW.argtypes = (wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR)
kernel32.CreateEventW.restype = kernel32.CreateMutexW.restype = wintypes.HANDLE
kernel32.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
kernel32.WaitForSingleObject.restype = wintypes.DWORD
kernel32.SetEvent.argtypes = kernel32.ReleaseMutex.argtypes = kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)


def dessin():
    """Une flèche verte sur un rond sombre, comme celle du jeu."""
    from PIL import Image, ImageDraw
    image = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    pen = ImageDraw.Draw(image)
    pen.ellipse((2, 2, 62, 62), fill="#14110f", outline="#e0b354", width=5)
    pen.polygon([(32, 12), (50, 34), (38, 34), (38, 50), (26, 50), (26, 34), (14, 34)], fill="#5dff5d")
    return image


class Icone:
    """À créer dans le fil de la fenêtre : `fermer` est appelé dans ce fil quand on choisit « Tout fermer »."""

    def __init__(self, root, fermer, nom=NOM):
        self.root, self.fermer, self.icon, self.language = root, fermer, None, None
        self.signal = kernel32.CreateEventW(None, True, False, f"{nom}-fermer")
        self.lock = kernel32.CreateMutexW(None, False, f"{nom}-icone")
        self.tried = self.stopped = False
        self.veille()

    def veille(self):
        if self.stopped:
            return
        if kernel32.WaitForSingleObject(self.signal, 0) == 0:
            self.stop()
            self.fermer()
            return
        if not self.tried and kernel32.WaitForSingleObject(self.lock, 0) in LIBRE:
            self.tried = True
            self.montrer()
        if self.icon and self.language != i18n.ui():
            self.language = i18n.ui()
            self.icon.update_menu()
        self.root.after(300, self.veille)

    def montrer(self):
        try:
            import pystray
            self.icon = pystray.Icon(NOM, dessin(), "PoE Leveling", pystray.Menu(
                pystray.MenuItem(lambda _item: i18n.t("menu_tout_fermer"), lambda *_: kernel32.SetEvent(self.signal))))
            self.icon.run_detached()
        except Exception as error:   # sans icône, le reste marche comme avant
            self.icon = None
            print(f"icône indisponible : {error!r}")

    def stop(self):
        """Retire l'icône et rend la place à l'autre programme. Sans effet la deuxième fois."""
        if self.stopped:
            return
        self.stopped = True
        if self.icon:
            self.icon.stop()
            self.icon = None
        if self.tried:
            kernel32.ReleaseMutex(self.lock)
        for handle in (self.signal, self.lock):
            kernel32.CloseHandle(handle)
