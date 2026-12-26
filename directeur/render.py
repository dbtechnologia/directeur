"""Monta o comando do FFmpeg que renderiza o projeto num arquivo final."""
import re

import os

from .effects import xfade_args
from .model import clip_audio_source
from .media import ffmpeg_bin, ffmpeg_major, cache_dir, input_args, compat_filters

PRESETS = {
    # nome: (extensão, args de vídeo ou None p/ só áudio, args de áudio)
    "MP4 H.264 (compatível)": ("mp4", ["-c:v", "libx264", "-preset", "medium", "-crf", "{crf}",
                                      "-pix_fmt", "yuv420p", "-movflags", "+faststart"],
                              ["-c:a", "aac", "-b:a", "192k"]),
    "MP4 H.265/HEVC (menor)": ("mp4", ["-c:v", "libx265", "-preset", "medium", "-crf", "{crf265}",
                                      "-pix_fmt", "yuv420p", "-tag:v", "hvc1", "-movflags", "+faststart"],
                              ["-c:a", "aac", "-b:a", "192k"]),
    "MKV H.264": ("mkv", ["-c:v", "libx264", "-preset", "medium", "-crf", "{crf}",
                          "-pix_fmt", "yuv420p"], ["-c:a", "aac", "-b:a", "192k"]),
    "WebM VP9": ("webm", ["-c:v", "libvpx-vp9", "-b:v", "0", "-crf", "{crfvp9}", "-row-mt", "1"],
                 ["-c:a", "libopus", "-b:a", "160k"]),
    "MOV ProRes 422 (edição)": ("mov", ["-c:v", "prores_ks", "-profile:v", "2",
                                        "-pix_fmt", "yuv422p10le"], ["-c:a", "pcm_s16le"]),
    "MP4 H.264 (GPU VAAPI, experimental)": ("mp4", ["-vaapi", "-c:v", "h264_vaapi", "-qp", "{crf}"],
                                             ["-c:a", "aac", "-b:a", "192k"]),
    "GIF animado": ("gif", ["-filter_complex_gif"], None),
    "Só áudio — MP3": ("mp3", None, ["-c:a", "libmp3lame", "-q:a", "2"]),
    "Só áudio — WAV": ("wav", None, ["-c:a", "pcm_s16le"]),
}
QUALITY = {"Alta": 0, "Média": 1, "Baixa (arquivo pequeno)": 2}
_CRF = {"crf": (18, 23, 28), "crf265": (22, 28, 32), "crfvp9": (24, 32, 40)}


PREVIEW_PRESET = ("mp4", ["-c:v", "libx264", "-preset", "ultrafast", "-crf", "28", "-g", "12",
                          "-pix_fmt", "yuv420p", "-movflags", "+faststart"],
                  ["-c:a", "aac", "-b:a", "128k"])
VAAPI_DEVICE = os.environ.get("DIRECTEUR_VAAPI_DEVICE", "/dev/dri/renderD128")


class RenderError(Exception):
    pass


def kf_expr(keys, field, tvar, ease="smooth"):
    """Expressão do FFmpeg que interpola keyframes no tempo `tvar`."""
    if not keys:
        return None
    if len(keys) == 1:
        return f"{keys[0][field]:.5f}"
    expr = f"{keys[-1][field]:.5f}"
    for a, b in reversed(list(zip(keys, keys[1:]))):
        span = max(1e-6, b["t"] - a["t"])
        u = f"clip(({tvar}-{a['t']:.4f})/{span:.4f},0,1)"
        if ease == "smooth":
            u = f"({u}*{u}*(3-2*{u}))"
        seg = f"({a[field]:.5f}+({b[field] - a[field]:.5f})*{u})"
        expr = f"if(lt({tvar},{b['t']:.4f}),{seg},{expr})"
    return f"if(lt({tvar},{keys[0]['t']:.4f}),{keys[0][field]:.5f},{expr})"


def smooth_path(points, w, h, closed=True):
    """QPainterPath suave (Catmull-Rom) pelos pontos normalizados."""
    from .qt.QtGui import QPainterPath
    from .qt.QtCore import QPointF
    pts = [QPointF(x * w, y * h) for x, y in points]
    path = QPainterPath()
    if not pts:
        return path
    path.moveTo(pts[0])
    n = len(pts)
    if n < 3:
        for q in pts[1:]:
            path.lineTo(q)
        return path
    rng = range(n) if closed else range(n - 1)
    for i in rng:
        p0, p1 = pts[(i - 1) % n], pts[i]
        p2, p3 = pts[(i + 1) % n], pts[(i + 2) % n]
        if not closed:
            p0 = pts[max(0, i - 1)]
            p3 = pts[min(n - 1, i + 2)]
        c1 = p1 + (p2 - p0) / 6.0
        c2 = p2 - (p3 - p1) / 6.0
        path.cubicTo(c1, c2, p2)
    if closed:
        path.closeSubpath()
    return path


def _mask_png(c, w, h):
    """PNG em tons de cinza com a forma da máscara (branco = visível)."""
    from .titles import _ensure_app
    _ensure_app()
    from .qt.QtGui import QImage, QPainter, QColor
    from .qt.QtCore import Qt, QRectF
    import hashlib
    inv = bool(getattr(c, "mask_invert", False))
    pts = getattr(c, "mask_points", [])
    key = f"{c.mask}|{c.mask_w:.3f}|{c.mask_h:.3f}|{w}|{h}|{inv}|{pts}"
    path = os.path.join(cache_dir(), "mask-" + hashlib.sha1(key.encode()).hexdigest() + ".png")
    if os.path.exists(path):
        return path
    bg, fg = (QColor(255, 255, 255), QColor(0, 0, 0)) if inv else (QColor(0, 0, 0), QColor(255, 255, 255))
    img = QImage(w, h, QImage.Format_RGB32)
    img.fill(bg)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(fg)
    mw, mh = w * c.mask_w, h * c.mask_h
    r = QRectF((w - mw) / 2, (h - mh) / 2, mw, mh)
    if c.mask == "path":
        if len(pts) >= 3:
            p.drawPath(smooth_path(pts, w, h))
        else:
            p.fillRect(img.rect(), fg)
    elif c.mask == "ellipse":
        p.drawEllipse(r)
    elif c.mask == "rounded":
        rad = min(mw, mh) * 0.18
        p.drawRoundedRect(r, rad, rad)
    else:
        p.drawRect(r)
    p.end()
    img.save(path, "PNG")
    return path


