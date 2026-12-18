"""Interface gráfica (CustomTkinter), com layout que se adapta à largura da janela."""

from __future__ import annotations

import ctypes
import queue
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk
from yt_dlp.utils import DownloadCancelled

from youtube import downloader
from youtube.splash import ASSETS, Splash

BEST = "Melhor disponível"
DEFAULT_QUALITIES = [2160, 1440, 1080, 720, 480, 360, 240, 144]
VIDEO, AUDIO = "Vídeo", "Somente áudio"
THEMES = {"Sistema": "system", "Claro": "light", "Escuro": "dark"}

# Larguras (em pixels lógicos) em que o layout muda.
WIDE = 760  # a partir daqui, os cartões ficam lado a lado
NARROW = 520  # abaixo disto, botões descem para a linha de baixo

# Cores no formato (tema claro, tema escuro).
BACKGROUND = ("#f2f3f7", "#121318")
CARD = ("#ffffff", "#1c1e26")
MUTED = ("#646a78", "#9aa0ae")
ACCENT = ("#e5323b", "#e5484d")
ACCENT_HOVER = ("#c4242c", "#c93b40")
SECONDARY = ("#e6e8ee", "#2b2e39")
SECONDARY_HOVER = ("#d8dbe4", "#373b48")
TEXT = ("#1c1e26", "#eceef2")


