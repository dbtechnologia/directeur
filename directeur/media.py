"""Análise de arquivos (ffprobe) e geração de miniaturas (ffmpeg)."""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import threading

from .model import MediaItem

VIDEO_EXT = {".mp4", ".m4v", ".mov", ".qt", ".mkv", ".webm", ".avi", ".wmv", ".asf", ".flv", ".f4v", ".mpg",
             ".mpeg", ".mpe", ".m2v", ".vob", ".ts", ".m2ts", ".mts", ".mxf", ".dv", ".3gp", ".3g2", ".ogv",
             ".rm", ".rmvb", ".y4m", ".divx", ".hevc", ".h264", ".264", ".265", ".ivf", ".nut"}
AUDIO_EXT = {".mp3", ".wav", ".wave", ".flac", ".ogg", ".oga", ".opus", ".m4a", ".m4b", ".aac", ".aif",
             ".aiff", ".aifc", ".wma", ".ac3", ".eac3", ".dts", ".mka", ".caf", ".amr", ".ape", ".wv",
             ".mp2", ".mpa", ".au", ".snd", ".tta", ".spx", ".w64", ".rf64"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".jpe", ".jfif", ".bmp", ".webp", ".tif", ".tiff", ".tga", ".gif",
             ".avif", ".heic", ".heif", ".jxl", ".exr", ".dpx", ".psd", ".qoi", ".ppm", ".pgm", ".pbm",
             ".pnm", ".pcx", ".sgi", ".rgb", ".ico", ".j2k", ".jp2", ".svg", ".svgz"}
# imagens que podem ser animadas (viram clipe de vídeo se tiverem vários quadros)
ANIMATED_EXT = {".gif", ".webp", ".apng", ".avif"}


def _pat(exts):
    return " ".join("*" + e for e in sorted(exts))


MEDIA_FILTER = (f"Toda mídia ({_pat(VIDEO_EXT | AUDIO_EXT | IMAGE_EXT)});;"
                f"Vídeo ({_pat(VIDEO_EXT)});;Áudio ({_pat(AUDIO_EXT)});;Imagem ({_pat(IMAGE_EXT)});;"
                "Todos os arquivos (*)")


SEQUENCE_FILTER = f"Quadros de sequência ({_pat(IMAGE_EXT - {'.svg', '.svgz', '.gif', '.ico'})});;Todos os arquivos (*)"
ALL_EXT = VIDEO_EXT | AUDIO_EXT | IMAGE_EXT


def expand_paths(paths, min_seq=8):
    """Arquivos e pastas soltos → (arquivos, primeiros quadros de sequências).

    Dentro de pastas, imagens numeradas em série (≥ min_seq quadros com o mesmo prefixo)
    viram uma sequência; o resto é importado arquivo a arquivo."""
    import re
    files, seqs = [], []
    rx = re.compile(r"^(.*?)(\d+)(\.[^.]+)$")
    for p in paths:
        if not os.path.isdir(p):
            if os.path.isfile(p):
                files.append(p)
            continue
        for root, dirs, names in os.walk(p):
            dirs[:] = sorted(d for d in dirs if not d.startswith("."))
            groups, rest = {}, []
            for n in sorted(names):
                if n.startswith("."):
                    continue
                ext = os.path.splitext(n)[1].lower()
                if ext not in ALL_EXT:
                    continue
                m = rx.match(n)
                if m and ext in IMAGE_EXT:
                    groups.setdefault((m.group(1), len(m.group(2)), m.group(3)), []).append(n)
                else:
                    rest.append(n)
            for key, ns in groups.items():
                if len(ns) >= min_seq:
                    seqs.append(os.path.join(root, ns[0]))
                else:
                    rest.extend(ns)
            files.extend(os.path.join(root, n) for n in sorted(rest))
    return files, seqs


def media_exists(m):
    if getattr(m, "seq_pattern", ""):
        return os.path.isdir(os.path.dirname(m.path))
    return os.path.exists(m.path) and (not m.source or os.path.exists(m.source) or os.path.exists(m.path))


