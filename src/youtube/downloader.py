"""Lógica de download (yt-dlp), sem nada de interface gráfica."""

from __future__ import annotations

import io
import re
import shutil
import sys
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path

import imageio_ffmpeg
import yt_dlp
from PIL import Image

VIDEO_FORMATS = ("mp4", "mkv", "webm")
AUDIO_FORMATS = ("mp3", "m4a", "opus", "flac", "wav", "original")
AUDIO_BITRATES = ("320", "256", "192", "128")
# Formatos em que a taxa de bits escolhida tem efeito.
LOSSY_FORMATS = ("mp3", "m4a", "opus")


@dataclass
class VideoInfo:
    title: str
    uploader: str
    duration: str
    qualities: list[int]  # resoluções disponíveis, da maior para a menor
    is_playlist: bool
    thumbnail: str = ""
    playlist_name: str = ""
    entries: list[SearchResult] = field(default_factory=list)  # vídeos da playlist


@dataclass
class SearchResult:
    url: str
    title: str
    channel: str
    duration: str
    thumbnail: str
    id: str = ""


@dataclass
class DownloadRequest:
    url: str
    folder: Path
    audio_only: bool = False
    video_format: str = "mp4"
    quality: int | None = None  # None = melhor disponível
    audio_format: str = "mp3"
    bitrate: str = "192"
    playlist: bool = False
    name: str | None = None  # nome escolhido pela pessoa (um vídeo só)
    suffix: str = ""  # ex.: " (2)", para não repetir os nomes de uma playlist


def _base_options() -> dict:
    options = {
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "color": "never",
        # O YouTube exige um runtime JavaScript; o yt-dlp só ativa o Deno por padrão.
        "js_runtimes": {"deno": {}, "node": {}},
    }
    # Versão instalada: usa sempre o Deno e o FFmpeg que vêm junto com o programa.
    frozen = getattr(sys, "frozen", False)
    if frozen:
        deno = Path(sys.executable).with_name("deno.exe")
        options["js_runtimes"] = {"deno": {"path": str(deno)}}
    # Fora dela, usa o FFmpeg do sistema se houver; senão, o do imageio-ffmpeg.
    if frozen or not shutil.which("ffmpeg"):
        options["ffmpeg_location"] = imageio_ffmpeg.get_ffmpeg_exe()
    return options


def as_url(text: str) -> str | None:
    """Devolve o link contido no texto, ou None se for um termo de pesquisa."""
    text = text.strip()
    if text.startswith(("http://", "https://")):
        return text
    if text.startswith(("www.", "youtube.com/", "m.youtube.com/", "youtu.be/")):
        return f"https://{text}"
    return None


def _clock(seconds: float | None) -> str:
    if not seconds:
        return ""
    minutes, seconds = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02}:{seconds:02}" if hours else f"{minutes}:{seconds:02}"


def _result(entry: dict) -> SearchResult:
    """Converte um item de pesquisa ou de playlist."""
    youtube = entry.get("ie_key") == "Youtube"
    return SearchResult(
        url=entry.get("url") or "",
        title=entry.get("title") or "(sem título)",
        channel=entry.get("channel") or entry.get("uploader") or "",
        duration=_clock(entry.get("duration")),
        thumbnail=_youtube_thumbnail(entry["id"]) if youtube else _thumbnail_of(entry),
        id=entry.get("id") or "",
    )


def search(query: str, limit: int = 10) -> list[SearchResult]:
    """Pesquisa vídeos no YouTube pelo nome."""
    options = _base_options() | {"extract_flat": True}
    with yt_dlp.YoutubeDL(options) as ydl:
        info = ydl.extract_info(f"ytsearch{limit}:{query}", download=False)
    return [
        _result(entry)
        for entry in info.get("entries") or []
        if entry.get("ie_key") == "Youtube"  # só vídeos, sem canais e playlists
    ]


def _youtube_thumbnail(video_id: str) -> str:
    return f"https://i.ytimg.com/vi/{video_id}/mqdefault.jpg"  # 320x180


