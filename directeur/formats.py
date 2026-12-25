"""Formatos de exportação: vídeo, animação, áudio e imagem.

Cada formato só aparece se o FFmpeg instalado tiver o codificador. Codificadores de GPU
(NVENC, Quick Sync, VAAPI) só aparecem depois de um teste real de codificação, porque o
FFmpeg pode listá-los mesmo sem a placa ou o driver."""
import json
import os
import subprocess

from .media import ffmpeg_bin, has_encoder, cache_dir
from . import __version__

QUALITIES = [("max", "Máxima"), ("high", "Alta"), ("medium", "Média"), ("low", "Baixa (arquivo pequeno)"),
             ("bitrate", "Taxa fixa (Mb/s)")]
SPEEDS = [("fast", "Rápida"), ("medium", "Equilibrada"), ("slow", "Lenta (melhor compressão)")]
_QI = {"max": 0, "high": 1, "medium": 2, "low": 3}

# ---------------------------------------------------------------- áudio
# id: (rótulo, codificador, kbps padrão ou None se sem perdas, função de args)
AUDIO_CODECS = {
    "aac": ("AAC", "aac", 192, lambda br: ["-c:a", "aac", "-b:a", f"{br}k"]),
    "mp3": ("MP3", "libmp3lame", 192, lambda br: ["-c:a", "libmp3lame", "-b:a", f"{br}k"]),
    "opus": ("Opus", "libopus", 160, lambda br: ["-c:a", "libopus", "-b:a", f"{br}k"]),
    "vorbis": ("Vorbis", "libvorbis", 192, lambda br: ["-c:a", "libvorbis", "-b:a", f"{br}k"]),
    "ac3": ("Dolby Digital AC-3", "ac3", 384, lambda br: ["-c:a", "ac3", "-b:a", f"{br}k"]),
    "mp2": ("MPEG-1 Layer II", "mp2", 224, lambda br: ["-c:a", "mp2", "-b:a", f"{br}k"]),
    "wma": ("WMA 2", "wmav2", 192, lambda br: ["-c:a", "wmav2", "-b:a", f"{br}k"]),
    "flac": ("FLAC (sem perdas)", "flac", None, lambda br: ["-c:a", "flac", "-compression_level", "8"]),
    "alac": ("Apple Lossless", "alac", None, lambda br: ["-c:a", "alac"]),
    "pcm16": ("PCM 16 bits", "pcm_s16le", None, lambda br: ["-c:a", "pcm_s16le"]),
    "pcm24": ("PCM 24 bits", "pcm_s24le", None, lambda br: ["-c:a", "pcm_s24le"]),
    "pcm32f": ("PCM 32 bits flutuante", "pcm_f32le", None, lambda br: ["-c:a", "pcm_f32le"]),
    "pcm16be": ("PCM 16 bits (big-endian)", "pcm_s16be", None, lambda br: ["-c:a", "pcm_s16be"]),
    "pcm24be": ("PCM 24 bits (big-endian)", "pcm_s24be", None, lambda br: ["-c:a", "pcm_s24be"]),
}

CONTAINERS = {
    # ext: (rótulo, áudios aceitos, extras de saída)
    "mp4": ("MP4", ["aac", "mp3", "ac3", "opus", "alac"], ["-movflags", "+faststart"]),
    "mov": ("QuickTime MOV", ["aac", "pcm16", "pcm24", "alac", "mp3"], ["-movflags", "+faststart"]),
    "mkv": ("Matroska MKV", ["aac", "opus", "vorbis", "flac", "pcm16", "pcm24", "ac3", "mp3", "alac"], []),
    "webm": ("WebM", ["opus", "vorbis"], []),
    "mxf": ("MXF (broadcast)", ["pcm16", "pcm24"], []),
    "avi": ("AVI", ["pcm16", "mp3", "ac3"], []),
    "mpg": ("MPEG-PS (.mpg)", ["mp2", "ac3"], []),
    "ts": ("MPEG-TS (.ts)", ["aac", "mp2", "ac3"], []),
    "ogv": ("Ogg (.ogv)", ["vorbis", "opus"], []),
    "wmv": ("Windows Media (.wmv)", ["wma"], []),
}

