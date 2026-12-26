"""Análises com numpy: sincronizar ângulos pelo áudio (multicâmera) e rastrear movimento.

Vindo da linha 0.5.0 de 07/12 (historico/0.5.0). O numpy vem do pacote py312-numpy do pouOS."""
import subprocess

from .media import ffmpeg_bin, input_args


def _src(src, start=None, dur=None):
    """Argumentos de entrada para um caminho ou uma mídia (sequências de imagens, etc.)."""
    if isinstance(src, str):
        a = []
        if start is not None:
            a += ["-ss", f"{start:.4f}"]
        if dur is not None:
            a += ["-t", f"{dur:.4f}"]
        return a + ["-i", src]
    return input_args(src, start, dur)

SYNC_RATE = 4000           # Hz usados na correlação do áudio
SYNC_MAX_SECONDS = 600     # analisa no máximo 10 min de cada ângulo


def _np():
    try:
        import numpy
    except ImportError:
        raise RuntimeError("O módulo numpy não está instalado (pacote python3-numpy / py-numpy).")
    return numpy


def read_audio(path, rate=SYNC_RATE, seconds=SYNC_MAX_SECONDS):
    np = _np()
    cmd = [ffmpeg_bin(), "-v", "error", "-nostdin"] + _src(path, None, seconds) + ["-vn",
           "-ac", "1", "-ar", str(rate), "-f", "s16le", "-"]
    r = subprocess.run(cmd, capture_output=True, timeout=600)
    if r.returncode != 0:
        return np.zeros(0, dtype=np.float32)
    return np.frombuffer(r.stdout, dtype=np.int16).astype(np.float32) / 32768.0


def _envelope(x, rate):
    """Envelope de energia (100 Hz), mais robusto a microfones diferentes que a onda crua."""
    np = _np()
    hop = rate // 100
    n = len(x) // hop
    if n == 0:
        return np.zeros(0, dtype=np.float32)
    e = np.sqrt((x[:n * hop].reshape(n, hop) ** 2).mean(axis=1))
    e = np.diff(e, prepend=e[0])          # realça ataques (palmas, batidas, sílabas)
    e -= e.mean()
    sd = e.std()
    return e / sd if sd > 1e-9 else e


def audio_offset(ref, other, rate=SYNC_RATE):
    """Quanto (s) o início de `other` está depois do início de `ref`.
    Retorna (atraso, confiança 0..1)."""
    np = _np()
    a, b = _envelope(ref, rate), _envelope(other, rate)
    if len(a) < 50 or len(b) < 50:
        return 0.0, 0.0
    n = 1
    while n < len(a) + len(b):
        n *= 2
    fa, fb = np.fft.rfft(a, n), np.fft.rfft(b, n)
    xc = np.fft.irfft(fa * np.conj(fb), n)
    # índices: 0..len(a)-1 = b começa depois; final = b começa antes
    xc = np.concatenate((xc[-(len(b) - 1):], xc[:len(a)]))
    k = int(np.argmax(xc))
    lag = k - (len(b) - 1)
    peak = xc[k]
    norm = np.sqrt((a ** 2).sum() * (b ** 2).sum())
    conf = float(max(0.0, min(1.0, peak / norm))) if norm > 0 else 0.0
    return lag / 100.0, conf


def sync_by_audio(paths, progress=None):
    """Shifts (s) de cada arquivo em relação ao primeiro, pelo áudio. Retorna (shifts, confianças)."""
    ref = read_audio(paths[0])
    shifts, confs = [0.0], [1.0]
    for k, p in enumerate(paths[1:], 1):
        if progress:
            progress(k, len(paths))
        other = read_audio(p)
        off, conf = audio_offset(ref, other)
        shifts.append(off)
        confs.append(conf)
    return shifts, confs


# ---------- rastreamento de movimento ----------

TRACK_WIDTH = 320         # largura usada na análise
TRACK_FPS = 12.0          # amostras por segundo