def _thumbnail_of(info: dict) -> str:
    if info.get("_type") == "playlist":
        first = next(iter(info.get("entries") or []), None)
        if first and first.get("ie_key") == "Youtube":
            return _youtube_thumbnail(first["id"])
    elif info.get("extractor_key") == "Youtube":
        return _youtube_thumbnail(info["id"])
    images = info.get("thumbnails") or []
    return info.get("thumbnail") or (images[-1].get("url", "") if images else "")


def fetch_thumbnail(url: str) -> Image.Image:
    if not url.startswith(("http://", "https://")):
        raise ValueError("endereço de miniatura inválido")
    with urllib.request.urlopen(url, timeout=10) as response:  # noqa: S310
        return Image.open(io.BytesIO(response.read())).convert("RGB")


def fetch_info(url: str, playlist: bool = False) -> VideoInfo:
    options = _base_options() | {
        "noplaylist": not playlist,
        "extract_flat": "in_playlist",
    }
    with yt_dlp.YoutubeDL(options) as ydl:
        info = ydl.extract_info(url, download=False)

    is_playlist = info.get("_type") == "playlist"
    # "Resolução" é o menor lado, para que vídeos verticais (Shorts) fiquem certos.
    qualities = {
        min(f["width"], f["height"])
        for f in info.get("formats") or []
        if f.get("vcodec") != "none"
        and f.get("width")
        and f.get("height")
        and f.get("ext") != "mhtml"  # miniaturas
    }
    title = info.get("title") or "(sem título)"
    entries, name = [], ""
    if is_playlist:
        items = [e for e in info.get("entries") or [] if e]
        info["entries"] = items  # pode ser um gerador: guarda para a miniatura
        entries = [_result(e) for e in items]
        name = info.get("title") or "Playlist"
        title += f" — playlist com {len(entries)} vídeos"
    return VideoInfo(
        title=title,
        uploader=info.get("uploader") or info.get("channel") or "",
        duration=info.get("duration_string") or "",
        qualities=sorted(qualities, reverse=True),
        is_playlist=is_playlist,
        thumbnail=_thumbnail_of(info),
        playlist_name=name,
        entries=entries,
    )


def _refuse_playlist(info: dict, *, incomplete: bool = False) -> None:
    """Filtro do yt-dlp usado quando a playlist inteira não foi pedida.

    O "noplaylist" só vale para links de vídeo que também citam uma playlist;
    links de playlist ou canal baixariam tudo.
    """
    if info.get("playlist_index"):
        raise ValueError(
            "Este link é de uma playlist ou canal. Para baixar tudo, "
            "marque “Baixar playlist inteira”."
        )


class _BeforeDownload(yt_dlp.postprocessor.PostProcessor):
    """Roda em cada vídeo, já com o formato escolhido e antes de o nome ser montado.

    Põe no nome a mesma resolução do menu (o menor lado) e prevê o progresso.
    """

    def __init__(self, progress: _Progress, on_start: Callable[[str], None] | None) -> None:
        super().__init__()
        self.progress = progress
        self.on_start = on_start

    def run(self, info: dict) -> tuple[list, dict]:
        sides = [s for s in (info.get("width"), info.get("height")) if s]
        if sides:
            info["short_side"] = min(sides)
        self.progress.plan(info)
        if self.on_start:
            self.on_start(info.get("id"))
        return [], info


class _AfterDownload(yt_dlp.postprocessor.PostProcessor):
    """Avisa quando o arquivo de um vídeo fica pronto, já no lugar final."""

    def __init__(self, on_finish: Callable[[str], None]) -> None:
        super().__init__()
        self.on_finish = on_finish

    def run(self, info: dict) -> tuple[list, dict]:
        self.on_finish(info.get("id"))
        return [], info