AUDIO_FORMATS = [
    # id, rótulo, extensão, codecs (o primeiro é o padrão)
    ("mp3", "MP3", "mp3", ["mp3"]),
    ("m4a", "AAC (M4A)", "m4a", ["aac"]),
    ("opus", "Opus", "opus", ["opus"]),
    ("ogg", "Ogg Vorbis", "ogg", ["vorbis"]),
    ("flac", "FLAC (sem perdas)", "flac", ["flac"]),
    ("wav", "WAV", "wav", ["pcm16", "pcm24", "pcm32f"]),
    ("aiff", "AIFF", "aiff", ["pcm16be", "pcm24be"]),
    ("alac", "Apple Lossless (M4A)", "m4a", ["alac"]),
    ("ac3", "Dolby Digital AC-3", "ac3", ["ac3"]),
    ("wma", "Windows Media Audio", "wma", ["wma"]),
]


def audio_formats():
    return [f for f in AUDIO_FORMATS if all(has_encoder(AUDIO_CODECS[c][1]) for c in f[3][:1])]


# ---------------------------------------------------------------- vídeo
def _crf(table, q):
    return table[_QI.get(q, 2)]


def _rate(mbps):
    return ["-b:v", f"{mbps:g}M", "-maxrate", f"{mbps * 1.5:g}M", "-bufsize", f"{mbps * 2:g}M"]


def _x264(o):
    sp = {"fast": "veryfast", "medium": "medium", "slow": "slow"}[o["speed"]]
    q = (_rate(o["mbps"]) if o["quality"] == "bitrate" else ["-crf", str(_crf((14, 18, 23, 28), o["quality"]))])
    return ["-c:v", "libx264", "-preset", sp, "-profile:v", "high"] + q + ["-pix_fmt", "yuv420p"]


def _x265(o):
    sp = {"fast": "veryfast", "medium": "medium", "slow": "slow"}[o["speed"]]
    q = (_rate(o["mbps"]) if o["quality"] == "bitrate" else ["-crf", str(_crf((17, 21, 26, 31), o["quality"]))])
    tag = ["-tag:v", "hvc1"] if o["ext"] in ("mp4", "mov") else []
    return ["-c:v", "libx265", "-preset", sp, "-x265-params", "log-level=error"] + q + ["-pix_fmt", "yuv420p"] + tag


def _av1(o):
    sp = o["speed"]
    if has_encoder("libsvtav1"):
        q = (_rate(o["mbps"]) if o["quality"] == "bitrate" else ["-crf", str(_crf((22, 28, 34, 42), o["quality"]))])
        return ["-c:v", "libsvtav1", "-preset", str({"fast": 10, "medium": 8, "slow": 5}[sp])] + q + \
               ["-pix_fmt", "yuv420p"]
    if has_encoder("libaom-av1"):
        q = (_rate(o["mbps"]) if o["quality"] == "bitrate" else
             ["-crf", str(_crf((22, 28, 34, 42), o["quality"])), "-b:v", "0"])
        return ["-c:v", "libaom-av1", "-cpu-used", str({"fast": 8, "medium": 6, "slow": 4}[sp]), "-row-mt", "1"] + q + \
               ["-pix_fmt", "yuv420p"]
    q = (["-b:v", f"{o['mbps']:g}M"] if o["quality"] == "bitrate" else
         ["-qp", str(_crf((60, 80, 100, 130), o["quality"]))])
    return ["-c:v", "librav1e", "-speed", str({"fast": 10, "medium": 7, "slow": 4}[sp])] + q


def _vp9(o):
    cu = {"fast": 5, "medium": 3, "slow": 1}[o["speed"]]
    q = (_rate(o["mbps"]) if o["quality"] == "bitrate" else
         ["-crf", str(_crf((15, 24, 32, 40), o["quality"])), "-b:v", "0"])
    return ["-c:v", "libvpx-vp9", "-deadline", "good", "-cpu-used", str(cu), "-row-mt", "1"] + q + \
           ["-pix_fmt", "yuv420p"]


PRORES = [("0", "Proxy"), ("1", "LT"), ("2", "422"), ("3", "422 HQ"), ("4", "4444")]
DNXHR = [("dnxhr_lb", "LB (leve)"), ("dnxhr_sq", "SQ (padrão)"), ("dnxhr_hq", "HQ (alta)"),
         ("dnxhr_hqx", "HQX (10 bits)"), ("dnxhr_444", "444 (10 bits)")]