def _f(x):
    return f"{x:.4f}"


def atempo_chain(speed):
    """atempo só aceita 0.5..2 por estágio: encadeia quantos forem precisos."""
    parts = []
    s = speed
    while s > 2.0:
        parts.append("atempo=2.0")
        s /= 2.0
    while s < 0.5:
        parts.append("atempo=0.5")
        s /= 0.5
    parts.append(f"atempo={s:.5f}")
    return ",".join(parts)


def _esc(path):
    """Escapa um caminho para uso dentro de um filtro do FFmpeg."""
    return path.replace("\\", "/").replace(":", "\\:").replace("'", "\\'")


def _effect_filters(c):
    """Efeitos de vídeo aplicados antes do redimensionamento."""
    f = []
    if c.stabilize:
        f.append("deshake")
    if c.denoise:
        f.append("hqdn3d=3:3:6:6")
    return f


def _color_filters(c):
    f = []
    sh, mi, hi = list(c.wheel_shadows), list(c.wheel_mids), list(c.wheel_highs)
    if abs(c.temperature) > 0.01:
        t = max(-1.0, min(1.0, c.temperature)) * 0.3
        mi = [mi[0] + t, mi[1] + t * 0.2, mi[2] - t]
        hi = [hi[0] + t * 0.5, hi[1], hi[2] - t * 0.5]
    vals = [max(-1.0, min(1.0, v)) for v in sh + mi + hi]
    if any(abs(v) > 1e-3 for v in vals):
        names = ["rs", "gs", "bs", "rm", "gm", "bm", "rh", "gh", "bh"]
        f.append("colorbalance=" + ":".join(f"{n}={v:.3f}" for n, v in zip(names, vals)))
    if c.has_curves():
        names = {"master": "master", "r": "red", "g": "green", "b": "blue"}
        parts = []
        for k, pts in sorted(c.curves.items()):
            if len(pts) >= 2:
                pts = sorted(pts)
                parts.append(f"{names[k]}='" + " ".join(f"{x:.4f}/{y:.4f}" for x, y in pts) + "'")
        if parts:
            f.append("curves=" + ":".join(parts))
    if abs(c.hue) > 0.5:
        f.append(f"hue=h={c.hue:.1f}")
    if c.lut:
        f.append(f"lut3d=file='{_esc(c.lut)}'")
    if c.has_color():
        f.append(f"eq=brightness={c.brightness:.3f}:contrast={c.contrast:.3f}:"
                 f"saturation={c.saturation:.3f}:gamma={c.gamma:.3f}")
    if c.hflip:
        f.append("hflip")
    if c.vflip:
        f.append("vflip")
    if c.sharpen > 0.01:
        f.append(f"unsharp=5:5:{min(c.sharpen, 3.0):.2f}:5:5:0")
    if c.blur > 0.01:
        f.append(f"gblur=sigma={c.blur:.2f}")
    if c.vignette:
        f.append("vignette=PI/4.5")
    return f


def _kenburns(c, W, H, FPS, d):
    """Zoom/enquadramento (com keyframes) na V1, via zoompan. Retorna filtro ou None."""
    if not c.has_motion():
        return None
    tv = f"(on/{float(FPS):.4f})"
    if c.keyframes:
        keys = [dict(k, scale=max(1.0, k["scale"])) for k in c.keyframes]
        z = kf_expr(keys, "scale", tv, c.ease)
        px = kf_expr(keys, "x", tv, c.ease)
        py = kf_expr(keys, "y", tv, c.ease)
    else:
        z, px, py = f"{max(1.0, c.scale):.4f}", f"{c.x:.4f}", f"{c.y:.4f}"
    # sobe a resolução 2x antes para o movimento ficar suave
    return (f"scale={W * 2}:{H * 2},zoompan=z='{z}':x='(iw-iw/zoom)/2*(1+({px}))':"
            f"y='(ih-ih/zoom)/2*(1+({py}))':d=1:s={W}x{H}:fps={FPS}")


def _volume(c, offset=0.0):
    """Filtro de volume (fixo ou animado por keyframes)."""
    if c.vol_keys:
        tv = f"(t-{offset:.4f})" if offset else "t"
        return f"volume='{kf_expr(c.vol_keys, 'v', tv, c.ease)}':eval=frame"
    return f"volume={c.volume:.3f}"


_UID = [0]


def _uniq(f):
    """Efeitos compostos usam rótulos internos {u}; cada uso recebe um rótulo único."""
    if "{u}" in f:
        _UID[0] += 1
        f = f.replace("{u}", f"u{_UID[0]}")
    return f


def _stack(c, kind, stage="pre", ctx=None):
    """Filtros da pilha de efeitos do clipe (catálogo + plugins), na ordem."""
    out = []
    for spec, e in c.active_effects(kind):
        if kind == "video" and getattr(spec, "stage", "pre") != stage:
            continue
        try:
            f = spec.build(e.get("params", {}), ctx)
        except Exception:
            continue
        if f:
            out.append(_uniq(f))
    return out