class _Progress:
    """Junta o progresso de todos os arquivos num valor só, que nunca volta atrás.

    Vídeo e áudio costumam vir separados, e cada um conta de 0 a 100%.
    """

    def __init__(self) -> None:
        self.sizes: dict[str, float] = {}  # tamanho previsto de cada parte
        self.fractions: dict[str, float] = {}
        self.overall = 0.0

    def plan(self, info: dict) -> None:
        """Chamado no início de cada vídeo, já com os formatos escolhidos."""
        duration = info.get("duration") or 0
        self.sizes = {
            f["format_id"]: f.get("filesize")
            or f.get("filesize_approx")
            or (f.get("tbr") or 0) * 125 * duration  # kbit/s -> bytes
            for f in info.get("requested_formats") or [info]
        }
        self.fractions = {}

    def update(self, data: dict) -> dict:
        """Devolve os dados do yt-dlp com "overall" (0 a 1), "done" e "size" (bytes)."""
        info = data.get("info_dict") or {}
        part = info.get("format_id")
        if part not in self.sizes:  # partes baixadas juntas, ou sem previsão
            self.sizes, self.fractions = {part: 0}, {}
        total = data.get("total_bytes")
        if data["status"] == "finished":
            fraction = 1.0
            self.sizes[part] = total or self.sizes[part]
        elif total:
            fraction = data.get("downloaded_bytes", 0) / total
            self.sizes[part] = total
        elif data.get("fragment_count"):
            fraction = data.get("fragment_index", 0) / data["fragment_count"]
        else:
            estimate = data.get("total_bytes_estimate") or self.sizes[part]
            fraction = data.get("downloaded_bytes", 0) / estimate if estimate else 0.0
        self.fractions[part] = max(self.fractions.get(part, 0.0), min(fraction, 1.0))

        known = all(self.sizes.values())
        weights = self.sizes if known else dict.fromkeys(self.sizes, 1)
        done = sum(w * self.fractions.get(p, 0.0) for p, w in weights.items())
        video = done / sum(weights.values())
        item = video
        if count := info.get("n_entries"):  # playlist: cada vídeo é uma fatia
            item = ((info.get("playlist_autonumber") or 1) - 1 + item) / count
        self.overall = max(self.overall, min(item, 1.0))
        return data | {
            "item": video,  # só do vídeo atual
            "video_id": info.get("id"),
            "overall": self.overall,
            "done": done if known else None,
            "size": sum(weights.values()) if known else None,
        }


def build_options(request: DownloadRequest) -> dict:
    options = _base_options() | {
        "noplaylist": not request.playlist,
        "windowsfilenames": True,
        "paths": {"home": str(request.folder)},
        # Em playlists, um vídeo indisponível não interrompe os demais.
        "ignoreerrors": "only_download" if request.playlist else False,
    }
    if not request.playlist:
        options["match_filter"] = _refuse_playlist

    if request.audio_only:
        codec = request.audio_format
        extract = {
            "key": "FFmpegExtractAudio",
            "preferredcodec": "best" if codec == "original" else codec,
        }
        suffix = ""
        if codec in LOSSY_FORMATS:
            extract["preferredquality"] = request.bitrate
            suffix = f" {request.bitrate}k"
        options["format"] = "bestaudio/best"
        if codec in ("m4a", "opus"):
            # Prefere a fonte no mesmo codec, evitando reconversão.
            source = "m4a" if codec == "m4a" else "webm"
            options["format"] = f"bestaudio[ext={source}]/bestaudio/best"
        options["postprocessors"] = [extract]
        options["outtmpl"] = f"%(title).150B [%(id)s]{suffix}.%(ext)s"
        return options

    container = request.video_format
    resolution = f"res:{request.quality}" if request.quality else "res"
    if container == "webm":
        # WebM só aceita VP8/VP9/AV1 com Opus/Vorbis.
        options["format"] = "bv*[ext=webm]+ba[ext=webm]/b[ext=webm]"
        options["format_sort"] = [resolution]
    else:
        options["format"] = "bv*+ba/b"
        preference = ["vcodec:h264", "ext:mp4:m4a"] if container == "mp4" else []
        options["format_sort"] = [resolution, "fps", *preference]
        options["postprocessors"] = [
            {"key": "FFmpegVideoRemuxer", "preferedformat": container}  # grafia do yt-dlp
        ]
    options["merge_output_format"] = container
    options["outtmpl"] = "%(title).150B [%(id)s] %(short_side)sp.%(ext)s"
    return options


