"""Componentes instalados e atualizações.

O Directeur não se atualiza sozinho: ele e seus componentes (FFmpeg, Qt, plugins livres,
ferramentas de assistente) são pacotes do sistema. A janela "Componentes e atualizações"
mostra o que está instalado, oferece instalar o que falta e abre a central de atualizações
do sistema (Boutique no pouOS; Discover/GNOME Software no Debian e Ubuntu), que atualiza
o app junto com o resto do sistema."""
import os
import platform
import re
import shutil
import subprocess
import sys

from . import __version__
from .qt import QT_VERSION, PYQT_VERSION, API

# pacote por sistema: (rótulo, {sistema: [pacotes]}, verificação)
COMPONENTS = [
    ("FFmpeg (motor de vídeo)", {"freebsd": ["ffmpeg"], "debian": ["ffmpeg"]}, "ffmpeg"),
    (f"Qt e PyQt", {"freebsd": ["py311-qt6-pyqt", "qt6-multimedia"],
                    "debian": ["python3-pyqt6", "python3-pyqt6.qtmultimedia", "libqt6multimedia6"]}, "qt"),
    ("Plugins de vídeo frei0r", {"freebsd": ["frei0r"], "debian": ["frei0r-plugins"]}, "frei0r"),
    ("Plugins de áudio LADSPA", {"freebsd": ["swhplugins", "ladspa"],
                                 "debian": ["swh-plugins", "tap-plugins", "ladspa-sdk"]}, "ladspa"),
    ("Plugins de áudio LV2", {"freebsd": ["lilv", "swh-lv2", "x42-plugins-lv2"],
                              "debian": ["lilv-utils", "lsp-plugins-lv2", "x42-plugins", "calf-plugins"]}, "lv2"),
    ("Fonte Inter (interface)", {"freebsd": ["inter"], "debian": ["fonts-inter"]}, "font"),
    ("Legendas automáticas (whisper.cpp)", {"freebsd": ["whisper.cpp"], "debian": []}, "whisper"),
]

STORE_COMMANDS = [
    ["pou-boutique", "--mises-a-jour"],        # pouOS (Boutique)
    ["boutique", "--mises-a-jour"],
    ["plasma-discover", "--mode", "update"],    # KDE Plasma
    ["gnome-software", "--mode=updates"],       # GNOME
    ["update-manager"],                         # Ubuntu clássico
]


def system():
    """'pouos' | 'freebsd' | 'debian' | 'other'."""
    if sys.platform.startswith("freebsd"):
        try:
            with open("/etc/os-release") as f:
                if "pou" in f.read().lower():
                    return "pouos"
        except OSError:
            pass
        return "freebsd"
    if os.path.exists("/etc/debian_version"):
        return "debian"
    return "other"


def family():
    s = system()
    return "freebsd" if s in ("pouos", "freebsd") else s


def system_name():
    s = system()
    if s in ("pouos", "debian"):
        try:
            with open("/etc/os-release") as f:
                m = re.search(r'^PRETTY_NAME="?([^"\n]+)', f.read(), re.M)
                if m:
                    return m.group(1)
        except OSError:
            pass
    return {"freebsd": f"FreeBSD {platform.release()}", "other": platform.platform()}.get(s, s)


def _ffmpeg_version():
    from .media import ffmpeg_bin
    try:
        out = subprocess.run([ffmpeg_bin(), "-version"], capture_output=True, text=True, timeout=15).stdout
        return out.splitlines()[0].split(" Copyright")[0].replace("ffmpeg version ", "")
    except Exception:
        return None


def status():
    """[(rótulo, instalado: bool, detalhe, pacotes do sistema)]."""
    from . import plugins
    from .media import ffmpeg_has_filter
    fam = family()
    out = []
    st = plugins.STATUS
    for label, pk, check in COMPONENTS:
        pkgs = pk.get(fam, [])
        if check == "ffmpeg":
            v = _ffmpeg_version()
            out.append((label, bool(v), v or "não encontrado", pkgs))
        elif check == "qt":
            out.append((label, True, f"Qt {QT_VERSION} · {API} {PYQT_VERSION}", pkgs))
        elif check == "frei0r":
            n = st.get("frei0r", 0)
            ok = ffmpeg_has_filter("frei0r")
            out.append((label, n > 0, f"{n} plugins" + ("" if ok else " (FFmpeg sem suporte a frei0r)"), pkgs))
        elif check == "ladspa":
            n = st.get("ladspa", 0)
            out.append((label, n > 0, f"{n} plugins", pkgs))
        elif check == "lv2":
            n = st.get("lv2", 0)
            out.append((label, n > 0, f"{n} plugins" if shutil.which("lv2ls") else "lv2ls ausente", pkgs))
        elif check == "font":
            from .qt.QtGui import QFontDatabase
            from .qt import QT6
            fams = QFontDatabase.families() if QT6 else QFontDatabase().families()
            ok = any(f.startswith("Inter") for f in fams)
            out.append((label, ok, "instalada" if ok else "usando a fonte padrão", pkgs))
        elif check == "whisper":
            from .assistants import whisper_cmd
            w = whisper_cmd()
            out.append((label, bool(w), w or "não instalado (opcional)", pkgs))
    return out


def missing_packages():
    return [p for label, ok, det, pkgs in status() if not ok for p in pkgs]


def install_command(pkgs):
    """Comando para instalar/atualizar pacotes com senha em diálogo gráfico."""
    fam = family()
    if not pkgs:
        return None
    if fam == "freebsd":
        base = ["pkg", "install", "-y"] + pkgs
    elif fam == "debian":
        base = ["apt-get", "install", "-y"] + pkgs
    else:
        return None
    if shutil.which("pkexec"):
        return ["pkexec"] + base
    if shutil.which("sudo") and os.environ.get("SUDO_ASKPASS"):
        return ["sudo", "-A"] + base
    return base   # sem diálogo gráfico disponível: o usuário roda no terminal


def store_command():
    """Primeira central de atualizações disponível neste sistema."""
    from .qt.QtCore import QSettings
    custom = QSettings("Pou", "Directeur").value("store_command", "")
    if custom:
        return custom.split()
    for cmd in STORE_COMMANDS:
        if shutil.which(cmd[0]):
            return cmd
    return None


def check_updates():
    """Lista (pacote, versão instalada, nova versão) dos componentes com atualização.
    Usa o catálogo já baixado pelo sistema (não pede senha)."""
    fam = family()
    ours = {p for label, pk, c in COMPONENTS for p in pk.get(fam, [])} | {"directeur"}
    found = []
    try:
        if fam == "debian":
            out = subprocess.run(["apt", "list", "--upgradable"], capture_output=True, text=True, timeout=60).stdout
            for line in out.splitlines():
                m = re.match(r"([^/\s]+)/\S+\s+(\S+)\s+\S+\s+\[upgradable from: ([^\]]+)\]", line)
                if m and m.group(1) in ours:
                    found.append((m.group(1), m.group(3), m.group(2)))
        elif fam == "freebsd":
            out = subprocess.run(["pkg", "version", "-vRL="], capture_output=True, text=True, timeout=60).stdout
            for line in out.splitlines():
                m = re.match(r"(\S+)-([^-\s]+)\s+<\s+needs updating \(remote has ([^)]+)\)", line)
                if m and m.group(1) in ours:
                    found.append((m.group(1), m.group(2), m.group(3)))
    except Exception:
        return None
    return found


def about_text():
    return (f"Directeur {__version__}\n{system_name()} · {platform.machine()}\n"
            f"Python {platform.python_version()} · Qt {QT_VERSION} ({API} {PYQT_VERSION})")