def _prores(o):
    p = o.get("profile") or "2"
    return ["-c:v", "prores_ks", "-profile:v", p, "-vendor", "apl0",
            "-pix_fmt", "yuv444p10le" if p == "4" else "yuv422p10le"]


def _dnxhr(o):
    p = o.get("profile") or "dnxhr_sq"
    pix = {"dnxhr_hqx": "yuv422p10le", "dnxhr_444": "yuv444p10le"}.get(p, "yuv422p")
    return ["-c:v", "dnxhd", "-profile:v", p, "-pix_fmt", pix]


def _q2(o, table=(2, 3, 5, 8)):
    if o["quality"] == "bitrate":
        return ["-b:v", f"{o['mbps']:g}M"]
    return ["-q:v", str(_crf(table, o["quality"]))]


def _hw(enc, kind):
    def build(o):
        q = _crf((19, 23, 27, 32), o["quality"]) if o["quality"] != "bitrate" else None
        if kind == "nvenc":
            sp = {"fast": "p3", "medium": "p5", "slow": "p7"}[o["speed"]]
            return ["-c:v", enc, "-preset", sp] + (["-rc", "vbr", "-cq", str(q), "-b:v", "0"] if q else
                                                   _rate(o["mbps"])) + ["-pix_fmt", "yuv420p"]
        if kind == "qsv":
            return ["-c:v", enc] + (["-global_quality", str(q)] if q else _rate(o["mbps"])) + ["-pix_fmt", "nv12"]
        return ["-c:v", enc] + (["-qp", str(q)] if q else _rate(o["mbps"]))
    return build


