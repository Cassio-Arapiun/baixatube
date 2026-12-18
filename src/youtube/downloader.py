"""Lógica de download (yt-dlp), sem nada de interface gráfica."""

from __future__ import annotations

import shutil
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import imageio_ffmpeg
import yt_dlp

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
    if is_playlist:
        title += f" — playlist com {len(list(info.get('entries') or []))} vídeos"
    return VideoInfo(
        title=title,
        uploader=info.get("uploader") or info.get("channel") or "",
        duration=info.get("duration_string") or "",
        qualities=sorted(qualities, reverse=True),
        is_playlist=is_playlist,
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


class _ResolutionName(yt_dlp.postprocessor.PostProcessor):
    """Põe no nome do arquivo a mesma resolução do menu (o menor lado)."""

    def run(self, info: dict) -> tuple[list, dict]:
        sides = [s for s in (info.get("width"), info.get("height")) if s]
        if sides:
            info["short_side"] = min(sides)
        return [], info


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


def download(
    request: DownloadRequest,
    on_progress: Callable[[dict], None] | None = None,
    on_postprocess: Callable[[dict], None] | None = None,
) -> int:
    """Baixa o conteúdo e retorna o código do yt-dlp (0 = sem erros)."""
    request.folder.mkdir(parents=True, exist_ok=True)
    options = build_options(request)
    if on_progress:
        options["progress_hooks"] = [on_progress]
    if on_postprocess:
        options["postprocessor_hooks"] = [on_postprocess]
    with yt_dlp.YoutubeDL(options) as ydl:
        # "video": já com o formato escolhido e antes de o nome ser montado.
        ydl.add_post_processor(_ResolutionName(), when="video")
        return ydl.download([request.url])