def into_playlist_folder(request: DownloadRequest) -> tuple[DownloadRequest, VideoInfo | None]:
    """Numa playlist, o destino passa a ser uma subpasta com o nome dela."""
    info = fetch_info(request.url, playlist=True)
    if not info.entries:  # "playlist inteira" marcado num vídeo avulso
        return request, None
    folder = request.folder / (clean_name(info.playlist_name) or "Playlist")
    return replace(request, folder=folder), info


def find_existing(request: DownloadRequest) -> list[Path]:
    """Arquivos da pasta que já são o que se quer baixar (mesmo vídeo e tipo).

    Reconhece pelo código do vídeo entre colchetes, que faz parte do nome.
    """
    if not request.folder.is_dir():
        return []
    if not request.audio_only:
        quality, extensions = r" (?:\d+|NA)p", (request.video_format,)
    else:
        quality = r"(?: \d+k)?"
        codec = request.audio_format
        extensions = ("opus", "m4a", "ogg", "mp3") if codec == "original" else (codec,)
    pattern = re.compile(
        rf"\[([^\[\]]+)\]{quality}(?: \(\d+\))?\.(?:{'|'.join(extensions)})$", re.IGNORECASE
    )
    files: dict[str, list[Path]] = {}
    for path in request.folder.iterdir():
        if match := pattern.search(path.name):
            files.setdefault(match[1], []).append(path)
    if not files:  # pasta sem nada parecido: nem precisa consultar o site
        return []

    options = _base_options() | {
        "noplaylist": not request.playlist,
        "extract_flat": "in_playlist",
    }
    with yt_dlp.YoutubeDL(options) as ydl:
        info = ydl.extract_info(request.url, download=False)
    if info.get("_type") != "playlist":
        videos = [info]
    elif request.playlist:
        videos = list(info.get("entries") or [])
    else:
        videos = []  # o download vai recusar a playlist
    return [path for video in videos if video for path in files.get(video.get("id"), [])]


def clean_name(name: str) -> str:
    """Troca o que o Windows não aceita em nome de arquivo."""
    name = yt_dlp.utils.sanitize_filename(name.strip())[:150].strip(" .")
    if re.fullmatch(r"(?i)(con|prn|aux|nul|com\d|lpt\d)(\..*)?", name):
        name = f"_{name}"  # nomes reservados pelo Windows
    return name


def name_taken(folder: Path, name: str) -> bool:
    return any(path.stem.casefold() == name.casefold() for path in folder.iterdir())


def free_suffix(folder: Path) -> str:
    """Primeiro " (n)" que nenhum arquivo da pasta usa."""
    stems = [path.stem for path in folder.iterdir()]
    number = 2
    while any(stem.endswith(f" ({number})") for stem in stems):
        number += 1
    return f" ({number})"


def _apply_name(options: dict, request: DownloadRequest) -> dict:
    if request.name:
        options["outtmpl"] = request.name.replace("%", "%%") + ".%(ext)s"
    elif request.suffix:
        options["outtmpl"] = options["outtmpl"].replace(".%(ext)s", f"{request.suffix}.%(ext)s")
    return options


def download(
    request: DownloadRequest,
    on_progress: Callable[[dict], None] | None = None,
    on_postprocess: Callable[[dict], None] | None = None,
    on_start: Callable[[str], None] | None = None,
    on_finish: Callable[[str], None] | None = None,
) -> int:
    """Baixa o conteúdo e retorna o código do yt-dlp (0 = sem erros)."""
    request.folder.mkdir(parents=True, exist_ok=True)
    options = _apply_name(build_options(request), request)
    progress = _Progress()
    if on_progress:
        options["progress_hooks"] = [lambda data: on_progress(progress.update(data))]
    if on_postprocess:
        options["postprocessor_hooks"] = [on_postprocess]
    with yt_dlp.YoutubeDL(options) as ydl:
        ydl.add_post_processor(_BeforeDownload(progress, on_start), when="video")
        if on_finish:
            ydl.add_post_processor(_AfterDownload(on_finish), when="after_move")
        return ydl.download([request.url])
