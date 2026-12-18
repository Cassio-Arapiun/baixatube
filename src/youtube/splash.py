"""Tela de abertura com o logo, exibida enquanto o programa carrega.

Usa só o Tkinter para aparecer antes das importações pesadas.
"""

from __future__ import annotations

import ctypes
import sys
import time
import tkinter as tk
from pathlib import Path

ASSETS = Path(__file__).with_name("assets")
MIN_SECONDS = 1.8  # tempo mínimo na tela, para o logo ser visto


class Splash:
    def __init__(self) -> None:
        if sys.platform == "win32":
            # Sem isto a imagem fica borrada em telas com escala acima de 100%.
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        self.shown_at = time.monotonic()
        self.root = tk.Tk()
        self.root.overrideredirect(True)  # sem barra de título
        image = tk.PhotoImage(file=ASSETS / "splash.png")
        tk.Label(self.root, image=image, borderwidth=0).pack()
        self.image = image  # mantém a referência viva
        width, height = image.width(), image.height()
        x = (self.root.winfo_screenwidth() - width) // 2
        y = (self.root.winfo_screenheight() - height) // 2
        self.root.geometry(f"{width}x{height}+{x}+{y}")
        self.root.attributes("-topmost", True)
        self.root.update()

    def close(self) -> None:
        while time.monotonic() - self.shown_at < MIN_SECONDS:
            self.root.update()
            time.sleep(0.02)
        self.root.destroy()