VIDEO_FORMATS = [
    # id, rótulo, grupo, codificador exigido, contêineres (1º = padrão), construtor, perfis
    ("h264", "H.264 / AVC (o mais compatível)", "Distribuição", "libx264", ["mp4", "mov", "mkv", "ts"], _x264, None),
    ("hevc", "H.265 / HEVC (metade do tamanho)", "Distribuição", "libx265", ["mp4", "mov", "mkv", "ts"], _x265, None),
    ("av1", "AV1 (o mais eficiente)", "Distribuição", ("libsvtav1", "libaom-av1", "librav1e"),
     ["mp4", "mkv", "webm"], _av1, None),
    ("vp9", "VP9 (web)", "Distribuição", "libvpx-vp9", ["webm", "mkv"], _vp9, None),
    ("prores", "Apple ProRes", "Edição e arquivo", "prores_ks", ["mov", "mkv"], _prores, PRORES),
    ("dnxhr", "Avid DNxHR", "Edição e arquivo", "dnxhd", ["mov", "mxf", "mkv"], _dnxhr, DNXHR),
    ("ffv1", "FFV1 (sem perdas, arquivo)", "Edição e arquivo", "ffv1", ["mkv"],
     lambda o: ["-c:v", "ffv1", "-level", "3", "-g", "1", "-slicecrc", "1", "-pix_fmt", "yuv420p"], None),
    ("utvideo", "Ut Video (sem perdas, rápido)", "Edição e arquivo", "utvideo", ["avi", "mkv"],
     lambda o: ["-c:v", "utvideo", "-pix_fmt", "yuv422p"], None),
    ("mpeg2", "MPEG-2 (DVD, TV)", "Legado", "mpeg2video", ["mpg", "ts", "mkv"],
     lambda o: ["-c:v", "mpeg2video", "-g", "15", "-bf", "2"] + _q2(o) + ["-pix_fmt", "yuv420p"], None),
    ("mpeg4", "MPEG-4 Part 2 (DivX/Xvid)", "Legado", "mpeg4", ["avi", "mp4", "mkv"],
     lambda o: ["-c:v", "mpeg4"] + (["-vtag", "xvid"] if o["ext"] == "avi" else []) + _q2(o) +
     ["-pix_fmt", "yuv420p"], None),
    ("mjpeg", "Motion JPEG", "Legado", "mjpeg", ["avi", "mov", "mkv"],
     lambda o: ["-c:v", "mjpeg"] + _q2(o) + ["-pix_fmt", "yuvj420p"], None),
    ("theora", "Theora", "Legado", "libtheora", ["ogv"],
     lambda o: ["-c:v", "libtheora"] + (["-b:v", f"{o['mbps']:g}M"] if o["quality"] == "bitrate" else
                                        ["-q:v", str(_crf((10, 8, 6, 4), o["quality"]))]), None),
    ("wmv", "Windows Media Video", "Legado", "wmv2", ["wmv"],
     lambda o: ["-c:v", "wmv2", "-b:v", f"{o['mbps'] if o['quality'] == 'bitrate' else o['auto_mbps']:g}M"], None),
    ("h264_nvenc", "H.264 na GPU NVIDIA (NVENC)", "Aceleração por GPU", "h264_nvenc", ["mp4", "mov", "mkv"],
     _hw("h264_nvenc", "nvenc"), None),
    ("hevc_nvenc", "H.265 na GPU NVIDIA (NVENC)", "Aceleração por GPU", "hevc_nvenc", ["mp4", "mkv"],
     _hw("hevc_nvenc", "nvenc"), None),
    ("av1_nvenc", "AV1 na GPU NVIDIA (NVENC)", "Aceleração por GPU", "av1_nvenc", ["mp4", "mkv", "webm"],
     _hw("av1_nvenc", "nvenc"), None),
    ("h264_qsv", "H.264 na GPU Intel (Quick Sync)", "Aceleração por GPU", "h264_qsv", ["mp4", "mkv"],
     _hw("h264_qsv", "qsv"), None),
    ("hevc_qsv", "H.265 na GPU Intel (Quick Sync)", "Aceleração por GPU", "hevc_qsv", ["mp4", "mkv"],
     _hw("hevc_qsv", "qsv"), None),
    ("av1_qsv", "AV1 na GPU Intel (Quick Sync)", "Aceleração por GPU", "av1_qsv", ["mp4", "mkv"],
     _hw("av1_qsv", "qsv"), None),
    ("h264_vaapi", "H.264 na GPU (VAAPI: Intel/AMD)", "Aceleração por GPU", "h264_vaapi", ["mp4", "mkv"],
     _hw("h264_vaapi", "vaapi"), None),
    ("hevc_vaapi", "H.265 na GPU (VAAPI: Intel/AMD)", "Aceleração por GPU", "hevc_vaapi", ["mp4", "mkv"],
     _hw("hevc_vaapi", "vaapi"), None),
    ("av1_vaapi", "AV1 na GPU (VAAPI: Intel/AMD)", "Aceleração por GPU", "av1_vaapi", ["mp4", "mkv", "webm"],
     _hw("av1_vaapi", "vaapi"), None),
    ("gif", "GIF animado", "Animação (sem som)", "gif", ["gif"], None, None),
    ("apng", "PNG animado (APNG)", "Animação (sem som)", "apng", ["apng"],
     lambda o: ["-c:v", "apng", "-plays", "0", "-pix_fmt", "rgb24", "-f", "apng"], None),
    ("webp", "WebP animado", "Animação (sem som)", ("libwebp_anim", "libwebp"), ["webp"],
     lambda o: ["-c:v", "libwebp_anim" if has_encoder("libwebp_anim") else "libwebp", "-loop", "0",
                "-quality", str(_crf((95, 85, 75, 60), o["quality"]) if o["quality"] != "bitrate" else 80),
                "-pix_fmt", "yuv420p"], None),
]
_HW = {"nvenc", "qsv", "vaapi"}
VAAPI_DEVICE = os.environ.get("DIRECTEUR_VAAPI_DEVICE", "/dev/dri/renderD128")


def _enc_ok(enc):
    encs = enc if isinstance(enc, tuple) else (enc,)
    return any(has_encoder(e) for e in encs)


def _hw_test(enc):
    """Codifica 5 quadros pequenos: só passa se a GPU e o driver existirem de fato."""
    args = [ffmpeg_bin(), "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=320x240:r=10:d=0.5"]
    if enc.endswith("_vaapi"):
        args = [ffmpeg_bin(), "-v", "error", "-vaapi_device", VAAPI_DEVICE, "-f", "lavfi",
                "-i", "testsrc2=s=320x240:r=10:d=0.5", "-vf", "format=nv12,hwupload"]
    args += ["-c:v", enc, "-f", "null", "-"]
    try:
        return subprocess.run(args, capture_output=True, timeout=20).returncode == 0
    except Exception:
        return False