class App(ctk.CTkFrame):
    def __init__(self, root: ctk.CTk) -> None:
        super().__init__(root, fg_color=BACKGROUND, corner_radius=0)
        self.root = root
        self.events: queue.Queue = queue.Queue()  # threads -> interface
        self.cancel = threading.Event()
        self.busy = False
        self.layout: tuple[bool, bool] | None = None  # (larga, estreita)

        self.url = tk.StringVar()
        self.mode = tk.StringVar(value=VIDEO)
        self.video_format = tk.StringVar(value="mp4")
        self.quality = tk.StringVar(value=BEST)
        self.audio_format = tk.StringVar(value="mp3")
        self.bitrate = tk.StringVar(value="192")
        self.playlist = tk.BooleanVar(value=False)
        self.folder = tk.StringVar(value=str(Path.home() / "Downloads"))
        self.info = tk.StringVar(value="Cole o link e clique em Analisar (opcional).")
        self.status = tk.StringVar(value="Pronto.")

        self._build()
        self._update_fields()
        # Outro link: as qualidades analisadas antes não valem mais.
        self.url.trace_add("write", lambda *_: self._reset_qualities())
        self.bind("<Configure>", self._on_resize)
        self.after(100, self._poll)

    # ---------- montagem da tela ----------
    def _build(self) -> None:
        self.pack(fill="both", expand=True)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)

        # Cabeçalho
        self.header = ctk.CTkFrame(self, fg_color="transparent")
        self.header.grid(row=0, column=0, sticky="ew", padx=20, pady=(16, 8))
        self.header.columnconfigure(0, weight=1)
        self.title_label = ctk.CTkLabel(
            self.header, text="▶  YouTube Downloader", font=self._font(22, "bold")
        )
        self.title_label.grid(row=0, column=0, sticky="w")
        self.theme_button = self._segmented(self.header, list(THEMES), command=self._set_theme)
        self.theme_button.set("Sistema")

        # Área central, com rolagem quando a janela é baixa
        self.body = ctk.CTkScrollableFrame(self, fg_color="transparent", corner_radius=0)
        self.body.grid(row=1, column=0, sticky="nsew", padx=8)
        self.body.columnconfigure(0, weight=1)

        self.link_card = self._card("Link do vídeo")
        self.url_entry = ctk.CTkEntry(
            self.link_card, textvariable=self.url, height=40, corner_radius=10, border_width=1
        )
        self.url_entry.grid(row=1, column=0, sticky="ew", padx=16)
        self.url_entry.bind("<Return>", lambda _e: self.analyze())
        self.url_entry.focus_set()
        self.analyze_button = self._button(self.link_card, "Analisar", self.analyze)
        self.info_label = ctk.CTkLabel(
            self.link_card,
            textvariable=self.info,
            text_color=MUTED,
            anchor="w",
            justify="left",
        )
        self.info_label.grid(row=3, column=0, columnspan=2, sticky="ew", padx=16, pady=(6, 12))

        # Cartão de formato
        self.format_card = self._card("Formato")
        self.mode_button = self._segmented(
            self.format_card, [VIDEO, AUDIO], variable=self.mode, command=self._update_fields
        )
        self.mode_button.grid(row=1, column=0, sticky="ew", padx=16)

        self.video_panel = self._panel(self.format_card)
        self._label(self.video_panel, "Arquivo", 0)
        self._segmented(
            self.video_panel, list(downloader.VIDEO_FORMATS), variable=self.video_format
        ).grid(row=1, column=0, sticky="ew")
        self._label(self.video_panel, "Qualidade", 2)
        self.quality_menu = self._menu(self.video_panel, self.quality, [])
        self.quality_menu.grid(row=3, column=0, sticky="ew")
        self._reset_qualities()

        self.audio_panel = self._panel(self.format_card)
        self._label(self.audio_panel, "Arquivo", 0)
        self._menu(
            self.audio_panel,
            self.audio_format,
            list(downloader.AUDIO_FORMATS),
            command=self._update_fields,
        ).grid(row=1, column=0, sticky="ew")
        self._label(self.audio_panel, "Taxa (kbps)", 2)
        self.bitrate_button = self._segmented(
            self.audio_panel, list(downloader.AUDIO_BITRATES), variable=self.bitrate
        )
        self.bitrate_button.grid(row=3, column=0, sticky="ew")

        # Cartão de destino
        self.dest_card = self._card("Destino")
        ctk.CTkEntry(
            self.dest_card,
            textvariable=self.folder,
            height=36,
            corner_radius=10,
            border_width=1,
        ).grid(row=1, column=0, sticky="ew", padx=16)
        self._button(self.dest_card, "Escolher pasta…", self._choose_folder).grid(
            row=2, column=0, sticky="ew", padx=16, pady=(10, 0)
        )
        ctk.CTkSwitch(
            self.dest_card,
            text="Baixar playlist inteira",
            variable=self.playlist,
            progress_color=ACCENT,
        ).grid(row=3, column=0, sticky="w", padx=16, pady=16)

        # Rodapé fixo: progresso e ações sempre visíveis
        footer = ctk.CTkFrame(self, fg_color=CARD, corner_radius=14)
        footer.grid(row=2, column=0, sticky="ew", padx=20, pady=(8, 16))
        footer.columnconfigure(0, weight=1)
        self.progress = ctk.CTkProgressBar(footer, height=8, progress_color=ACCENT)
        self.progress.set(0)
        self.progress.grid(row=0, column=0, columnspan=2, sticky="ew", padx=16, pady=(16, 6))
        self.status_label = ctk.CTkLabel(
            footer, textvariable=self.status, text_color=MUTED, anchor="w", justify="left"
        )
        self.status_label.grid(row=1, column=0, sticky="ew", padx=16, pady=(0, 12))
        self.buttons = ctk.CTkFrame(footer, fg_color="transparent")
        self.buttons.columnconfigure((0, 1), weight=1)
        self.cancel_button = self._button(self.buttons, "Cancelar", self._cancel)
        self.cancel_button.configure(state="disabled", height=40, width=110)
        self.cancel_button.grid(row=0, column=0, sticky="ew", padx=(0, 8))
        self.download_button = ctk.CTkButton(
            self.buttons,
            text="⬇  Baixar",
            command=self.start_download,
            height=40,
            width=150,
            corner_radius=10,
            font=self._font(15, "bold"),
            fg_color=ACCENT,
            hover_color=ACCENT_HOVER,
            text_color="#ffffff",
        )
        self.download_button.grid(row=0, column=1, sticky="ew")

        self._apply_layout(wide=True, narrow=False)

    def _font(self, size: int, weight: str = "normal") -> ctk.CTkFont:
        return ctk.CTkFont(size=size, weight=weight)

    def _card(self, title: str) -> ctk.CTkFrame:
        card = ctk.CTkFrame(self.body, fg_color=CARD, corner_radius=14)
        card.columnconfigure(0, weight=1)
        ctk.CTkLabel(card, text=title, font=self._font(15, "bold")).grid(
            row=0, column=0, sticky="w", padx=16, pady=(12, 8)
        )
        return card

    def _panel(self, parent) -> ctk.CTkFrame:
        panel = ctk.CTkFrame(parent, fg_color="transparent")
        panel.columnconfigure(0, weight=1)
        return panel

    def _label(self, parent, text: str, row: int) -> None:
        ctk.CTkLabel(parent, text=text, text_color=MUTED, height=20).grid(
            row=row, column=0, sticky="w", pady=(10, 4)
        )

    def _button(self, parent, text: str, command) -> ctk.CTkButton:
        return ctk.CTkButton(
            parent,
            text=text,
            command=command,
            height=36,
            corner_radius=10,
            fg_color=SECONDARY,
            hover_color=SECONDARY_HOVER,
            text_color=TEXT,
        )

    def _segmented(self, parent, values: list[str], **kwargs) -> ctk.CTkSegmentedButton:
        return ctk.CTkSegmentedButton(
            parent,
            values=values,
            height=34,
            corner_radius=10,
            fg_color=SECONDARY,
            unselected_color=SECONDARY,
            unselected_hover_color=SECONDARY_HOVER,
            selected_color=ACCENT,
            selected_hover_color=ACCENT_HOVER,
            # Uma cor de texto para todos os segmentos: precisa contrastar com os dois fundos.
            text_color=("#000000", "#ffffff"),
            **kwargs,
        )

    def _menu(self, parent, variable, values: list[str], command=None) -> ctk.CTkOptionMenu:
        return ctk.CTkOptionMenu(
            parent,
            variable=variable,
            values=values,
            command=command,
            height=36,
            corner_radius=10,
            fg_color=SECONDARY,
            button_color=SECONDARY,
            button_hover_color=SECONDARY_HOVER,
            text_color=TEXT,
        )

    # ---------- layout responsivo ----------
    def _on_resize(self, event: tk.Event) -> None:
        scale = ctk.ScalingTracker.get_widget_scaling(self)
        width = event.width / scale
        wide, narrow = width >= WIDE, width < NARROW
        if (wide, narrow) != self.layout:
            self._apply_layout(wide, narrow)
        # Quebra de linha dos textos longos acompanha a largura.
        self.info_label.configure(wraplength=max(width - 110, 200))
        self.status_label.configure(wraplength=max(width - (90 if not wide else 380), 200))

    def _apply_layout(self, wide: bool, narrow: bool) -> None:
        self.layout = (wide, narrow)

        self.link_card.grid(row=0, column=0, columnspan=2, sticky="ew", padx=12, pady=6)
        if wide:
            self.body.columnconfigure((0, 1), weight=1, uniform="cards")
            self.format_card.grid(row=1, column=0, columnspan=1, sticky="nsew", padx=12, pady=6)
            self.dest_card.grid(row=1, column=1, columnspan=1, sticky="nsew", padx=12, pady=6)
        else:
            self.body.columnconfigure(0, weight=1, uniform="")
            self.body.columnconfigure(1, weight=0, uniform="")
            self.format_card.grid(row=1, column=0, columnspan=2, sticky="ew", padx=12, pady=6)
            self.dest_card.grid(row=2, column=0, columnspan=2, sticky="ew", padx=12, pady=6)

        if narrow:
            self.theme_button.grid(row=1, column=0, sticky="ew", pady=(8, 0))
            self.analyze_button.grid(row=2, column=0, sticky="ew", padx=16, pady=(8, 0))
            self.buttons.grid(
                row=2, column=0, columnspan=2, sticky="ew", padx=16, pady=(0, 16)
            )
        else:
            self.theme_button.grid(row=0, column=1, sticky="e", pady=0)
            self.analyze_button.grid(row=1, column=1, sticky="e", padx=(0, 16), pady=0)
            self.buttons.grid(
                row=1, column=1, columnspan=1, sticky="e", padx=(0, 16), pady=(0, 16)
            )

    def _set_theme(self, choice: str) -> None:
        ctk.set_appearance_mode(THEMES[choice])

    # ---------- estado dos campos ----------
    def _set_qualities(self, qualities: list[int]) -> None:
        values = [BEST, *(f"{q}p" for q in qualities)]
        self.quality_menu.configure(values=values)
        if self.quality.get() not in values:
            self.quality.set(BEST)

    def _reset_qualities(self) -> None:
        self._set_qualities(DEFAULT_QUALITIES)

    def _update_fields(self, _choice: str = "") -> None:
        """Mostra só as opções do tipo escolhido."""
        shown, hidden = self.video_panel, self.audio_panel
        if self.mode.get() == AUDIO:
            shown, hidden = hidden, shown
        hidden.grid_remove()
        shown.grid(row=2, column=0, sticky="ew", padx=16, pady=(0, 16))
        lossy = self.audio_format.get() in downloader.LOSSY_FORMATS
        self.bitrate_button.configure(state="normal" if lossy else "disabled")

    def _choose_folder(self) -> None:
        folder = filedialog.askdirectory(initialdir=self.folder.get())
        if folder:
            self.folder.set(folder)

    # ---------- ações ----------
    def _get_url(self) -> str | None:
        url = self.url.get().strip()
        if not url.startswith(("http://", "https://")):
            messagebox.showwarning("Link", "Cole um link começando com http:// ou https://")
            return None
        return url

    def _set_busy(self, busy: bool, cancellable: bool = False) -> None:
        self.busy = busy
        state = "disabled" if busy else "normal"
        self.analyze_button.configure(state=state)
        self.download_button.configure(state=state)
        self.cancel_button.configure(state="normal" if busy and cancellable else "disabled")

    def analyze(self) -> None:
        if self.busy or not (url := self._get_url()):
            return
        self._set_busy(True)
        self.status.set("Analisando o link…")
        playlist = self.playlist.get()

        def work() -> None:
            try:
                self.events.put(("info", url, downloader.fetch_info(url, playlist)))
            except Exception as error:
                self.events.put(("error", str(error)))

        threading.Thread(target=work, daemon=True).start()

    def start_download(self) -> None:
        if self.busy or not (url := self._get_url()):
            return
        if not self.folder.get().strip():
            messagebox.showwarning("Pasta", "Escolha a pasta de destino.")
            return
        quality = self.quality.get()
        request = downloader.DownloadRequest(
            url=url,
            folder=Path(self.folder.get().strip()),
            audio_only=self.mode.get() == AUDIO,
            video_format=self.video_format.get(),
            quality=None if quality == BEST else int(quality.removesuffix("p")),
            audio_format=self.audio_format.get(),
            bitrate=self.bitrate.get(),
            playlist=self.playlist.get(),
        )
        self.cancel.clear()
        self.progress.set(0)
        self._set_busy(True, cancellable=True)
        self.status.set("Iniciando…")
        threading.Thread(target=self._download_worker, args=(request,), daemon=True).start()

    def _download_worker(self, request: downloader.DownloadRequest) -> None:
        def check_cancel() -> None:
            if self.cancel.is_set():
                raise DownloadCancelled()

        def on_progress(data: dict) -> None:
            check_cancel()
            self.events.put(("progress", data))

        def on_postprocess(data: dict) -> None:
            check_cancel()
            if data["status"] == "started":
                self.events.put(("status", "Processando com FFmpeg…"))

        try:
            code = downloader.download(request, on_progress, on_postprocess)
            self.events.put(("done", code, str(request.folder)))
        except DownloadCancelled:
            self.events.put(("cancelled",))
        except Exception as error:
            self.events.put(("error", str(error)))

    def _cancel(self) -> None:
        self.cancel.set()
        self.cancel_button.configure(state="disabled")
        self.status.set("Cancelando…")

    # ---------- eventos vindos das threads ----------
    def _poll(self) -> None:
        while not self.events.empty():
            kind, *data = self.events.get()
            if kind == "progress":
                self._show_progress(data[0])
            elif kind == "status":
                self.status.set(data[0])
            elif kind == "info":
                url, info = data
                self._set_busy(False)
                if url != self.url.get().strip():
                    continue  # o link mudou durante a análise
                details = " · ".join(filter(None, (info.uploader, info.duration)))
                self.info.set(f"{info.title}\n{details}".strip())
                if info.is_playlist:
                    self._reset_qualities()
                else:
                    self._set_qualities(info.qualities)
                if info.is_playlist and not self.playlist.get():
                    self.status.set("Para baixar, marque “Baixar playlist inteira”.")
                else:
                    self.status.set("Pronto para baixar.")
            elif kind == "done":
                code, folder = data
                self._set_busy(False)
                if code == 0:
                    self.progress.set(1)
                    self.status.set(f"Concluído! Salvo em {folder}")
                else:
                    self.status.set("Terminou com erros: alguns itens não foram baixados.")
            elif kind == "cancelled":
                self._set_busy(False)
                self.progress.set(0)
                self.status.set("Download cancelado.")
            elif kind == "error":
                self._set_busy(False)
                self.status.set("Falhou.")
                messagebox.showerror("Erro", data[0])
        self.after(100, self._poll)

    def _show_progress(self, data: dict) -> None:
        if self.cancel.is_set() or data["status"] != "downloading":
            return
        total = data.get("total_bytes") or data.get("total_bytes_estimate")
        done = data.get("downloaded_bytes", 0)
        if total:
            self.progress.set(min(done / total, 1))
        parts = [f"Baixando… {done / 1e6:.1f} MB"]
        if total:
            parts[0] += f" de {total / 1e6:.1f} MB"
        if speed := data.get("speed"):
            parts.append(f"{speed / 1e6:.1f} MB/s")
        if (eta := data.get("eta")) is not None:
            parts.append(f"restam {int(eta)}s")
        item = data.get("info_dict", {})
        if item.get("playlist_index"):
            parts.insert(0, f"Item {item['playlist_index']}/{item.get('n_entries', '?')}")
        self.status.set(" · ".join(parts))


def main(splash: Splash | None = None) -> None:
    if splash:
        splash.close()  # fecha antes de criar a janela principal
    if sys.platform == "win32":
        # Faz a barra de tarefas usar o nosso ícone, e não o do Python.
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("youtube.downloader")
    ctk.set_appearance_mode("system")
    root = ctk.CTk(fg_color=BACKGROUND)
    root.title("YouTube Downloader")
    icon = str(ASSETS / "icon.ico")
    root.iconbitmap(icon)  # também impede o CustomTkinter de pôr o ícone dele
    root.iconbitmap(default=icon)  # caixas de diálogo
    root.geometry("860x640")
    root.minsize(380, 480)
    App(root)
    root.mainloop()