def relink(missing, folder):
    """Procura cada mídia ausente pelo nome do arquivo dentro de folder (recursivo)."""
    want = {}
    for m in missing:
        key = os.path.basename(m.source or m.path)
        if m.seq_pattern:
            key = os.path.basename(m.path) % m.seq_start
        want.setdefault(key, []).append(m)
    found = []
    for root, dirs, names in os.walk(folder):
        for n in names:
            if n in want:
                for m in want.pop(n):
                    found.append((m, os.path.join(root, n)))
        if not want:
            break
    return found


def relink_apply(m, path):
    """Aponta a mídia para o novo local (mantendo o padrão de sequência, se houver)."""
    if m.seq_pattern:
        m.path = os.path.join(os.path.dirname(path), os.path.basename(m.path))
        m.seq_pattern = m.path
        return
    if m.source:
        try:
            nm = probe(path)
            m.path, m.source = nm.path, nm.source
            return
        except ValueError:
            pass
    m.path = os.path.abspath(path)


def describe(m, dur=""):
    """Resumo técnico da mídia (dica da biblioteca e do inspetor)."""
    parts = [m.kind]
    if dur:
        parts.append(dur)
    if m.width:
        parts.append(f"{m.width}×{m.height}")
    if m.kind == "video" and m.fps:
        parts.append(f"{m.fps:g} q/s")
    if m.codec:
        parts.append(m.codec)
    extra = []
    if m.seq_pattern:
        extra.append(f"sequência de {m.seq_count} quadros")
    if m.rotation:
        extra.append(f"girado {m.rotation}°")
    if m.hdr:
        extra.append("HDR " + m.hdr.upper() + " → SDR")
    if m.interlaced:
        extra.append("entrelaçado → progressivo")
    if abs((m.sar or 1) - 1) > 1e-3:
        extra.append(f"pixel {m.sar:.3f}:1 (anamórfico)")
    if m.has_audio:
        a = f"{m.channels or 2} canais"
        if m.sample_rate:
            a += f" · {m.sample_rate / 1000:g} kHz"
        if m.audio_streams > 1:
            a += f" · {m.audio_streams} faixas de áudio"
        extra.append(a)
    src = m.source or m.path
    return f"{src}\n" + " · ".join(parts) + ("\n" + " · ".join(extra) if extra else "")


def measure_loudness(m, start=0.0, dur=None, stream=0):
    """Loudness integrada (LUFS) e pico (dBFS) de um trecho, pelo filtro ebur128.
    Retorna (lufs, pico) ou None."""
    import re
    if not m.has_audio:
        return None
    cmd = [ffmpeg_bin(), "-hide_banner", "-nostats"] + input_args(m, start or None, dur) + \
          ["-map", f"0:a:{stream}", "-af", "ebur128=peak=true", "-f", "null", "-"]
    try:
        err = subprocess.run(cmd, capture_output=True, text=True, timeout=1800).stderr
    except Exception:
        return None
    return parse_ebur128(err)


def parse_ebur128(err):
    """(LUFS integrado, pico dBFS) do resumo do filtro ebur128, ou None."""
    import re
    tail = err[err.rfind("Summary:"):] if "Summary:" in err else err
    mi = re.search(r"I:\s+(-?[\d.]+|-inf)\s+LUFS", tail)
    mp = re.search(r"Peak:\s+(-?[\d.]+|-inf)\s+dBFS", tail)
    if not mi or mi.group(1) == "-inf":
        return None
    return float(mi.group(1)), (float(mp.group(1)) if mp and mp.group(1) != "-inf" else -99.0)


def ffmpeg_bin():
    return os.environ.get("DIRECTEUR_FFMPEG") or os.environ.get("TESOURA_FFMPEG") or shutil.which("ffmpeg") or "ffmpeg"


def ffprobe_bin():
    return os.environ.get("DIRECTEUR_FFPROBE") or os.environ.get("TESOURA_FFPROBE") or shutil.which("ffprobe") or "ffprobe"


def tools_available():
    return bool(shutil.which(ffmpeg_bin()) and shutil.which(ffprobe_bin()))


def cache_dir():
    base = os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache")
    d = os.path.join(base, "directeur")
    os.makedirs(d, exist_ok=True)
    return d


def _rate(s):
    try:
        n, d = s.split("/")
        return float(n) / float(d) if float(d) else 0.0
    except Exception:
        return 0.0