_HW_CACHE = None


def hw_available():
    """{codificador: bool} das GPUs (em cache por versão do Directeur)."""
    global _HW_CACHE
    if _HW_CACHE is not None:
        return _HW_CACHE
    path = os.path.join(cache_dir(), "gpu-encoders.json")
    try:
        with open(path) as f:
            d = json.load(f)
        if d.get("version") == __version__ and d.get("ffmpeg") == ffmpeg_bin():
            _HW_CACHE = d["ok"]
            return _HW_CACHE
    except Exception:
        pass
    ok = {}
    for fid, _l, g, enc, *_r in VIDEO_FORMATS:
        if g == "Aceleração por GPU":
            ok[enc] = has_encoder(enc) and _hw_test(enc)
    _HW_CACHE = ok
    try:
        with open(path, "w") as f:
            json.dump({"version": __version__, "ffmpeg": ffmpeg_bin(), "ok": ok}, f)
    except OSError:
        pass
    return ok


def video_formats(include_hw=True):
    """[(grupo, [(id, rótulo)])] só com o que dá para usar nesta máquina."""
    hw = hw_available() if include_hw else {}
    groups = {}
    for fid, label, g, enc, conts, build, prof in VIDEO_FORMATS:
        if g == "Aceleração por GPU":
            if not hw.get(enc):
                continue
        elif not _enc_ok(enc):
            continue
        groups.setdefault(g, []).append((fid, label))
    return list(groups.items())


def vformat(fid):
    for f in VIDEO_FORMATS:
        if f[0] == fid:
            return f
    return VIDEO_FORMATS[0]


def video_args(fid, opts):
    """Argumentos de codificação. opts: quality, mbps, speed, ext, profile, auto_mbps."""
    f = vformat(fid)
    o = dict(quality="medium", mbps=8.0, speed="medium", ext=f[4][0], profile=None, auto_mbps=6.0)
    o.update(opts)
    return f[5](o) if f[5] else []


def estimate_mbps(fid, quality, w, h, fps, mbps=8.0, profile=None):
    """Estimativa grosseira da taxa de vídeo (Mb/s) para mostrar o tamanho provável."""
    if quality == "bitrate":
        return mbps
    px = w * h * float(fps)
    bpp = {"h264": (0.16, 0.10, 0.06, 0.035), "hevc": (0.09, 0.06, 0.035, 0.02),
           "av1": (0.07, 0.045, 0.028, 0.016), "vp9": (0.09, 0.06, 0.035, 0.02),
           "mpeg2": (0.35, 0.25, 0.16, 0.1), "mpeg4": (0.25, 0.16, 0.1, 0.06),
           "mjpeg": (1.2, 0.8, 0.5, 0.3), "theora": (0.2, 0.14, 0.09, 0.06), "ffv1": (4, 4, 4, 4),
           "utvideo": (5, 5, 5, 5), "gif": (0.6, 0.6, 0.6, 0.6), "apng": (1.5, 1.5, 1.5, 1.5),
           "webp": (0.3, 0.2, 0.14, 0.09)}
    if fid == "prores":
        return px / 1e6 * {"0": 0.65, "1": 1.4, "2": 2.0, "3": 3.0, "4": 4.6}.get(profile or "2", 2.0)
    if fid == "dnxhr":
        return px / 1e6 * {"dnxhr_lb": 0.75, "dnxhr_sq": 2.4, "dnxhr_hq": 3.6, "dnxhr_hqx": 3.6,
                           "dnxhr_444": 7.2}.get(profile or "dnxhr_sq", 2.4)
    key = fid.split("_")[0]
    t = bpp.get(key, bpp["h264"])
    return px * t[_QI.get(quality, 2)] / 1e6


