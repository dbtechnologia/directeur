"""Assistentes do Directeur.

1. Ferramentas automáticas que funcionam offline, sem nuvem:
   - detectar cenas (põe marcadores ou corta nos cortes de câmera);
   - remover silêncios de um clipe da V1;
   - legendas automáticas a partir da fala (com whisper.cpp instalado).
2. Pontos de integração para assistentes externos (por exemplo as IAs do pouOS):
   cada assistente é descrito por um manifesto JSON em
   ~/.local/share/directeur/assistants/ (ou /usr/local/share/directeur/assistants/), e o
   Directeur fala com ele por linha de comando, trocando JSON por stdin/stdout:

   {"name": "Nome", "command": ["programa", "--directeur"], "capabilities": ["chat", "edit"],
    "description": "o que faz", "online": false}

   Pedido enviado ao assistente (stdin):  {"version": 1, "action": "...", "project": {...},
                                          "selection": [...], "playhead": 12.3, "prompt": "..."}
   Resposta esperada (stdout):            {"message": "texto", "project": {...}?}
   Se a resposta trouxer "project", o Directeur aplica como uma edição desfazível."""
import glob
import json
import os
import re
import shutil
import subprocess

from .media import ffmpeg_bin, cache_dir

MANIFEST_DIRS = ["~/.local/share/directeur/assistants", "/usr/local/share/directeur/assistants",
                 "/usr/share/directeur/assistants"]


# ------------------------------------------------------------------ cenas e silêncio
def detect_scenes(path, start=0.0, duration=None, threshold=0.35):
    """Tempos (s, relativos a `start`) em que há troca de cena."""
    argv = [ffmpeg_bin(), "-hide_banner", "-nostdin", "-ss", f"{start:.3f}"]
    if duration:
        argv += ["-t", f"{duration:.3f}"]
    argv += ["-i", path, "-an", "-vf", f"select='gt(scene,{threshold:.3f})',showinfo", "-f", "null", "-"]
    try:
        err = subprocess.run(argv, capture_output=True, text=True, timeout=3600).stderr
    except Exception:
        return []
    return [float(m) for m in re.findall(r"pts_time:([0-9.]+)", err)]


def detect_silences(path, start=0.0, duration=None, noise_db=-35, min_len=0.6):
    """[(início, fim)] dos silêncios, relativos a `start`."""
    argv = [ffmpeg_bin(), "-hide_banner", "-nostdin", "-ss", f"{start:.3f}"]
    if duration:
        argv += ["-t", f"{duration:.3f}"]
    argv += ["-i", path, "-vn", "-af", f"silencedetect=noise={noise_db}dB:d={min_len}", "-f", "null", "-"]
    try:
        err = subprocess.run(argv, capture_output=True, text=True, timeout=3600).stderr
    except Exception:
        return []
    starts = [float(x) for x in re.findall(r"silence_start: (-?[0-9.]+)", err)]
    ends = [float(x) for x in re.findall(r"silence_end: ([0-9.]+)", err)]
    out = []
    for i, s in enumerate(starts):
        e = ends[i] if i < len(ends) else (duration or s)
        out.append((max(0.0, s), e))
    return out


# ------------------------------------------------------------------ legendas automáticas
def whisper_cmd():
    for c in ("whisper-cli", "whisper-cpp", "whisper.cpp", "main-whisper"):
        if shutil.which(c):
            return c
    return None


def whisper_models():
    dirs = [os.path.expanduser("~/.local/share/directeur/models"), "/usr/local/share/whisper.cpp/models",
            "/usr/share/whisper.cpp/models", "/usr/local/share/directeur/models"]
    return sorted({f for d in dirs for f in glob.glob(os.path.join(d, "ggml-*.bin"))})


def transcribe(path, start=0.0, duration=None, language="pt", model=None):
    """Transcreve o áudio com whisper.cpp e devolve [(início, fim, texto)] ou levanta RuntimeError."""
    cmd = whisper_cmd()
    if not cmd:
        raise RuntimeError("whisper.cpp não está instalado (veja Ajuda → Componentes e atualizações).")
    models = [model] if model else whisper_models()
    if not models:
        raise RuntimeError("Nenhum modelo do whisper.cpp encontrado em ~/.local/share/directeur/models.")
    wav = os.path.join(cache_dir(), "transcribe.wav")
    a = [ffmpeg_bin(), "-v", "error", "-y", "-ss", f"{start:.3f}"] + (["-t", f"{duration:.3f}"] if duration else []) + \
        ["-i", path, "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", wav]
    subprocess.run(a, capture_output=True, timeout=3600, check=True)
    base = os.path.join(cache_dir(), "transcribe")
    r = subprocess.run([cmd, "-m", models[0], "-l", language, "-f", wav, "-osrt", "-of", base],
                       capture_output=True, text=True, timeout=7200)
    if r.returncode != 0 or not os.path.exists(base + ".srt"):
        raise RuntimeError("A transcrição falhou:\n" + (r.stderr or "")[-600:])
    from .srt import read_file
    return read_file(base + ".srt")


# ------------------------------------------------------------------ assistentes externos
def manifests():
    out = []
    for d in MANIFEST_DIRS:
        for f in sorted(glob.glob(os.path.join(os.path.expanduser(d), "*.json"))):
            try:
                with open(f, encoding="utf-8") as fh:
                    m = json.load(fh)
                if m.get("name") and m.get("command"):
                    m["_file"] = f
                    out.append(m)
            except Exception:
                continue
    return out


def call_assistant(manifest, action, project_dict, selection, playhead, prompt="", timeout=600):
    req = {"version": 1, "action": action, "project": project_dict, "selection": selection,
           "playhead": playhead, "prompt": prompt}
    cmd = manifest["command"]
    if isinstance(cmd, str):
        cmd = cmd.split()
    r = subprocess.run(cmd, input=json.dumps(req, ensure_ascii=False), capture_output=True, text=True,
                       timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or "o assistente terminou com erro")[-800:])
    try:
        return json.loads(r.stdout or "{}")
    except ValueError:
        return {"message": r.stdout.strip()}
