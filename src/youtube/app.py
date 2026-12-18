"""Interface gráfica (CustomTkinter), com layout que se adapta à largura da janela."""

from __future__ import annotations

import ctypes
import queue
import sys
import threading
import tkinter as tk
import webbrowser
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import replace
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk
from PIL import Image
from yt_dlp.utils import DownloadCancelled

from youtube import __author__, __version__, downloader
from youtube.playlist_view import PlaylistView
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
SEARCH_DELAY = 800  # ms sem digitar antes de pesquisar
MIN_SEARCH = 3  # letras
THUMBNAIL = (112, 63)  # miniaturas da pesquisa (16:9)
PREVIEW = (240, 180)  # tamanho máximo da miniatura do link
REPOSITORY = "https://github.com/Cassio-Arapiun/baixatube"

ACCENT = ("#e5323b", "#e5484d")
ACCENT_HOVER = ("#c4242c", "#c93b40")
BLUE = ("#1d63d8", "#2f74e0")  # download em andamento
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

        self.url = tk.StringVar()  # link ou termo de pesquisa
        self.search_timer: str | None = None
        self.searched = ""  # último termo pesquisado
        self.results: list[tuple[ctk.CTkButton, downloader.SearchResult]] = []
        self.width = 860.0
        # Cinza no lugar da miniatura até ela chegar, para a lista não "pular".
        self.placeholder = ctk.CTkImage(Image.new("RGB", THUMBNAIL, "#808080"), size=THUMBNAIL)
        self.mode = tk.StringVar(value=VIDEO)
        self.video_format = tk.StringVar(value="mp4")
        self.quality = tk.StringVar(value=BEST)
        self.audio_format = tk.StringVar(value="mp3")
        self.bitrate = tk.StringVar(value="192")
        self.playlist = tk.BooleanVar(value=False)
        self.folder = tk.StringVar(value=str(Path.home() / "Downloads"))
        self.info = tk.StringVar(value="Cole um link ou digite o nome do vídeo.")
        self.status = tk.StringVar(value="Pronto.")
        self.analyzing: tuple[str, bool] | None = None  # análise em andamento
        self.requested: tuple | None = None  # escolhas do download em andamento
        self.downloaded: tuple | None = None  # escolhas do último download concluído
        self.about: ctk.CTkToplevel | None = None
        self.dialog: ctk.CTkToplevel | None = None  # aviso de arquivo repetido
        self.listing = False  # a lista da playlist mostra o download em andamento
        self.active_video = ""
        self.pool = ThreadPoolExecutor(max_workers=5)  # miniaturas da playlist

        self._build()
        self._update_fields()
        self.url.trace_add("write", lambda *_: self._on_text())
        for variable in self._choices():
            variable.trace_add("write", lambda *_: self._refresh_download_button())
        self.playlist.trace_add("write", lambda *_: self.analyze())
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
            self.header, text="▶  baixatube", font=self._font(22, "bold")
        )
        self.title_label.grid(row=0, column=0, sticky="w")
        self.actions = ctk.CTkFrame(self.header, fg_color="transparent")
        self.actions.columnconfigure(0, weight=1)
        self.theme_button = self._segmented(self.actions, list(THEMES), command=self._set_theme)
        self.theme_button.set("Sistema")
        self.theme_button.grid(row=0, column=0, sticky="ew", padx=(0, 8))
        about_button = self._button(self.actions, "Sobre", self._show_about)
        about_button.configure(width=70)
        about_button.grid(row=0, column=1)

        # Área central, com rolagem quando a janela é baixa
        self.body = ctk.CTkScrollableFrame(self, fg_color="transparent", corner_radius=0)
        self.body.grid(row=1, column=0, sticky="nsew", padx=8)
        self.body.columnconfigure(0, weight=1)

        self.link_card = self._card("Link ou nome do vídeo")
        self.url_entry = ctk.CTkEntry(
            self.link_card, textvariable=self.url, height=40, corner_radius=10, border_width=1
        )
        self.url_entry.grid(row=1, column=0, sticky="ew", padx=16)
        self.url_entry.bind("<Return>", lambda _e: self._submit())
        self.url_entry.focus_set()
        self.analyze_button = self._button(self.link_card, "Pesquisar", self._submit)
        self.info_label = ctk.CTkLabel(
            self.link_card,
            textvariable=self.info,
            text_color=MUTED,
            anchor="w",
            justify="left",
        )
        self.info_label.grid(row=4, column=0, columnspan=2, sticky="ew", padx=16, pady=(6, 12))
        self.preview = ctk.CTkLabel(self.link_card, text="")
        self.results_frame = self._panel(self.link_card)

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

        # Vídeos da playlist, abaixo dos outros cartões
        self.playlist_view = PlaylistView(
            self.body,
            {"card": CARD, "item": SECONDARY, "muted": MUTED, "bar": BLUE},
            self.placeholder,
            self._load_row_thumbnail,
        )

        # Rodapé fixo: progresso e ações sempre visíveis
        footer = ctk.CTkFrame(self, fg_color=CARD, corner_radius=14)
        footer.grid(row=2, column=0, sticky="ew", padx=20, pady=(8, 16))
        footer.columnconfigure(0, weight=1)
        self.progress = ctk.CTkProgressBar(footer, height=8, progress_color=BLUE)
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
        self.width = width
        self.playlist_view.resize(width)
        for button, result in self.results:
            button.configure(text=self._result_text(result))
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
            self.actions.grid(row=1, column=0, sticky="ew", pady=(8, 0))
            self.analyze_button.grid(row=2, column=0, sticky="ew", padx=16, pady=(8, 0))
            self.buttons.grid(
                row=2, column=0, columnspan=2, sticky="ew", padx=16, pady=(0, 16)
            )
        else:
            self.actions.grid(row=0, column=1, sticky="e", pady=0)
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

    # ---------- pesquisa ----------
    def _on_text(self) -> None:
        # Outro link: qualidades, miniatura e progresso anteriores não valem mais.
        self._reset_qualities()
        self.preview.grid_remove()
        if not self.listing:
            self._show_playlist([])
        self.analyzing = None
        if not self.busy:
            self.progress.set(0)
            self.status.set("Pronto.")
        self._refresh_download_button()
        if self.search_timer:
            self.after_cancel(self.search_timer)
            self.search_timer = None
        text = self.url.get().strip()
        is_link = downloader.as_url(text) is not None
        self.analyze_button.configure(text="Analisar" if is_link else "Pesquisar")
        if not is_link and len(text) >= MIN_SEARCH:
            self.search_timer = self.after(SEARCH_DELAY, self._search)
            return
        self.searched = ""
        self._show_results([])
        self.info.set("Cole um link ou digite o nome do vídeo.")
        if is_link:  # link colado: mostra o vídeo sem precisar clicar
            self.search_timer = self.after(SEARCH_DELAY, self.analyze)

    def _submit(self) -> None:
        if downloader.as_url(self.url.get()):
            self._allow_again()
            self.analyze()
        else:
            self.searched = ""  # Enter ou botão repetem a pesquisa
            self._search()

    def _search(self) -> None:
        if self.search_timer:
            self.after_cancel(self.search_timer)
            self.search_timer = None
        query = self.url.get().strip()
        if not query or query == self.searched or downloader.as_url(query):
            return
        self.searched = query
        self.info.set("Pesquisando…")

        def work() -> None:
            try:
                results = downloader.search(query)
            except Exception as error:
                self.events.put(("search_error", query, str(error)))
                return
            self.events.put(("results", query, results))
            self._load_thumbnails(query, results)

        threading.Thread(target=work, daemon=True).start()

    def _load_thumbnails(self, query: str, results: list[downloader.SearchResult]) -> None:
        """Roda fora da interface; cada miniatura aparece assim que chega."""
        with ThreadPoolExecutor(max_workers=5) as pool:
            jobs = {pool.submit(downloader.fetch_thumbnail, r.thumbnail): r.url for r in results}
            for job in as_completed(jobs):
                if job.exception() is None:  # sem imagem, fica o cinza
                    self.events.put(("thumbnail", query, jobs[job], job.result()))

    def _set_thumbnail(self, url: str, image: Image.Image) -> None:
        for button, result in self.results:
            if result.url == url:
                button.configure(image=ctk.CTkImage(image, size=THUMBNAIL))

    def _result_text(self, result: downloader.SearchResult) -> str:
        limit = max(int(self.width - 110 - THUMBNAIL[0]) // 8, 20)  # o botão não quebra linha
        lines = (result.title, " · ".join(filter(None, (result.channel, result.duration))))
        return "\n".join(s if len(s) <= limit else f"{s[: limit - 1]}…" for s in lines)

    def _show_results(self, results: list[downloader.SearchResult]) -> None:
        for button, _ in self.results:
            button.destroy()
        self.results = []
        for row, result in enumerate(results):
            button = self._button(
                self.results_frame,
                self._result_text(result),
                lambda chosen=result: self._choose_result(chosen),
            )
            button.configure(anchor="w", height=75, image=self.placeholder, compound="left")
            button._text_label.configure(justify="left")  # o CTkButton não expõe isto
            button.grid(row=row, column=0, sticky="ew", pady=(0, 6))
            self.results.append((button, result))
        if results:
            self.results_frame.grid(row=5, column=0, columnspan=2, sticky="ew", padx=16, pady=(0, 6))
        else:
            self.results_frame.grid_remove()

    def _choose_result(self, result: downloader.SearchResult) -> None:
        self.url.set(result.url)  # também fecha a lista
        self._allow_again()
        self.analyze()

    def _show_preview(self, image: Image.Image) -> None:
        scale = min(PREVIEW[0] / image.width, PREVIEW[1] / image.height)
        size = (round(image.width * scale), round(image.height * scale))
        self.preview.configure(image=ctk.CTkImage(image, size=size))
        self.preview.grid(row=3, column=0, columnspan=2, sticky="w", padx=16, pady=(10, 0))

    # ---------- playlist ----------
    def _show_playlist(self, entries: list[downloader.SearchResult]) -> None:
        if not entries:
            self.playlist_view.clear()
            self.playlist_view.grid_remove()
            return
        self.playlist_view.load(entries)
        self.playlist_view.grid(row=3, column=0, columnspan=2, sticky="ew", padx=12, pady=6)

    def _load_row_thumbnail(self, row, url: str) -> None:
        if not url:
            return

        def done(job) -> None:
            if not job.cancelled() and job.exception() is None:
                self.events.put(("row_thumbnail", row, job.result()))

        self.pool.submit(downloader.fetch_thumbnail, url).add_done_callback(done)

    def _scroll_to_playlist(self) -> None:
        self.update_idletasks()
        height = self.playlist_view.master.winfo_height()
        if height:
            self.body._parent_canvas.yview_moveto(self.playlist_view.winfo_y() / height)

    # ---------- sobre ----------
    def _show_about(self) -> None:
        if self.about and self.about.winfo_exists():
            self.about.focus()
            return
        self.about = window = ctk.CTkToplevel(self, fg_color=CARD)
        window.title("Sobre o baixatube")
        window.resizable(False, False)
        window.transient(self.root)
        window.bind("<Escape>", lambda _e: window.destroy())
        # O CustomTkinter troca o ícone da janela logo depois de criá-la.
        window.after(250, lambda: window.iconbitmap(str(ASSETS / "icon.ico")))

        logo = ctk.CTkImage(Image.open(ASSETS / "icon.ico"), size=(72, 72))
        ctk.CTkLabel(window, text="", image=logo).pack(padx=48, pady=(24, 8))
        for text, font, color in (
            ("baixatube", self._font(22, "bold"), TEXT),
            (f"Versão {__version__}", self._font(12), MUTED),
            (f"Desenvolvido por {__author__}", self._font(15, "bold"), TEXT),
            (f"© 2026 {__author__}", self._font(12), MUTED),
        ):
            ctk.CTkLabel(window, text=text, font=font, text_color=color, height=24).pack(padx=24)
        github = self._button(window, "Ver no GitHub", lambda: webbrowser.open(REPOSITORY))
        github.pack(pady=(12, 24))

    # ---------- arquivo repetido ----------
    def _ask_duplicate(self, request: downloader.DownloadRequest, files: list[Path]) -> None:
        self.dialog = window = ctk.CTkToplevel(self, fg_color=CARD)
        window.title("Arquivo já baixado")
        window.resizable(False, False)
        window.transient(self.root)
        window.bind("<Escape>", lambda _e: window.destroy())
        window.after(250, lambda: window.iconbitmap(str(ASSETS / "icon.ico")))

        def text(value: str, **options) -> None:
            options = {"wraplength": 400, "justify": "left", "anchor": "w"} | options
            ctk.CTkLabel(window, text=value, **options).pack(fill="x", padx=20, pady=(0, 8))

        many = len(files) > 1
        ctk.CTkFrame(window, height=12, width=440, fg_color="transparent").pack()
        text(
            f"Já existem {len(files)} arquivos baixados nesta pasta:"
            if many
            else "Você já baixou este arquivo nesta pasta:",
            font=self._font(15, "bold"),
        )
        names = [path.name for path in files[:3]]
        if len(files) > 3:
            names.append(f"… e mais {len(files) - 3}")
        text("\n".join(names), text_color=MUTED)

        entry = None
        if request.playlist:
            suffix = downloader.free_suffix(request.folder)
            text(f"Para manter os dois, os novos arquivos terminam com “{suffix.strip()}”.")
        else:
            text("Nome do novo arquivo (sem a extensão):")
            entry = ctk.CTkEntry(window, height=36, corner_radius=10)
            entry.insert(0, files[0].stem + downloader.free_suffix(request.folder))
            entry.pack(fill="x", padx=20)
        warning = ctk.CTkLabel(window, text="", text_color=ACCENT, height=20)
        warning.pack()

        def rename() -> None:
            if entry is None:
                changed = replace(request, suffix=suffix)
            else:
                name = downloader.clean_name(entry.get())
                if not name or downloader.name_taken(request.folder, name):
                    warning.configure(text="Escolha um nome que ainda não exista na pasta.")
                    return
                changed = replace(request, name=name)
            window.destroy()
            self._launch(changed, check=False)

        def other_folder() -> None:
            folder = filedialog.askdirectory(initialdir=str(request.folder), parent=window)
            if folder:
                window.destroy()
                self.folder.set(folder)
                self.start_download()  # confere a pasta nova também

        for label, command in (
            ("Salvar com outro nome", rename),
            ("Salvar em outra pasta…", other_folder),
            ("Cancelar", window.destroy),
        ):
            button = self._button(window, label, command)
            button.pack(fill="x", padx=20, pady=(0, 8))
        ctk.CTkFrame(window, height=8, fg_color="transparent").pack()
        window.after(100, window.grab_set)  # só depois de a janela aparecer

    # ---------- ações ----------
    def _get_url(self) -> str | None:
        url = downloader.as_url(self.url.get())
        if not url:
            messagebox.showwarning("Link", "Cole um link ou escolha um vídeo na pesquisa.")
        return url

    def _choices(self) -> tuple[tk.Variable, ...]:
        """Tudo o que muda o arquivo baixado, além do link."""
        return (
            self.mode,
            self.video_format,
            self.quality,
            self.audio_format,
            self.bitrate,
            self.playlist,
            self.folder,
        )

    def _selection(self) -> tuple:
        return (downloader.as_url(self.url.get()), *(v.get() for v in self._choices()))

    def _refresh_download_button(self) -> None:
        # Depois de baixar, só volta a liberar se o link ou alguma opção mudar.
        if self.busy:
            text, color, text_color = "⬇  Baixando…", BLUE, "#ffffff"
        elif self._selection() == self.downloaded:
            text, color, text_color = "✔  Baixado", SECONDARY, MUTED
        else:
            text, color, text_color = "⬇  Baixar", ACCENT, "#ffffff"
        self.download_button.configure(
            state="normal" if color == ACCENT else "disabled",
            text=text,
            fg_color=color,
            text_color_disabled=text_color,
        )

    def _allow_again(self) -> None:
        """Pedir a análise de novo libera o botão para repetir o download."""
        if not self.busy:
            self.downloaded = None
            self.progress.set(0)
            self.status.set("Pronto.")
            self._refresh_download_button()

    def _set_busy(self, busy: bool) -> None:
        self.busy = busy
        self.cancel_button.configure(state="normal" if busy else "disabled")
        self._refresh_download_button()

    def analyze(self) -> None:
        """Mostra título, miniatura e qualidades do link; não bloqueia o download."""
        url = downloader.as_url(self.url.get())
        playlist = self.playlist.get()
        if not url or self.analyzing == (url, playlist):
            return
        if self.search_timer:
            self.after_cancel(self.search_timer)
            self.search_timer = None
        self.analyzing = (url, playlist)
        self.info.set("Analisando o link…")

        def work() -> None:
            try:
                info = downloader.fetch_info(url, playlist)
            except Exception as error:
                self.events.put(("info_error", url, str(error)))
                return
            self.events.put(("info", url, info))
            if info.thumbnail:
                try:
                    image = downloader.fetch_thumbnail(info.thumbnail)
                except Exception:
                    return  # sem miniatura, o resto continua valendo
                self.events.put(("preview", url, image))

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
        self._launch(request, check=True)

    def _launch(self, request: downloader.DownloadRequest, check: bool) -> None:
        self.cancel.clear()
        self.progress.set(0)
        self.requested = self._selection()
        self._set_busy(True)
        self.status.set("Iniciando…")
        worker = threading.Thread(
            target=self._download_worker, args=(request, check), daemon=True
        )
        worker.start()

    def _download_worker(self, request: downloader.DownloadRequest, check: bool) -> None:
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

        def on_start(video_id: str) -> None:
            check_cancel()
            self.events.put(("video_start", video_id))

        def on_finish(video_id: str) -> None:
            self.events.put(("video_done", video_id))

        try:
            if request.playlist:
                if check:  # quem vem do aviso de repetido já está na subpasta
                    request, info = downloader.into_playlist_folder(request)
                else:
                    info = downloader.fetch_info(request.url, playlist=True)
                if info and info.entries:
                    self.events.put(("listing", info.entries))
            if check and (files := downloader.find_existing(request)):
                check_cancel()
                self.events.put(("duplicate", request, files))
                return
            check_cancel()
            code = downloader.download(request, on_progress, on_postprocess, on_start, on_finish)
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
        self.after(100, self._poll)  # agendado antes: um erro abaixo não trava a tela
        while not self.events.empty():
            kind, *data = self.events.get()
            if kind == "progress":
                self._show_progress(data[0])
            elif kind == "listing":
                self.listing = True
                self.active_video = ""
                self._show_playlist(data[0])
                self.after(200, self._scroll_to_playlist)
            elif kind == "video_start":
                # O anterior começou e não terminou: deu erro.
                self.playlist_view.mark_unfinished("Falhou", only_started=True)
                self.active_video = data[0]
                self.playlist_view.update_video(data[0], 0.0, "Iniciando…")
            elif kind == "video_done":
                self.playlist_view.finish(data[0])
            elif kind == "row_thumbnail":
                row, image = data
                if row.frame and row.frame.winfo_exists():
                    row.image.configure(image=ctk.CTkImage(image, size=THUMBNAIL))
            elif kind == "results":
                query, results = data
                if query == self.url.get().strip():  # ignora pesquisas antigas
                    self.info.set(
                        "Escolha um vídeo:" if results else "Nenhum vídeo encontrado."
                    )
                    self._show_results(results)
            elif kind == "thumbnail":
                query, url, image = data
                if query == self.url.get().strip():
                    self._set_thumbnail(url, image)
            elif kind == "search_error":
                query, message = data
                if query == self.url.get().strip():
                    self.searched = ""
                    self.info.set(f"Não foi possível pesquisar. {message}")
            elif kind == "status":
                self.status.set(data[0])
                self.playlist_view.update_video(self.active_video, 0.99, "Processando…")
            elif kind == "info":
                url, info = data
                self.analyzing = None
                if url != downloader.as_url(self.url.get()):
                    continue  # o link mudou durante a análise
                details = " · ".join(filter(None, (info.uploader, info.duration)))
                self.info.set(f"{info.title}\n{details}".strip())
                if info.is_playlist:
                    self._reset_qualities()
                else:
                    self._set_qualities(info.qualities)
                if not self.listing:
                    self._show_playlist(info.entries)  # vazia: esconde a lista anterior
                    if info.entries:
                        self.preview.grid_remove()  # a lista já tem as miniaturas
                if self.busy:
                    continue  # o rodapé mostra o download em andamento
                if info.is_playlist and not self.playlist.get():
                    self.status.set("Para baixar, marque “Baixar playlist inteira”.")
                elif self._selection() != self.downloaded:
                    self.status.set("Pronto para baixar.")
            elif kind == "info_error":
                url, message = data
                if url == downloader.as_url(self.url.get()):
                    self.analyzing = None
                    self.info.set(f"Não foi possível analisar. {message}")
            elif kind == "preview":
                url, image = data
                if url == downloader.as_url(self.url.get()) and not self.playlist_view.rows:
                    self._show_preview(image)
            elif kind == "done":
                code, folder = data
                if code == 0:
                    self.downloaded = self.requested
                self._set_busy(False)
                if self.listing:
                    self.playlist_view.mark_unfinished("Falhou")
                    self.listing = False
                if code == 0:
                    self.progress.set(1)
                    self.status.set(f"Concluído! Salvo em {folder}")
                else:
                    self.status.set("Terminou com erros: alguns itens não foram baixados.")
            elif kind == "duplicate":
                request, files = data
                self._set_busy(False)
                self.listing = False
                self.status.set("Este arquivo já foi baixado.")
                self._ask_duplicate(request, files)
            elif kind == "cancelled":
                self._set_busy(False)
                if self.listing:
                    self.playlist_view.mark_unfinished("Cancelado")
                    self.listing = False
                self.progress.set(0)
                self.status.set("Download cancelado.")
            elif kind == "error":
                self._set_busy(False)
                self.listing = False
                self.status.set("Falhou.")
                messagebox.showerror("Erro", data[0])

    def _show_progress(self, data: dict) -> None:
        if self.cancel.is_set() or data["status"] != "downloading":
            return
        item = data["item"]
        self.playlist_view.update_video(data["video_id"], min(item, 0.99), f"{min(item, 0.99):.0%}")
        done, size = data["done"], data["size"]
        self.progress.set(min(data["overall"], 0.99))  # 100% só com o arquivo pronto
        parts = [f"Baixando… {data['overall']:.0%}"]
        if size:
            parts.append(f"{done / 1e6:.1f} de {size / 1e6:.1f} MB")
        if speed := data.get("speed"):
            parts.append(f"{speed / 1e6:.1f} MB/s")
            if size:
                parts.append(f"restam {int((size - done) / speed)}s")
        item = data.get("info_dict", {})
        if item.get("playlist_index"):
            parts.insert(0, f"Item {item['playlist_index']}/{item.get('n_entries', '?')}")
        self.status.set(" · ".join(parts))


def main(splash: Splash | None = None) -> None:
    if splash:
        splash.close()  # fecha antes de criar a janela principal
    if sys.platform == "win32":
        # Faz a barra de tarefas usar o nosso ícone, e não o do Python.
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("baixatube")
    ctk.set_appearance_mode("system")
    root = ctk.CTk(fg_color=BACKGROUND)
    root.title("baixatube")
    icon = str(ASSETS / "icon.ico")
    root.iconbitmap(icon)  # também impede o CustomTkinter de pôr o ícone dele
    root.iconbitmap(default=icon)  # caixas de diálogo
    root.geometry("860x640")
    root.minsize(380, 480)
    app = App(root)
    root.mainloop()
    app.pool.shutdown(wait=False, cancel_futures=True)  # não espera miniaturas