def _convert_image(path):
    """SVG (pelo Qt) e HEIC/HEIF sem suporte no FFmpeg (pelo heif-convert) viram PNG em cache."""
    ext = os.path.splitext(path)[1].lower()
    key = hashlib.sha1(f"{path}|{os.path.getmtime(path)}".encode()).hexdigest()[:16]
    out = os.path.join(cache_dir(), "converted", key + ".png")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    if os.path.exists(out):
        return out
    if ext in (".svg", ".svgz"):
        from .qt import QT6  # noqa: F401
        from .qt.QtGui import QImage, QPainter, QGuiApplication
        from .qt.QtCore import Qt
        import importlib
        from . import qt as _q
        svg = importlib.import_module(f"{_q.API}.QtSvg")
        if QGuiApplication.instance() is None:
            from .titles import _ensure_app
            _ensure_app()
        r = svg.QSvgRenderer(path)
        if not r.isValid():
            return None
        sz = r.defaultSize()
        w, h = max(1, sz.width()), max(1, sz.height())
        k = max(1.0, 1920.0 / max(w, h))          # rasteriza grande para ficar nítido
        img = QImage(int(w * k), int(h * k), QImage.Format_ARGB32_Premultiplied)
        img.fill(Qt.transparent)
        p = QPainter(img)
        r.render(p)
        p.end()
        return out if img.save(out, "PNG") else None
    if ext in (".heic", ".heif") and shutil.which("heif-convert"):
        subprocess.run(["heif-convert", path, out], capture_output=True, timeout=120)
        return out if os.path.exists(out) else None
    return None


def _ffprobe(path, extra=()):
    cmd = [ffprobe_bin(), "-v", "error", "-print_format", "json", "-show_format", "-show_streams",
           *extra, path]
    out = subprocess.run(cmd, capture_output=True, timeout=60, check=True).stdout
    return json.loads(out.decode("utf-8", "replace"))


def probe(path, _orig=None):
    """Retorna um MediaItem ou levanta ValueError."""
    if not os.path.isfile(path) and "%" not in os.path.basename(path):
        raise ValueError(f"Arquivo não encontrado: {path}")
    ext = os.path.splitext(path)[1].lower()
    try:
        info = _ffprobe(path)
    except FileNotFoundError:
        raise ValueError("ffprobe não encontrado. Instale o FFmpeg.")
    except Exception:
        conv = _convert_image(path) if _orig is None else None
        if conv:
            m = probe(conv, _orig=path)
            return m
        raise ValueError(f"Formato não reconhecido: {os.path.basename(path)}")

    streams = info.get("streams", [])
    v = next((s for s in streams if s.get("codec_type") == "video"
              and not s.get("disposition", {}).get("attached_pic")), None)
    auds = [s for s in streams if s.get("codec_type") == "audio"]
    a = auds[0] if auds else None
    try:
        dur = float(info.get("format", {}).get("duration") or 0)
    except ValueError:
        dur = 0.0
    if not dur and v:
        try:
            dur = float(v.get("duration") or 0)
        except ValueError:
            dur = 0.0
    nframes = 0
    if v:
        try:
            nframes = int(v.get("nb_frames") or 0)
        except ValueError:
            nframes = 0
    animated = ext in ANIMATED_EXT and (nframes > 1 or dur > 0.15)
    if v and not animated and (ext in IMAGE_EXT or (dur <= 0.05 and not a) or
                               v.get("codec_name") in ("png", "mjpeg") and nframes <= 1 and not a):
        kind, dur = "image", 0.0
    elif v:
        kind = "video"
    elif a:
        kind = "audio"
    else:
        raise ValueError(f"Sem vídeo nem áudio: {os.path.basename(path)}")
    if kind != "image" and dur <= 0:
        raise ValueError(f"Duração desconhecida: {os.path.basename(path)}")

    w = int(v.get("width", 0)) if v else 0
    h = int(v.get("height", 0)) if v else 0
    rot = 0
    if v:
        for sd in v.get("side_data_list", []) or []:
            if "rotation" in sd:
                try:
                    rot = int(round(float(sd["rotation"])))
                except (TypeError, ValueError):
                    pass
        try:
            rot = rot or int((v.get("tags") or {}).get("rotate", 0))
        except ValueError:
            pass
        if abs(rot) % 180 == 90:           # o FFmpeg gira ao decodificar: guarda já em pé
            w, h = h, w
    sar = 1.0
    if v and v.get("sample_aspect_ratio") not in (None, "0:1", "1:1", "N/A"):
        try:
            n, d_ = v["sample_aspect_ratio"].split(":")
            sar = float(n) / float(d_) if float(d_) else 1.0
        except ValueError:
            sar = 1.0
    hdr = ""
    if v:
        tr = v.get("color_transfer", "")
        hdr = "pq" if tr == "smpte2084" else ("hlg" if tr == "arib-std-b67" else "")
    inter = bool(v) and v.get("field_order") in ("tt", "bb", "tb", "bt")
    fps = (_rate(v.get("avg_frame_rate", "0/0")) or _rate(v.get("r_frame_rate", "0/0"))) if v else 0.0
    m = MediaItem(os.path.abspath(path), kind, dur, w, h, round(fps, 3),
                  has_audio=a is not None, has_video=v is not None, rotation=rot, sar=round(sar, 5),
                  hdr=hdr, interlaced=inter, audio_streams=len(auds),
                  codec=(v or a or {}).get("codec_name", ""),
                  channels=int(a.get("channels", 0)) if a else 0,
                  sample_rate=int(a.get("sample_rate", 0) or 0) if a else 0)
    if _orig:
        m.source = os.path.abspath(_orig)
    return m


