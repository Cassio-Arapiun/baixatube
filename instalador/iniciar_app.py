"""Ponto de entrada do executável instalado."""

import sys


def self_test(folder: str) -> None:
    """Diagnóstico: baixatube.exe --autoteste PASTA baixa um vídeo curto."""
    from pathlib import Path

    from youtube import downloader

    out = Path(folder)
    url = "https://www.youtube.com/watch?v=jNQXAC9IVRw"
    lines = []
    try:
        lines.append(f"analise: {downloader.fetch_info(url)}")
        found = downloader.search("me at the zoo", limit=3)
        image = downloader.fetch_thumbnail(found[0].thumbnail)
        lines.append(f"pesquisa: {len(found)} resultados, miniatura {image.size}")
        for audio in (False, True):
            request = downloader.DownloadRequest(url, out, audio_only=audio)
            lines.append(f"codigo: {downloader.download(request)}")
    except Exception as error:
        lines.append(f"erro: {type(error).__name__}: {error}")
    out.mkdir(parents=True, exist_ok=True)
    (out / "autoteste.txt").write_text("\n".join(lines), encoding="utf-8")


if len(sys.argv) == 3 and sys.argv[1] == "--autoteste":
    self_test(sys.argv[2])
else:
    from youtube import main

    main()