# ---------------------------------------------------------------- imagem
IMAGE_FORMATS = [
    # id, rótulo, extensão, codificador, args
    ("png", "PNG (sem perdas)", "png", "png", ["-c:v", "png", "-pix_fmt", "rgb24"]),
    ("jpg", "JPEG", "jpg", "mjpeg", ["-c:v", "mjpeg", "-q:v", "2", "-pix_fmt", "yuvj444p"]),
    ("webp", "WebP", "webp", "libwebp", ["-c:v", "libwebp", "-quality", "90"]),
    ("tiff", "TIFF", "tiff", "tiff", ["-c:v", "tiff", "-pix_fmt", "rgb24", "-compression_algo", "lzw"]),
    ("avif", "AVIF", "avif", "libaom-av1", ["-c:v", "libaom-av1", "-still-picture", "1", "-crf", "24",
                                            "-pix_fmt", "yuv444p"]),
    ("jxl", "JPEG XL", "jxl", "libjxl", ["-c:v", "libjxl", "-distance", "1"]),
    ("bmp", "BMP", "bmp", "bmp", ["-c:v", "bmp"]),
    ("qoi", "QOI", "qoi", "qoi", ["-c:v", "qoi"]),
    ("dpx", "DPX (cinema)", "dpx", "dpx", ["-c:v", "dpx", "-pix_fmt", "rgb48le"]),
    ("exr", "OpenEXR", "exr", "exr", ["-c:v", "exr", "-pix_fmt", "gbrpf32le"]),
]


def image_formats():
    return [f for f in IMAGE_FORMATS if has_encoder(f[3])]


def iformat(fid):
    for f in IMAGE_FORMATS:
        if f[0] == fid:
            return f
    return IMAGE_FORMATS[0]


# ---------------------------------------------------------------- predefinições
# rótulo: dict com as escolhas do diálogo (o que não vier usa o padrão)
PRESETS = [
    ("Padrão (MP4 H.264, como o projeto)", dict(kind="video", vfmt="h264", ext="mp4", quality="high")),
    ("YouTube 1080p", dict(kind="video", vfmt="h264", ext="mp4", quality="high", size=(1920, 1080),
                           acodec="aac", abr=320, loudness=-14.0)),
    ("YouTube 4K", dict(kind="video", vfmt="h264", ext="mp4", quality="high", size=(3840, 2160),
                        acodec="aac", abr=320, loudness=-14.0)),
    ("Reels · TikTok · Shorts (1080×1920)", dict(kind="video", vfmt="h264", ext="mp4", quality="high",
                                                 size=(1080, 1920), fit="blur", acodec="aac", abr=256,
                                                 loudness=-14.0, fps=30)),
    ("Instagram feed retrato (1080×1350)", dict(kind="video", vfmt="h264", ext="mp4", quality="high",
                                                size=(1080, 1350), fit="blur", acodec="aac", abr=256,
                                                loudness=-14.0, fps=30)),
    ("Instagram quadrado (1080×1080)", dict(kind="video", vfmt="h264", ext="mp4", quality="high",
                                            size=(1080, 1080), fit="blur", acodec="aac", abr=256,
                                            loudness=-14.0, fps=30)),
    ("WhatsApp / mensagens (leve, 720p)", dict(kind="video", vfmt="h264", ext="mp4", quality="low",
                                               size=(1280, 720), acodec="aac", abr=128, fps=30)),
    ("Web moderna (AV1 em WebM)", dict(kind="video", vfmt="av1", ext="webm", quality="medium",
                                       acodec="opus", abr=160)),
    ("Arquivo mestre (ProRes 422 HQ)", dict(kind="video", vfmt="prores", ext="mov", profile="3",
                                            acodec="pcm24")),
    ("Intercâmbio Avid (DNxHR HQ em MXF)", dict(kind="video", vfmt="dnxhr", ext="mxf", profile="dnxhr_hq",
                                                acodec="pcm24")),
    ("Arquivo sem perdas (FFV1 + FLAC)", dict(kind="video", vfmt="ffv1", ext="mkv", acodec="flac")),
    ("DVD / TV (MPEG-2)", dict(kind="video", vfmt="mpeg2", ext="mpg", quality="high", acodec="ac3", abr=384)),
    ("GIF para redes", dict(kind="video", vfmt="gif", ext="gif", size=(640, None), fps=15)),
    ("Podcast (MP3 −16 LUFS)", dict(kind="audio", afmt="mp3", abr=128, channels=1, loudness=-16.0)),
    ("Música (FLAC)", dict(kind="audio", afmt="flac", sr=48000)),
    ("Estúdio (WAV 24 bits)", dict(kind="audio", afmt="wav", acodec="pcm24", sr=48000)),
]