def probe_sequence(first_file, fps=25.0):
    """Sequência de imagens numeradas (quadro_0001.png…) vira um clipe de vídeo."""
    import re
    d, name = os.path.split(os.path.abspath(first_file))
    m = re.match(r"^(.*?)(\d+)(\.[^.]+)$", name)
    if not m:
        raise ValueError("O nome do arquivo não termina em número (ex.: quadro_0001.png).")
    pre, num, ext = m.groups()
    width = len(num)
    rx = re.compile("^" + re.escape(pre) + r"(\d{%d})" % width + re.escape(ext) + "$")
    nums = sorted(int(rx.match(f).group(1)) for f in os.listdir(d) if rx.match(f))
    if len(nums) < 2:
        raise ValueError("Só uma imagem com esse padrão de nome.")
    start = nums[0]
    count = 0
    for k in nums:                      # conta só a parte contínua a partir do início
        if k != start + count:
            break
        count += 1
    pattern = os.path.join(d, f"{pre}%0{width}d{ext}")
    info = _ffprobe(pattern, ("-f", "image2", "-start_number", str(start), "-framerate", str(fps)))
    v = next((s for s in info.get("streams", []) if s.get("codec_type") == "video"), None)
    if v is None:
        raise ValueError("Não foi possível ler as imagens da sequência.")
    item = MediaItem(pattern, "video", count / float(fps), int(v.get("width", 0)), int(v.get("height", 0)),
                     float(fps), has_audio=False, has_video=True, seq_pattern=pattern, seq_start=start,
                     seq_count=count, codec=v.get("codec_name", ""))
    return item


def input_args(media, seek=None, dur=None):
    """Argumentos de entrada do FFmpeg para uma mídia (trata sequências e busca)."""
    args = []
    if seek is not None:
        args += ["-ss", f"{max(0.0, seek):.4f}"]
    if dur is not None:
        args += ["-t", f"{dur:.4f}"]
    if media.seq_pattern:
        args += ["-f", "image2", "-start_number", str(media.seq_start), "-framerate", f"{media.fps:g}"]
    args += ["-i", media.path]
    return args


def ffmpeg_list(kind):
    """Nomes de codificadores ('encoders') ou decodificadores ('decoders') do FFmpeg."""
    key = "_" + kind
    cached = globals().get(key)
    if cached is not None:
        return cached
    names = set()
    try:
        out = subprocess.run([ffmpeg_bin(), "-hide_banner", "-" + kind], capture_output=True, text=True,
                             timeout=30).stdout
        started = False
        for line in out.splitlines():
            if line.strip().startswith("------"):
                started = True
                continue
            if started and len(line.split()) >= 2:
                names.add(line.split()[1])
    except Exception:
        pass
    globals()[key] = names
    return names


def has_encoder(name):
    enc = ffmpeg_list("encoders")
    return (name in enc) if enc else name in ("libx264", "aac")


