"""Lista dos vídeos de uma playlist, com miniatura e progresso de cada um."""

from __future__ import annotations

from collections.abc import Callable

import customtkinter as ctk

from youtube.downloader import SearchResult

# O Tk não desenha áreas com mais de 32767 pixels; os demais entram conforme a lista anda.
MAX_ROWS = 100
BATCH = 8  # linhas criadas por vez, para a janela não travar


class _Row:
    def __init__(self, entry: SearchResult) -> None:
        self.entry = entry
        self.frame: ctk.CTkFrame | None = None  # None = ainda não apareceu na tela
        self.fraction = 0.0
        self.state = "Na fila"

    def show_state(self) -> None:
        if self.frame:
            self.bar.set(self.fraction)
            self.label.configure(text=self.state)


class PlaylistView(ctk.CTkFrame):
    """Cartão com os vídeos da playlist. Cada um sai da lista quando termina."""

    def __init__(
        self,
        parent,
        colors: dict,
        thumbnail: ctk.CTkImage,
        load_thumbnail: Callable[[_Row, str], None],
    ) -> None:
        super().__init__(parent, fg_color=colors["card"], corner_radius=14)
        self.colors = colors
        self.placeholder = thumbnail
        self.load_thumbnail = load_thumbnail
        self.rows: list[_Row] = []
        self.total = 0
        self.width = 860.0
        self.pending: str | None = None
        self.columnconfigure(0, weight=1)
        self.title = ctk.CTkLabel(self, text="", font=ctk.CTkFont(size=15, weight="bold"))
        self.title.grid(row=0, column=0, sticky="w", padx=16, pady=(12, 8))
        self.body = ctk.CTkFrame(self, fg_color="transparent", height=0)
        self.body.grid(row=1, column=0, sticky="ew", padx=16)
        self.body.columnconfigure(0, weight=1)
        self.footer = ctk.CTkLabel(self, text="", text_color=colors["muted"])
        self.footer.grid(row=2, column=0, sticky="w", padx=16, pady=(0, 10))

    def load(self, entries: list[SearchResult]) -> None:
        self.clear()
        self.rows = [_Row(entry) for entry in entries]
        self.total = len(entries)
        self._fill()

    def clear(self) -> None:
        if self.pending:
            self.after_cancel(self.pending)
            self.pending = None
        for row in self.rows:
            if row.frame:
                row.frame.destroy()
        self.rows = []
        self.total = 0

    def resize(self, width: float) -> None:
        self.width = width
        for row in self.rows:
            if row.frame:
                row.name.configure(text=self._text(row.entry))

    # ---------- andamento ----------
    def update_video(self, video_id: str, fraction: float, state: str) -> None:
        if row := self._find(video_id):
            row.fraction, row.state = fraction, state
            row.show_state()

    def finish(self, video_id: str) -> None:
        """Tira da lista o vídeo que terminou."""
        if row := self._find(video_id):
            self.rows.remove(row)
            if row.frame:
                row.frame.destroy()
            self._fill()

    def mark_unfinished(self, state: str, only_started: bool = False) -> None:
        for row in self.rows:
            if not only_started or row.state not in ("Na fila", "Falhou"):
                row.fraction, row.state = 0.0, state
                row.show_state()

    # ---------- montagem ----------
    def _find(self, video_id: str) -> _Row | None:
        return next((row for row in self.rows if row.entry.id == video_id), None)

    def _text(self, entry: SearchResult) -> str:
        limit = max(int(self.width - 330) // 8, 14)  # o rótulo não corta sozinho
        title = entry.title
        return title if len(title) <= limit else f"{title[: limit - 1]}…"

    def _fill(self) -> None:
        if self.pending:
            self.after_cancel(self.pending)
            self.pending = None
        visible = self.rows[:MAX_ROWS]
        missing = [row for row in visible if not row.frame]
        for row in missing[:BATCH]:
            self._build(row)
        if len(missing) > BATCH:
            self.pending = self.after(30, self._fill)

        done = self.total - len(self.rows)
        self.title.configure(text=f"Playlist: {done} de {self.total} baixados")
        hidden = len(self.rows) - len(visible)
        if not self.rows:
            self.footer.configure(text="Todos os vídeos foram baixados.")
            self.body.configure(height=1)
        else:
            self.footer.configure(text=f"… e mais {hidden} na fila" if hidden else "")

    def _build(self, row: _Row) -> None:
        row.frame = frame = ctk.CTkFrame(self.body, fg_color=self.colors["item"], corner_radius=10)
        frame.pack(fill="x", pady=(0, 6))  # pack: a ordem da fila é a ordem de criação
        frame.columnconfigure(1, weight=1)
        row.image = ctk.CTkLabel(frame, text="", image=self.placeholder)
        row.image.grid(row=0, column=0, rowspan=2, padx=8, pady=6)
        row.name = ctk.CTkLabel(frame, text=self._text(row.entry), anchor="w")
        row.name.grid(row=0, column=1, columnspan=2, sticky="sw", padx=(0, 8))
        row.bar = ctk.CTkProgressBar(frame, height=6, progress_color=self.colors["bar"])
        row.bar.grid(row=1, column=1, sticky="ew", pady=(0, 12))
        row.label = ctk.CTkLabel(
            frame, text="", width=96, text_color=self.colors["muted"], anchor="e"
        )
        row.label.grid(row=1, column=2, padx=8, pady=(0, 12))
        row.show_state()
        self.load_thumbnail(row, row.entry.thumbnail)