def track_fx_chains(c, m, src_label, out_label, tag, sp):
    """Desfoca ou pixeliza a região rastreada (coordenadas da fonte, antes do enquadramento).
    O `t` do filtro é o tempo do clipe na linha do tempo; vira tempo da fonte pela velocidade."""
    if not (c.track_fx and c.track and m.width and m.height):
        return None
    sw = int((m.width * (getattr(m, "sar", 1.0) or 1.0)) // 2 * 2)
    sh = m.height
    bw = max(8, int(c.track_w * sw) // 2 * 2)
    bh = max(8, int(c.track_h * sh) // 2 * 2)
    st = f"({c.src_out:.4f}-t*{sp:.5f})" if c.reverse else f"({c.src_in:.4f}+t*{sp:.5f})"
    from .model import simplify_keys
    keys = simplify_keys(c.track, tol=0.003)
    ex = kf_expr(keys, "x", st, "linear")
    ey = kf_expr(keys, "y", st, "linear")
    cx = f"clip(({ex})*{sw}-{bw / 2:.1f},0,{sw - bw})"
    cy = f"clip(({ey})*{sh}-{bh / 2:.1f},0,{sh - bh})"
    amt = max(0.05, min(1.0, c.track_amount))
    if c.track_fx == "pixelate":
        cell = max(2, int(min(bw, bh) * amt / 4))
        fx = (f"scale={max(1, bw // cell)}:{max(1, bh // cell)}:flags=area,"
              f"scale={bw}:{bh}:flags=neighbor")
    else:
        rad = max(2, int(min(bw, bh) * amt / 4))
        fx = f"boxblur={rad}:2"
    return [f"[{src_label}]split[tk{tag}a][tk{tag}b]",
            f"[tk{tag}b]crop=w={bw}:h={bh}:x='{cx}':y='{cy}',{fx}[tk{tag}c]",
            f"[tk{tag}a][tk{tag}c]overlay=x='{cx}':y='{cy}':eval=frame[{out_label}]"]


def _compat(m):
    """Filtros de compatibilidade da fonte: entrelaçado, HDR→SDR, pixel não quadrado."""
    return compat_filters(m)


def _fit(mode, W, H, bg="#000000"):
    """Enquadramento da fonte na tela do projeto."""
    col = bg.replace("#", "0x")
    if mode == "fill":
        return [f"scale={W}:{H}:force_original_aspect_ratio=increase", f"crop={W}:{H}"]
    if mode == "stretch":
        return [f"scale={W}:{H}"]
    if mode == "blur":
        return [_uniq(f"split=2[fg{{u}}][bg{{u}}];[bg{{u}}]scale={W}:{H}:force_original_aspect_ratio=increase,"
                      f"crop={W}:{H},gblur=sigma=40,eq=brightness=-0.06:saturation=1.1[bb{{u}}];"
                      f"[fg{{u}}]scale={W}:{H}:force_original_aspect_ratio=decrease[ff{{u}}];"
                      f"[bb{{u}}][ff{{u}}]overlay=(W-w)/2:(H-h)/2")]
    return [f"scale={W}:{H}:force_original_aspect_ratio=decrease",
            f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:color={col}"]


def _slowmo(c, sp, FPS):
    if sp >= 0.999 or c.slowmo == "none":
        return []
    if c.slowmo == "flow":
        return [f"minterpolate=fps={FPS}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1"]
    return [f"framerate=fps={FPS}"]


def _channels(c, m):
    mode = getattr(c, "channels", "stereo")
    if (m.channels or 2) < 2 or mode in ("", "stereo"):
        return []
    return {"left": ["pan=stereo|c0=c0|c1=c0"], "right": ["pan=stereo|c0=c1|c1=c1"],
            "mono": ["pan=stereo|c0=0.5*c0+0.5*c1|c1=0.5*c0+0.5*c1"],
            "swap": ["pan=stereo|c0=c1|c1=c0"]}.get(mode, [])


def _track_mix(project, trackname):
    tr = project.tracks.get(trackname, {})
    out = []
    g = float(tr.get("gain", 0.0) or 0.0)
    if abs(g) > 0.01:
        out.append(f"volume={g:.2f}dB")
    pan = float(tr.get("pan", 0.0) or 0.0)
    if abs(pan) > 0.01:
        out.append(f"pan=stereo|c0={min(1, 1 - pan):.3f}*c0|c1={min(1, 1 + pan):.3f}*c1")
    return out


def _clip_fades(c):
    f = []
    if c.fade_in > 0:
        f.append(f"afade=t=in:st=0:d={_f(c.fade_in)}")
    if c.fade_out > 0:
        f.append(f"afade=t=out:st={_f(max(0, c.duration - c.fade_out))}:d={_f(c.fade_out)}")
    return f


def _audio_fx(c, SR=48000):
    f = []
    if c.reverse:
        f.append("areverse")
    if c.a_denoise:
        f.append("afftdn=nf=-25")
    if c.a_voice:
        f.append("highpass=f=80,equalizer=f=3000:t=q:w=1:g=4,equalizer=f=250:t=q:w=1:g=-2")
    if c.a_compress:
        f.append("acompressor=threshold=0.1:ratio=4:attack=10:release=200:makeup=2")
    if c.a_normalize:
        f.append(f"loudnorm=I=-16:TP=-1.5:LRA=11,aresample={SR}")
    f += [x.replace("aresample=48000", f"aresample={SR}") for x in _stack(c, "audio", ctx={"SR": SR})]
    if f:
        f.append(f"aformat=sample_rates={SR}:channel_layouts=stereo")
    return f


def _graph(project, W, H, FPS, want_video=True, title_png=None):
    """Monta entradas e cadeias. Retorna (inputs, chains, vlabel, alabel, total)."""
    if not project.storyline and project.duration() <= 0:
        raise RenderError("A trilha principal está vazia: arraste ao menos um vídeo ou imagem.")
    inputs, chains = [], []
    counter = [0]
    SR = int(getattr(project, "sample_rate", 48000) or 48000)

    def add_input(args):
        inputs.extend(args)
        counter[0] += 1
        return counter[0] - 1

    vlabels, alabels, durs, trans, ttypes = [], [], [], [], []
    for n, c in enumerate(project.storyline):
        m = project.media[c.media_id]
        d = c.duration
        sp = c.speed if m.kind == "video" else 1.0
        if m.kind == "image":
            i = add_input(["-loop", "1", "-framerate", str(FPS), "-t", _f(d), "-i", m.path])
        elif m.kind == "video":
            i = add_input(input_args(m, c.src_in, c.span))
        else:
            raise RenderError(f"'{m.name}' é só áudio e não pode ficar na trilha principal.")
        ctx = {"W": W, "H": H, "FPS": FPS, "SR": SR}
        if want_video:
            vf = _compat(m)
            vf += ["reverse"] if (c.reverse and m.kind == "video") else []
            vf += [f"setpts=(PTS-STARTPTS)/{sp:.5f}" if abs(sp - 1) > 1e-4 else "setpts=PTS-STARTPTS"]
            vf += _slowmo(c, sp, FPS)
            vf += _effect_filters(c)
            tk = track_fx_chains(c, m, f"tp{n}", f"tq{n}", n, sp) if m.kind == "video" else None
            src = f"[{i}:v]"
            if tk:
                chains.append(src + ",".join(vf + ["format=yuv420p"]) + f"[tp{n}]")
                chains.extend(tk)
                vf, src = [], f"[tq{n}]"
            vf += _color_filters(c) + _stack(c, "video", "pre", ctx)
            if not project.visible("V1"):
                vf.append("lutyuv=y=16:u=128:v=128")
            vf += _fit(c.fit or project.fit_mode, W, H, project.bg_color) + ["setsar=1", f"fps={FPS}"]
            kb = _kenburns(c, W, H, FPS, d)
            if kb:
                vf.append(kb)
            vf += _stack(c, "video", "post", ctx)
            vf += ["format=yuv420p", f"trim=duration={_f(d)}", "setpts=PTS-STARTPTS", "settb=AVTB"]
            chains.append(src + ",".join(vf) + f"[v{n}]")
        # multicâmera: o som pode vir sempre do mesmo ângulo (microfone principal)
        am, a_in = (clip_audio_source(project, c) if m.kind == "video" else (m, c.src_in))
        ai = i
        if am is not m:
            ai = add_input(input_args(am, a_in, c.span)) if am.has_audio else None
        if m.kind == "video" and am.has_audio and ai is not None and project.audible("V1"):
            st = min(max(0, getattr(c, "audio_stream", 0)), max(0, am.audio_streams - 1))
            af = f"[{ai}:a:{st}]" + ",".join(_channels(c, am) + [
                f"aformat=sample_rates={SR}:channel_layouts=stereo",
                f"atrim=duration={_f(c.span)}", "asetpts=PTS-STARTPTS"])
            for x in _audio_fx(c, SR):
                af += "," + x
            if abs(sp - 1) > 1e-4:
                af += "," + atempo_chain(sp)
            af += "," + _volume(c)
            for x in _clip_fades(c) + _track_mix(project, "V1"):
                af += "," + x
        else:
            af = f"anullsrc=r={SR}:cl=stereo"
        af += f",apad=whole_dur={_f(d)},atrim=duration={_f(d)}[a{n}]"
        chains.append(af)
        vlabels.append(f"v{n}")
        alabels.append(f"a{n}")
        durs.append(d)
        trans.append(c.transition if n > 0 else 0.0)
        ttypes.append(c.transition_type or "fade")

    if not alabels:
        # trecho sem V1 (só áudio, V2 ou títulos): base preta e silêncio
        tot0 = project.duration()
        if want_video:
            chains.append(f"color=c=black:s={W}x{H}:r={FPS}:d={_f(tot0)},format=yuv420p,"
                          f"settb=AVTB[vb]")
            vlabels.append("vb")
        chains.append(f"anullsrc=r={SR}:cl=stereo,atrim=duration={_f(tot0)}[ab]")
        alabels.append("ab")
        durs.append(tot0)
        trans.append(0.0)
        ttypes.append("fade")
    vcur, acur, length = vlabels[0], alabels[0], durs[0]
    for n in range(1, len(alabels)):
        t = trans[n]
        vo, ao = f"vj{n}", f"aj{n}"
        if t > 0.001:
            if want_video:
                chains.append(f"[{vcur}][{vlabels[n]}]xfade={xfade_args(ttypes[n])}:duration={_f(t)}:"
                              f"offset={_f(length - t)},settb=AVTB[{vo}]")
            chains.append(f"[{acur}][{alabels[n]}]acrossfade=d={_f(t)}:c1=tri:c2=tri[{ao}]")
            length += durs[n] - t
        else:
            if want_video:
                chains.append(f"[{vcur}][{vlabels[n]}]concat=n=2:v=1:a=0,settb=AVTB[{vo}]")
            chains.append(f"[{acur}][{alabels[n]}]concat=n=2:v=0:a=1[{ao}]")
            length += durs[n]
        vcur, acur = vo, ao

    total = max(length, project.duration())
    if want_video and total > length + 0.01:
        chains.append(f"[{vcur}]tpad=stop_mode=add:stop_duration={_f(total - length)}:color=black[vx]")
        vcur = "vx"
    chains.append(f"[{acur}]apad=whole_dur={_f(total)}[ax]")
    acur = "ax"

    # trilha V2 (sobreposição com posição, escala, opacidade, chroma key)
    if want_video:
        for k, c in enumerate(sorted(project.overlay, key=lambda x: (x.lane, x.start))):
            m = project.media[c.media_id]
            if not project.visible(f"V{c.lane + 2}"):
                continue
            if not m.has_video:
                continue
            d = c.duration
            if m.kind == "image":
                i = add_input(["-loop", "1", "-framerate", str(FPS), "-t", _f(d), "-i", m.path])
                sp = 1.0
            else:
                i = add_input(input_args(m, c.src_in, c.span))
                sp = c.speed
            # tamanho "cheio" (escala 1) respeitando a proporção da fonte (e do pixel)
            ar = (m.width * (m.sar or 1.0) / m.height) if (m.width and m.height) else W / H
            fw, fh = (W, W / ar) if ar >= W / H else (H * ar, H)
            fw, fh = max(2, int(fw) // 2 * 2), max(2, int(fh) // 2 * 2)
            keys = c.keyframes
            anim_scale = keys and len({round(k["scale"], 4) for k in keys}) > 1 and ffmpeg_major() >= 5
            octx = {"W": fw, "H": fh, "FPS": FPS, "SR": SR}
            of = _compat(m) + (["reverse"] if (c.reverse and m.kind == "video") else [])
            of += [f"setpts=(PTS-STARTPTS)/{sp:.5f}"] + _slowmo(c, sp, FPS)
            of += _effect_filters(c) + _color_filters(c) + _stack(c, "video", "pre", octx)
            of += [f"scale={fw}:{fh}", "setsar=1"] + _stack(c, "video", "post", octx)
            of += [f"fps={FPS}", f"trim=duration={_f(d)}", "setpts=PTS-STARTPTS", "format=yuva420p"]
            if c.chroma:
                of.append(f"chromakey=color={c.chroma.replace('#', '0x')}:"
                          f"similarity={c.chroma_sim:.3f}:blend={c.chroma_blend:.3f}")
            pre = f"[{i}:v]" + ",".join(of)
            if c.mask:
                mi_ = add_input(["-loop", "1", "-framerate", str(FPS), "-t", _f(d), "-i",
                                 _mask_png(c, fw, fh)])
                feather = max(0.0, c.mask_feather) * min(fw, fh) * 0.5
                chains.append(pre + f"[ok{k}]")
                chains.append(f"[{mi_}:v]format=gray" + (f",gblur=sigma={feather:.2f}" if feather > 0.5 else "")
                              + f",scale={fw}:{fh}[mk{k}]")
                if c.chroma:
                    chains.append(f"[ok{k}]split[ok{k}a][ok{k}b]")
                    chains.append(f"[ok{k}a]alphaextract[ka{k}]")
                    chains.append(f"[ka{k}][mk{k}]blend=all_mode=multiply[am{k}]")
                    chains.append(f"[ok{k}b][am{k}]alphamerge")
                else:
                    chains.append(f"[ok{k}][mk{k}]alphamerge")
                pre = ""
                chains[-1] += f"[om{k}]"
                pre = f"[om{k}]format=yuva420p"
            # escala (fixa ou animada)
            if anim_scale:
                se = kf_expr(keys, "scale", "t", c.ease)
                of = [f"scale=w='max(2,trunc({fw}*({se})/2)*2)':h='max(2,trunc({fh}*({se})/2)*2)':eval=frame"]
            else:
                sc = max(0.02, (keys[0]["scale"] if keys else c.scale))
                of = [f"scale={max(2, int(fw * sc) // 2 * 2)}:{max(2, int(fh * sc) // 2 * 2)}"]
            of.append("format=yuva420p")
            if c.opacity < 0.999:
                of.append(f"colorchannelmixer=aa={max(0.0, c.opacity):.3f}")
            if c.fade_in > 0:
                of.append(f"fade=t=in:st=0:d={_f(min(c.fade_in, d))}:alpha=1")
            if c.fade_out > 0:
                of.append(f"fade=t=out:st={_f(max(0, d - c.fade_out))}:d={_f(min(c.fade_out, d))}:alpha=1")
            of.append(f"setpts=PTS-STARTPTS+{_f(c.start)}/TB")
            chains.append((pre + "," if pre else "") + ",".join(of) + f"[o{k}]")
            tv = f"(t-{_f(c.start)})"
            ex = kf_expr(keys, "x", tv, c.ease) if keys else f"{c.x:.4f}"
            ey = kf_expr(keys, "y", tv, c.ease) if keys else f"{c.y:.4f}"
            ox = f"(W-w)/2+({ex})*W/2"
            oy = f"(H-h)/2+({ey})*H/2"
            chains.append(f"[{vcur}][o{k}]overlay=x='{ox}':y='{oy}':eval=frame:eof_action=pass:"
                          f"format=auto:enable='between(t,{_f(c.start)},{_f(c.start + d)})'[vo{k}]")
            vcur = f"vo{k}"

    # títulos sobrepostos
    if want_video and project.titles:
        if title_png is None:
            from .titles import title_png as title_png
        for k, ti in enumerate(sorted(project.titles, key=lambda x: x.start)):
            if not ti.text.strip():
                continue
            anim = getattr(ti, "animation", "none") or "none"
            png = title_png(ti, W, H, roll=(anim == "roll"))
            i = add_input(["-loop", "1", "-framerate", str(FPS), "-t", _f(ti.duration), "-i", png])
            fd = min(ti.fade, ti.duration / 2)
            tf = [f"fps={FPS}", "format=rgba"]
            if fd > 0 and not getattr(ti, "cut_in", False):
                tf.append(f"fade=t=in:st=0:d={_f(fd)}:alpha=1")
            if fd > 0 and not getattr(ti, "cut_out", False):
                tf.append(f"fade=t=out:st={_f(ti.duration - fd)}:d={_f(fd)}:alpha=1")
            tf += [f"setpts=PTS-STARTPTS+{_f(ti.start)}/TB"]
            chains.append(f"[{i}:v]" + ",".join(tf) + f"[t{k}]")
            lt = f"(t-{_f(ti.start)})"
            ad = max(0.2, min(ti.fade * 2 if ti.fade > 0 else 0.6, ti.duration / 2))
            ease = f"(1-pow(1-min(1,{lt}/{_f(ad)}),3))"
            pos = {"slide_up": f":x=0:y='{H * 0.12:.1f}*(1-{ease})'",
                   "slide_left": f":x='{W * 0.15:.1f}*(1-{ease})':y=0",
                   "slide_right": f":x='-{W * 0.15:.1f}*(1-{ease})':y=0",
                   "roll": f":x=0:y='H-{lt}/{_f(ti.duration)}*(H+h)'"}.get(anim, "")
            chains.append(f"[{vcur}][t{k}]overlay=eof_action=pass:format=auto{pos}:eval=frame:"
                          f"enable='between(t,{_f(ti.start)},{_f(ti.start + ti.duration)})'[vt{k}]")
            vcur = f"vt{k}"

    # trilhas de áudio livres
    mix = [acur]
    sources = [c for c in project.audio if project.audible(f"A{c.lane + 1}")] + \
              [c for c in project.overlay if project.audible(f"V{c.lane + 2}")
                                            if project.media[c.media_id].kind == "video"
                                            and c.volume > 0.001]
    for k, c in enumerate(sources):
        m = project.media[c.media_id]
        if not m.has_audio:
            continue
        i = add_input(input_args(m, c.src_in, c.span))
        st = min(max(0, getattr(c, "audio_stream", 0)), max(0, m.audio_streams - 1))
        f = f"[{i}:a:{st}]" + ",".join(_channels(c, m) + [
            f"aformat=sample_rates={SR}:channel_layouts=stereo", f"atrim=duration={_f(c.span)}",
            "asetpts=PTS-STARTPTS"])
        for x in _audio_fx(c, SR):
            f += "," + x
        if abs(c.speed - 1) > 1e-4:
            f += "," + atempo_chain(c.speed)
        f += "," + _volume(c)
        tname = f"A{c.lane + 1}" if c in project.audio else f"V{c.lane + 2}"
        for x in _clip_fades(c) + _track_mix(project, tname):
            f += "," + x
        ms = int(round(c.start * 1000))
        f += f",adelay={ms}|{ms},apad=whole_dur={_f(total)}[m{k}]"
        chains.append(f)
        mix.append(f"m{k}")
    if len(mix) > 1 and project.ducking:
        # música/outras trilhas abaixam quando há som na V1 (fala)
        others = mix[1:]
        if len(others) > 1:
            chains.append("".join(f"[{x}]" for x in others) +
                          f"amix=inputs={len(others)}:duration=first:dropout_transition=0,"
                          f"volume={len(others)}[mus]")
        else:
            chains.append(f"[{others[0]}]anull[mus]")
        chains.append(f"[{acur}]asplit=2[dlg][sc]")
        chains.append("[mus][sc]sidechaincompress=threshold=0.02:ratio=8:attack=30:release=600"
                      ":makeup=1[musd]")
        chains.append("[dlg][musd]amix=inputs=2:duration=first:dropout_transition=0,volume=2[amx]")
        acur = "amx"
    elif len(mix) > 1:
        chains.append("".join(f"[{x}]" for x in mix) +
                      f"amix=inputs={len(mix)}:duration=first:dropout_transition=0,"
                      f"volume={len(mix)}[amx]")
        acur = "amx"
    return inputs, chains, (vcur if want_video else None), acur, total


def _post(project, chains, vcur, acur, total, start, end):
    vpost, apost = [], []
    if project.fade_in > 0:
        vpost.append(f"fade=t=in:st=0:d={_f(project.fade_in)}")
        apost.append(f"afade=t=in:st=0:d={_f(project.fade_in)}")
    if project.fade_out > 0:
        st = max(0.0, total - project.fade_out)
        vpost.append(f"fade=t=out:st={_f(st)}:d={_f(project.fade_out)}")
        apost.append(f"afade=t=out:st={_f(st)}:d={_f(project.fade_out)}")
    s = max(0.0, start or 0.0)
    e = min(total, end) if end else total
    if e <= s:
        raise RenderError("Intervalo de exportação vazio.")
    if s > 0 or e < total:
        vpost.append(f"trim=start={_f(s)}:end={_f(e)},setpts=PTS-STARTPTS")
        apost.append(f"atrim=start={_f(s)}:end={_f(e)},asetpts=PTS-STARTPTS")
    vpost.append(f"trim=duration={_f(e - s)}")
    apost.append(f"atrim=duration={_f(e - s)}")
    mg = float(getattr(project, "master_gain", 0.0) or 0.0)
    if abs(mg) > 0.01:
        apost.append(f"volume={mg:.2f}dB")
    lu = getattr(project, "loudness", None)
    if lu is not None:
        sr = int(getattr(project, "sample_rate", 48000) or 48000)
        apost.append(f"loudnorm=I={float(lu):.1f}:TP=-1.0:LRA=11,aresample={sr}")
    if vcur:
        chains.append(f"[{vcur}]" + ",".join(vpost) + "[vout]")
    chains.append(f"[{acur}]" + ",".join(apost) + "[aout]")
    return e - s


def build_command(project, out_path, preset="MP4 H.264 (compatível)", quality="Média",
                  width=None, height=None, fps=None, start=None, end=None, title_png=None):
    """Retorna (argv, duração). start/end exportam só um intervalo."""
    W = int(width or project.width)
    H = int(height or project.height)
    W -= W % 2
    H -= H % 2
    FPS = fps or project.fps
    ext, vargs, aargs = PREVIEW_PRESET if preset == "__preview__" else PRESETS[preset]
    vaapi = bool(vargs) and vargs[0] == "-vaapi"
    if vaapi:
        vargs = vargs[1:]
    gif = vargs == ["-filter_complex_gif"]
    if gif:
        # GIF: limita a 15 q/s e 640 px de largura para não ficar enorme
        FPS = min(float(FPS), 15)
        if W > 640:
            H = int(H * 640 / W) // 2 * 2
            W = 640
    want_video = vargs is not None
    inputs, chains, vcur, acur, total = _graph(project, W, H, FPS, want_video, title_png)
    dur = _post(project, chains, vcur, acur, total, start, end)
    q = QUALITY.get(quality, 1)
    argv = [ffmpeg_bin(), "-y", "-hide_banner", "-nostdin"]
    if vaapi:
        argv += ["-vaapi_device", VAAPI_DEVICE]
        chains[-2] = chains[-2].replace("[vout]", ",format=nv12,hwupload[vout]")
    argv += inputs
    if gif:
        chains.append("[vout]split[g1][g2];[g1]palettegen=stats_mode=diff[pal];"
                      "[g2][pal]paletteuse=dither=bayer:bayer_scale=4[gout];[aout]anullsink")
        argv += ["-filter_complex", ";".join(chains), "-map", "[gout]", "-loop", "0"]
    else:
        argv += ["-filter_complex", ";".join(chains)]
        if want_video:
            argv += ["-map", "[vout]"]
            for k, vals in _CRF.items():
                vargs = [a.replace("{" + k + "}", str(vals[q])) for a in vargs]
            argv += vargs
        argv += ["-map", "[aout]"] + aargs
    if want_video:
        argv += ["-r", str(FPS)]
    argv += ["-progress", "pipe:1", "-nostats", out_path]
    return argv, dur


def build_loudness_command(project, start=None, end=None):
    """Mede a mixagem final (EBU R128) sem gerar arquivo: ffmpeg … ebur128 -f null -."""
    inputs, chains, vcur, acur, total = _graph(project, 320, 180, project.fps, False)
    _post(project, chains, None, acur, total, start, end)
    chains.append("[aout]ebur128=peak=true[al]")
    return ([ffmpeg_bin(), "-hide_banner", "-nostdin", "-nostats"] + inputs +
            ["-filter_complex", ";".join(chains), "-map", "[al]", "-f", "null", "-"])


def _export_project(project, spec):
    """Cópia do projeto com as escolhas da exportação (enquadramento, loudness, amostragem)."""
    if not any(k in spec for k in ("fit", "loudness", "sr", "solo")):
        return project
    from .model import subproject
    import copy
    p = subproject(project, 0.0, project.duration())
    p.tracks = copy.deepcopy(project.tracks)
    p.loudness = project.loudness
    p.range_in, p.range_out = project.range_in, project.range_out
    if spec.get("fit"):
        p.fit_mode = spec["fit"]
    if "loudness" in spec:
        p.loudness = spec["loudness"]
    if spec.get("sr"):
        p.sample_rate = int(spec["sr"])
    if spec.get("solo"):
        for n in p.track_names():
            p.track(n)["solo"] = (n == spec["solo"])
            p.track(n)["mute"] = False if n == spec["solo"] else p.track(n).get("mute", False)
    return p


def _out_size(project, spec):
    W, H = spec.get("size") or (None, None)
    W = W or project.width
    if not H:
        H = W * project.height / float(project.width) if spec.get("size") else project.height
    return int(W) // 2 * 2, int(H) // 2 * 2


def build_export_command(project, out_path, spec, title_png=None):
    """Comando de exportação a partir das escolhas do diálogo (veja formats.py).

    spec: kind = video | audio | image | sequence | contact; vfmt, ext, quality, mbps, speed,
    profile, size, fps, fit, acodec, abr, sr, channels, loudness, start, end, cols, rows, ifmt."""
    from . import formats as F
    kind = spec.get("kind", "video")
    p = _export_project(project, spec)
    W, H = _out_size(p, spec)
    FPS = float(spec.get("fps") or p.fps)
    start, end = spec.get("start"), spec.get("end")
    argv = [ffmpeg_bin(), "-y", "-hide_banner", "-nostdin"]
    sr = int(spec.get("sr") or p.sample_rate or 48000)
    ch = int(spec.get("channels") or 2)

    def audio_out(codec, abr, ext=None):
        a = F.AUDIO_CODECS[codec][3](int(abr or F.AUDIO_CODECS[codec][2] or 192))
        r = sr
        if ext == "mxf" or codec in ("ac3", "mp2") and r not in (32000, 44100, 48000):
            r = 48000
        if codec == "opus" and r not in (8000, 12000, 16000, 24000, 48000):
            r = 48000
        return ["-map", "[aout]"] + a + ["-ar", str(r), "-ac", str(ch)]

    if kind == "audio":
        afid = spec.get("afmt", "mp3")
        af = next((f for f in F.AUDIO_FORMATS if f[0] == afid), F.AUDIO_FORMATS[0])
        codec = spec.get("acodec") if spec.get("acodec") in af[3] else af[3][0]
        inputs, chains, vcur, acur, total = _graph(p, 320, 180, FPS, False, title_png)
        dur = _post(p, chains, None, acur, total, start, end)
        argv += inputs + ["-filter_complex", ";".join(chains)] + audio_out(codec, spec.get("abr"))
        argv += ["-progress", "pipe:1", "-nostats", out_path]
        return argv, dur

    if kind in ("sequence", "contact"):
        inputs, chains, vcur, acur, total = _graph(p, W, H, FPS, True, title_png)
        dur = _post(p, chains, vcur, acur, total, start, end)
        f = F.iformat(spec.get("ifmt", "png"))
        chains.append("[aout]anullsink")
        if kind == "contact":
            cols, rows = int(spec.get("cols", 4)), int(spec.get("rows", 4))
            n = cols * rows
            tw = max(64, int(spec.get("tile_w", 480)) // 2 * 2)
            th = int(tw * H / W) // 2 * 2
            lab = ""
            from .media import ffmpeg_has_filter
            if ffmpeg_has_filter("drawtext"):
                lab = (",drawtext=text='%{pts\\:hms}':x=6:y=h-th-6:fontsize="
                       f"{max(10, th // 12)}:fontcolor=white:box=1:boxcolor=black@0.6:boxborderw=4")
            chains[-3] = chains[-3].replace(
                "[vout]", f",fps={n / max(dur, 0.04):.6f}:start_time=0,scale={tw}:{th}{lab},"
                          f"tile={cols}x{rows}:padding=6:margin=6:color=0x202020[vout]")
            argv += inputs + ["-filter_complex", ";".join(chains), "-map", "[vout]"] + f[4] + \
                ["-frames:v", "1", "-update", "1", "-progress", "pipe:1", "-nostats", out_path]
            return argv, dur
        argv += inputs + ["-filter_complex", ";".join(chains), "-map", "[vout]"] + f[4] + \
            ["-r", f"{FPS:g}", "-f", "image2", "-start_number", "1",
             "-progress", "pipe:1", "-nostats", out_path]
        return argv, dur

    # vídeo
    vfid = spec.get("vfmt", "h264")
    vf = F.vformat(vfid)
    ext = spec.get("ext") or vf[4][0]
    if vfid == "dnxhr" and (W < 256 or H < 120):
        raise RenderError("O DNxHR exige no mínimo 256×120 pixels. Escolha um tamanho maior.")
    if vfid == "gif":
        FPS = min(FPS, float(spec.get("fps") or 15))
        if W > 960 and not spec.get("size"):
            H = int(H * 960 / W) // 2 * 2
            W = 960
    inputs, chains, vcur, acur, total = _graph(p, W, H, FPS, True, title_png)
    dur = _post(p, chains, vcur, acur, total, start, end)
    hwk = vfid.split("_")[-1] if "_" in vfid else ""
    if hwk == "vaapi":
        argv += ["-vaapi_device", F.VAAPI_DEVICE]
        chains[-2] = chains[-2].replace("[vout]", ",format=nv12,hwupload[vout]")
    argv += inputs
    if vfid == "gif":
        dith = {"max": "sierra2_4a", "high": "sierra2_4a", "medium": "bayer:bayer_scale=4",
                "low": "bayer:bayer_scale=2"}.get(spec.get("quality", "high"), "bayer:bayer_scale=4")
        chains.append("[vout]split[g1][g2];[g1]palettegen=stats_mode=diff[pal];"
                      f"[g2][pal]paletteuse=dither={dith}[gout];[aout]anullsink")
        argv += ["-filter_complex", ";".join(chains), "-map", "[gout]", "-loop", "0"]
    else:
        auto = F.estimate_mbps("h264", spec.get("quality", "medium"), W, H, FPS)
        vargs = F.video_args(vfid, dict(quality=spec.get("quality", "medium"), mbps=float(spec.get("mbps", 8.0)),
                                        speed=spec.get("speed", "medium"), ext=ext, profile=spec.get("profile"),
                                        auto_mbps=max(1.0, round(auto * 1.5, 1))))
        argv += ["-filter_complex", ";".join(chains)]
        if vf[2] == "Animação (sem som)":
            chains.append("[aout]anullsink")
            argv[-1] = ";".join(chains)
            argv += ["-map", "[vout]"] + vargs
        else:
            argv += ["-map", "[vout]"] + vargs + ["-r", f"{FPS:g}"]
            okc = F.CONTAINERS.get(ext, ("", [], []))[1]
            codec = spec.get("acodec") if spec.get("acodec") in okc else (okc[0] if okc else "aac")
            argv += audio_out(codec, spec.get("abr"), ext)
            argv += F.CONTAINERS.get(ext, ("", [], []))[2]
            if ext == "mpg":
                argv += ["-f", "dvd"]
    argv += ["-progress", "pipe:1", "-nostats", out_path]
    return argv, dur


def build_frame_command(project, t, out_path, width=None, height=None, title_png=None, codec_args=None):
    """Exporta o quadro composto no tempo t como imagem (PNG/JPG)."""
    W = int(width or project.width) // 2 * 2
    H = int(height or project.height) // 2 * 2
    FPS = project.fps
    inputs, chains, vcur, acur, total = _graph(project, W, H, FPS, True, title_png)
    t = max(0.0, min(t, total - 1.0 / float(FPS)))
    _post(project, chains, vcur, acur, total, t, min(total, t + 2.0 / float(FPS)))
    chains.append("[aout]anullsink")
    argv = ([ffmpeg_bin(), "-y", "-hide_banner", "-nostdin"] + inputs +
            ["-filter_complex", ";".join(chains), "-map", "[vout]"] + list(codec_args or []) + ["-frames:v", "1", "-update", "1", out_path])
    return argv


_TIME_RE = re.compile(r"out_time_(?:us|ms)=(\d+)")


def parse_progress(line, total):
    """Converte uma linha de -progress em fração 0..1 (ou None)."""
    m = _TIME_RE.search(line)
    if not m or total <= 0:
        return None
    return min(1.0, int(m.group(1)) / 1e6 / total)