def compat_filters(m):
    """Filtros que normalizam a fonte: entrelaçado → progressivo, HDR → SDR, pixel → quadrado."""
    f = []
    if getattr(m, "interlaced", False):
        f.append("bwdif=mode=send_frame:deint=interlaced")
    if getattr(m, "hdr", "") and ffmpeg_has_filter("zscale") and ffmpeg_has_filter("tonemap"):
        f.append("zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=tonemap=hable:desat=0,"
                 "zscale=t=bt709:m=bt709:r=tv,format=yuv420p")
    sar = getattr(m, "sar", 1.0) or 1.0
    if abs(sar - 1.0) > 1e-3:
        f.append("scale=trunc(iw*sar/2)*2:ih,setsar=1")
    return f


def needs_compat(m):
    """True se a pré-visualização precisa de uma cópia normalizada (o player do sistema
    não toca sequências de imagens nem converte HDR/entrelaçado/anamórfico)."""
    return m.kind == "video" and bool(getattr(m, "seq_pattern", "") or getattr(m, "hdr", "")
                                      or getattr(m, "interlaced", False)
                                      or abs((getattr(m, "sar", 1.0) or 1.0) - 1.0) > 1e-3)


def thumb_path(media):
    key = f"{media.path}|{os.path.getmtime(media.path) if os.path.exists(media.path) else 0}"
    if getattr(media, "seq_pattern", ""):
        d = os.path.dirname(media.path)
        key += f"|seq:{media.seq_start}:{media.seq_count}:{media.fps:g}:" \
               f"{os.path.getmtime(d) if os.path.isdir(d) else 0}"
    return os.path.join(cache_dir(), hashlib.sha1(key.encode()).hexdigest() + ".jpg")


def make_thumbnail(media, width=192):
    """Gera (ou reaproveita) a miniatura. Retorna o caminho ou None."""
    if not media.has_video:
        return None
    out = thumb_path(media)
    if os.path.exists(out):
        return out
    t = 0.0 if media.kind == "image" else min(media.duration * 0.25, 5.0)
    vf = ",".join(compat_filters(media) + [f"scale={width}:-2"])
    cmd = [ffmpeg_bin(), "-v", "error", "-y"] + input_args(media, t if t > 0 else None) + \
          ["-frames:v", "1", "-vf", vf, out]
    try:
        subprocess.run(cmd, capture_output=True, timeout=60)
    except Exception:
        return None
    return out if os.path.exists(out) else None


def grab_frame(path, t, width=640):
    """Extrai um quadro como bytes JPEG (pré-visualização sem QtMultimedia)."""
    cmd = [ffmpeg_bin(), "-v", "error", "-ss", f"{max(t, 0):.3f}", "-i", path,
           "-frames:v", "1", "-vf", f"scale={width}:-2", "-f", "image2pipe",
           "-vcodec", "mjpeg", "-"]
    try:
        return subprocess.run(cmd, capture_output=True, timeout=30).stdout or None
    except Exception:
        return None


def thumbnails_async(items, callback):
    """Gera miniaturas numa thread; callback(media_id, caminho) por item."""
    def run():
        for m in items:
            p = make_thumbnail(m)
            if p:
                callback(m.id, p)
    threading.Thread(target=run, daemon=True).start()


WAVE_RATE = 100  # picos por segundo