def _frames(path, start, duration, w, h, fps):
    np = _np()
    cmd = [ffmpeg_bin(), "-v", "error", "-nostdin"] + _src(path, start, duration) + [
           "-vf", f"fps={fps},scale={w}:{h}", "-pix_fmt", "gray", "-f", "rawvideo", "-"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    size = w * h
    try:
        while True:
            buf = proc.stdout.read(size)
            if len(buf) < size:
                break
            yield np.frombuffer(buf, dtype=np.uint8).reshape(h, w).astype(np.float32)
    finally:
        proc.stdout.close()
        proc.kill()
        proc.wait()


def _match(np, frame, tmpl, cx, cy, radius):
    """Melhor posição (canto) do modelo perto de (cx, cy) por correlação normalizada."""
    th, tw = tmpl.shape
    H, W = frame.shape
    x0, y0 = max(0, cx - radius), max(0, cy - radius)
    x1, y1 = min(W - tw, cx + radius), min(H - th, cy + radius)
    if x1 < x0 or y1 < y0:
        return cx, cy, 0.0
    region = frame[y0:y1 + th, x0:x1 + tw]
    win = np.lib.stride_tricks.sliding_window_view(region, (th, tw))
    t = tmpl - tmpl.mean()
    tn = np.sqrt((t ** 2).sum()) or 1.0
    wm = win.mean(axis=(2, 3), keepdims=True)
    wz = win - wm
    num = (wz * t).sum(axis=(2, 3))
    den = np.sqrt((wz ** 2).sum(axis=(2, 3))) * tn
    score = num / np.maximum(den, 1e-6)
    iy, ix = np.unravel_index(int(np.argmax(score)), score.shape)
    return x0 + int(ix), y0 + int(iy), float(score[iy, ix])


def track_region(path, src_in, src_out, box, src_w, src_h, start_at=None, progress=None,
                 cancel=None):
    """Rastreia a região `box` = (cx, cy, w, h) normalizada, marcada no tempo `start_at` da fonte.
    Retorna [{"t": tempo da fonte, "x", "y"}] (centro normalizado)."""
    np = _np()
    ar = (src_w / src_h) if src_w and src_h else 16 / 9
    W = TRACK_WIDTH
    H = max(16, int(round(W / ar / 2)) * 2)
    cx, cy, bw, bh = box
    tw = max(8, int(bw * W))
    th = max(8, int(bh * H))
    start_at = src_in if start_at is None else max(src_in, min(src_out, start_at))
    radius = max(12, int(max(tw, th) * 0.8))
    dt = 1.0 / TRACK_FPS

    def run(a, b, backward):
        if b - a < dt / 2:
            return []
        frames = list(_frames(path, a, b - a, W, H, TRACK_FPS))
        times = [a + k * dt for k in range(len(frames))]
        if backward:
            frames.reverse()
            times.reverse()
        out = []
        x = int(cx * W - tw / 2)
        y = int(cy * H - th / 2)
        x = max(0, min(W - tw, x))
        y = max(0, min(H - th, y))
        tmpl = None
        for k, (f, t) in enumerate(zip(frames, times)):
            if cancel and cancel():
                break
            if tmpl is None:
                tmpl = f[y:y + th, x:x + tw].copy()
            else:
                nx, ny, sc = _match(np, f, tmpl, x, y, radius)
                x, y = nx, ny
                if sc > 0.6:   # atualiza o modelo devagar para acompanhar mudanças de aparência
                    tmpl = tmpl * 0.85 + f[y:y + th, x:x + tw] * 0.15
            out.append(dict(t=round(t, 4), x=round((x + tw / 2) / W, 5), y=round((y + th / 2) / H, 5)))
            if progress:
                progress(len(out))
        return out

    fwd = run(start_at, src_out, False)
    back = run(src_in, start_at, True)
    back.reverse()
    pts = back[:-1] + fwd if back and fwd and abs(back[-1]["t"] - fwd[0]["t"]) < dt else back + fwd
    pts.sort(key=lambda k: k["t"])
    return _smooth(pts)


def _smooth(pts, k=2):
    """Média móvel curta para tirar o tremido de um pixel."""
    if len(pts) < 2 * k + 1:
        return pts
    out = []
    for i, p in enumerate(pts):
        r = min(k, i, len(pts) - 1 - i)
        a, b = i - r, i + r + 1
        seg = pts[a:b]
        out.append(dict(t=p["t"], x=round(sum(q["x"] for q in seg) / len(seg), 5),
                        y=round(sum(q["y"] for q in seg) / len(seg), 5)))
    return out
