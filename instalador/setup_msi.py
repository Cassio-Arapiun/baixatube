"""Gera o instalador MSI. Rode pela raiz do projeto:

.venv\\Scripts\\python instalador\\setup_msi.py bdist_msi
"""

import os
import sys
from pathlib import Path

import deno
from cx_Freeze import Executable, setup

ROOT = Path(__file__).resolve().parent.parent
ICON = str(ROOT / "src" / "youtube" / "assets" / "icon.ico")
NAME = "baixatube"
EXE = "baixatube.exe"
UPGRADE_CODE = "{6F1B7C2E-9A43-4D8B-B5E1-3C7A2F9D4E10}"  # nunca mude

# Atalhos no menu Iniciar e na área de trabalho.
shortcuts = [
    (key, folder, NAME, "TARGETDIR", f"[TARGETDIR]{EXE}",
     None, None, None, None, None, None, "TARGETDIR")
    for key, folder in (("StartShortcut", "ProgramMenuFolder"), ("DeskShortcut", "DesktopFolder"))
]

sys.path.insert(0, str(ROOT / "src"))
# Fora da raiz, o pyproject.toml não se sobrepõe ao nome e à versão definidos aqui.
os.chdir(ROOT / "instalador")

# A versão fica em src/youtube/__init__.py; aumente-a para o MSI atualizar a anterior.
from youtube import __version__ as VERSION  # noqa: E402

setup(
    name=NAME,
    version=VERSION,
    description="Downloader de vídeos e áudio do YouTube",
    author="Cassio Arapiun",
    options={
        "build_exe": {
            "build_exe": str(ROOT / "build" / "app"),
            "packages": [
                "youtube", "yt_dlp", "yt_dlp_ejs", "customtkinter", "darkdetect",
                "imageio_ffmpeg", "certifi", "websockets", "mutagen", "Cryptodome",
                "brotli", "requests", "urllib3", "PIL",
            ],
            # Pacotes como arquivos soltos: as imagens, o FFmpeg e os scripts precisam disso.
            "zip_include_packages": [],
            "zip_exclude_packages": ["*"],
            "include_files": [(deno.find_deno_bin(), "deno.exe")],
            "excludes": ["pip", "setuptools", "cx_Freeze", "deno", "unittest"],
            "include_msvcr": True,  # leva as DLLs do Visual C++ junto
        },
        "bdist_msi": {
            "dist_dir": str(ROOT / "dist"),
            "upgrade_code": UPGRADE_CODE,
            # Instala só para o usuário atual: não pede senha de administrador.
            "all_users": False,
            "initial_target_dir": rf"[LocalAppDataFolder]Programs\{NAME}",
            "install_icon": ICON,
            "data": {"Shortcut": shortcuts},
        },
    },
    executables=[
        Executable(
            str(ROOT / "instalador" / "iniciar_app.py"),
            base="gui",  # sem janela de console
            target_name=EXE,
            icon=ICON,
        )
    ],
)