def make_waveform(media):
    """Picos de áudio (0..255, WAVE_RATE por segundo) em cache. Retorna bytes ou None."""
    if not media.has_audio:
        return None
    out = thumb_path(media)[:-4] + ".wave"
    if os.path.exists(out):
        with open(out, "rb") as f:
            return f.read()
    sr = 8000
    cmd = [ffmpeg_bin(), "-v", "error", "-i", media.path, "-vn", "-ac", "1", "-ar", str(sr),
           "-f", "s16le", "-"]
    try:
        raw = subprocess.run(cmd, capture_output=True, timeout=600).stdout
    except Exception:
        return None
    import array
    a = array.array("h")
    a.frombytes(raw[: len(raw) // 2 * 2])
    if sys.byteorder == "big":
        a.byteswap()
    step = sr // WAVE_RATE
    peaks = bytearray()
    top = 1
    vals = []
    for i in range(0, len(a), step):
        chunk = a[i:i + step]
        v = max(max(chunk), -min(chunk)) if chunk else 0
        vals.append(v)
        top = max(top, v)
    for v in vals:
        peaks.append(min(255, int(255 * v / top)))
    data = bytes(peaks)
    try:
        with open(out, "wb") as f:
            f.write(data)
    except OSError:
        pass
    return data


def waveforms_async(items, callback):
    def run():
        for m in items:
            w = make_waveform(m)
            if w:
                callback(m.id, w)
    threading.Thread(target=run, daemon=True).start()


def proxy_path(media):
    return thumb_path(media)[:-4] + "-proxy.mp4"


def make_proxy(media, height=540):
    """Cópia leve (540p, GOP curto) para a pré-visualização fluir. Retorna caminho ou None."""
    if media.kind != "video":
        return None
    out = proxy_path(media)
    if os.path.exists(out):
        return out
    tmp = out + ".part.mp4"
    vf = ",".join(compat_filters(media) + [f"scale=-2:'min({height},ih)'", "format=yuv420p"])
    cmd = [ffmpeg_bin(), "-v", "error", "-y"] + input_args(media) + ["-map", "0:v:0", "-map", "0:a:0?",
           "-vf", vf, "-c:v", "libx264", "-preset", "veryfast",
           "-crf", "26", "-g", "12", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k", tmp]
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=7200)
    except Exception:
        return None
    if r.returncode == 0 and os.path.exists(tmp):
        os.replace(tmp, out)
        return out
    try:
        os.remove(tmp)
    except OSError:
        pass
    return None


def extract_still(path, t, out):
    """Salva o quadro da fonte no tempo t como PNG em resolução original."""
    cmd = [ffmpeg_bin(), "-v", "error", "-y", "-ss", f"{max(0.0, t):.3f}", "-i", path,
           "-frames:v", "1", out]
    r = subprocess.run(cmd, capture_output=True, timeout=120)
    return r.returncode == 0 and os.path.exists(out)


_FFV = None
_SYS = None


def system_cache(name):
    """pouOS: caches pré-calculados que acompanham o sistema (pasta cache-sistema ao lado do programa).
    Evitam, na primeira execução de cada sessão Live, abrir o FFmpeg centenas de vezes."""
    return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "cache-sistema", name)


def _ffmpeg_sys_info():
    """Versão e filtros do FFmpeg gravados com o sistema — só valem para o mesmo executável (tamanho e data)."""
    global _SYS
    if _SYS is None:
        _SYS = {}
        try:
            exe = shutil.which(ffmpeg_bin())
            st = os.stat(exe)
            with open(system_cache("ffmpeg.json")) as f:
                d = json.load(f)
            if d.get("chave") == "%d:%d" % (st.st_size, int(st.st_mtime)):
                _SYS = d
        except Exception:
            pass
    return _SYS


def ffmpeg_major():
    """Versão principal do FFmpeg instalado (0 se desconhecida)."""
    global _FFV
    if _FFV is None and _ffmpeg_sys_info().get("major"):
        _FFV = int(_SYS["major"])
    if _FFV is None:
        _FFV = 0
        try:
            out = subprocess.run([ffmpeg_bin(), "-version"], capture_output=True, text=True,
                                 timeout=20).stdout
            import re
            m = re.search(r"version\s+n?(\d+)\.", out)
            if m:
                _FFV = int(m.group(1))
            elif "version N-" in out or "version git" in out:
                _FFV = 99
        except Exception:
            pass
    return _FFV


_FILTERS = None


def ffmpeg_filters():
    """Conjunto de nomes de filtros do FFmpeg instalado."""
    global _FILTERS
    if _FILTERS is None and _ffmpeg_sys_info().get("filtros"):
        _FILTERS = set(_SYS["filtros"])
    if _FILTERS is None:
        _FILTERS = set()
        try:
            out = subprocess.run([ffmpeg_bin(), "-hide_banner", "-filters"], capture_output=True,
                                 text=True, timeout=30).stdout
            for line in out.splitlines():
                parts = line.split()
                if len(parts) >= 3 and "->" in parts[-1] or (len(parts) >= 3 and "->" in line):
                    _FILTERS.add(parts[1])
        except Exception:
            pass
    return _FILTERS


def ffmpeg_has_filter(name):
    f = ffmpeg_filters()
    return (name in f) if f else True
