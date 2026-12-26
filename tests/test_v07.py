"""Testes da 0.7: recursos que vieram da linha 0.5.0 de 07/12.

- multicâmera: sincroniza ângulos pelo som, corta e troca de ângulo, som de um ângulo fixo;
- rastreamento de movimento: segue um quadrado que anda, desfoca e pixeliza a região, clipe que segue;
- máscara desenhada à mão (e invertida) numa sobreposição;
- curvas de cor.
Requer ffmpeg e numpy."""
import json
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from directeur import media, model, render, analysis   # noqa: E402


def ff(*a):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *a], check=True)


def run(argv):
    r = subprocess.run(argv, capture_output=True, text=True, timeout=900)
    assert r.returncode == 0, r.stderr[-1500:]


def frame_rgb(path, t, w=160, h=90):
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t}", "-i", path, "-frames:v", "1",
                        "-vf", f"scale={w}:{h}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                       capture_output=True, check=True)
    return r.stdout


def px(buf, x, y, w=160):
    i = (y * w + x) * 3
    return tuple(buf[i:i + 3])


def main():
    d = tempfile.mkdtemp(prefix="directeur-test-")
    j = lambda n: os.path.join(d, n)   # noqa: E731
    # ---- multicâmera: o mesmo "som" (cliques) gravado por duas câmeras, a B começou 1,5 s depois
    ff("-f", "lavfi", "-i", "aevalsrc='0.8*sin(2*PI*880*t)*lt(mod(t,0.7),0.05)+0.3*sin(2*PI*220*t)*lt(mod(t,1.3),0.1)':"
       "s=48000:d=12", j("som.wav"))
    ff("-f", "lavfi", "-i", "color=c=red:s=320x180:r=25:d=12", "-i", j("som.wav"),
       "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", j("camA.mp4"))
    ff("-f", "lavfi", "-i", "color=c=blue:s=320x180:r=25:d=10", "-ss", "1.5", "-i", j("som.wav"),
       "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", j("camB.mp4"))
    A, B = media.probe(j("camA.mp4")), media.probe(j("camB.mp4"))
    shifts, confs = analysis.sync_by_audio([A, B])
    assert abs(shifts[1] - 1.5) < 0.05 and confs[1] > 0.3, (shifts, confs)
    p = model.Project()
    p.width, p.height = 320, 180
    p.media[A.id], p.media[B.id] = A, B
    gid = model.make_multicam(p, [A.id, B.id], shifts, "Show", audio_angle=0)
    c = model.multicam_clip(p, gid, 0)
    c.src_out = 6.0
    p.storyline.append(c)
    assert model.cut_to_angle(p, 3.0, 1) is not None
    assert len(p.storyline) == 2 and p.storyline[1].mc_angle == 1 and p.storyline[1].media_id == B.id
    # tempo do grupo: B em 3,0 s do grupo = 1,5 s do arquivo B
    assert abs(p.storyline[1].src_in - 1.5) < 0.06, p.storyline[1].src_in
    am, a_in = model.clip_audio_source(p, p.storyline[1])
    assert am is A and abs(a_in - 3.0) < 0.06, (am.name, a_in)
    # com o som fixo no ângulo 2 (B, mais curta), o trecho da A depois que a B acabou usa o som da própria A
    p.multicam[gid]["audio_angle"] = 1
    tail = model.Clip(A.id, 11.0, 11.5, mc_group=gid, mc_angle=0)
    mid = model.Clip(A.id, 5.0, 5.5, mc_group=gid, mc_angle=0)
    assert model.clip_audio_source(p, tail)[0] is A and model.clip_audio_source(p, mid)[0] is B
    p.multicam[gid]["audio_angle"] = 0
    out = j("multicam.mp4")
    argv, total = render.build_command(p, out, width=160, height=90)
    run(argv)
    assert abs(total - 6.0) < 0.05
    r1, r2 = px(frame_rgb(out, 1.0), 80, 45), px(frame_rgb(out, 4.5), 80, 45)
    assert r1[0] > 180 and r1[2] < 80 and r2[2] > 180 and r2[0] < 80, (r1, r2)
    # salva e reabre o grupo
    p.save(j("mc.directeur"))
    q = model.Project()
    q.load(j("mc.directeur"))
    assert gid in q.multicam and q.storyline[1].mc_group == gid

    # ---- rastreamento: quadrado branco que anda da esquerda para a direita
    ff("-f", "lavfi", "-i", "color=c=0x303030:s=320x180:r=25:d=4", "-f", "lavfi", "-i",
       "color=c=white:s=40x40:r=25:d=4", "-filter_complex", "[0][1]overlay=x='20+t*60':y=70",
       "-c:v", "libx264", "-pix_fmt", "yuv420p", j("anda.mp4"))
    M = media.probe(j("anda.mp4"))
    pts = analysis.track_region(M, 0.0, 4.0, ((20 + 20) / 320, 90 / 180, 40 / 320, 40 / 180), M.width, M.height)
    assert len(pts) > 30
    x_end = model.track_at(type("C", (), {"track": pts})(), 3.5)[0]
    assert abs(x_end - (20 + 3.5 * 60 + 20) / 320) < 0.04, x_end
    p2 = model.Project()
    p2.width, p2.height = 320, 180
    p2.media[M.id] = M
    v = model.make_clip_for_media(M)
    v.track, v.track_w, v.track_h, v.track_fx, v.track_amount = pts, 40 / 320 * 1.6, 40 / 180 * 1.6, "pixelate", 1.0
    p2.storyline.append(v)
    out = j("pix.mp4")
    argv, _t = render.build_command(p2, out, width=320, height=180)
    run(argv)
    # dentro da região a borda nítida do quadrado some (pixelado), fora não muda nada
    sharp = frame_rgb(j("anda.mp4"), 2.0, 320, 180)
    pixd = frame_rgb(out, 2.0, 320, 180)
    cx = int(20 + 2.0 * 60 + 20)
    diff_in = sum(abs(a - b) for a, b in zip(sharp[(90 * 320 + cx - 25) * 3:(90 * 320 + cx + 25) * 3],
                                             pixd[(90 * 320 + cx - 25) * 3:(90 * 320 + cx + 25) * 3]))
    diff_out = sum(abs(a - b) for a, b in zip(sharp[(20 * 320) * 3:(20 * 320 + 100) * 3],
                                              pixd[(20 * 320) * 3:(20 * 320 + 100) * 3]))
    assert diff_in > 500 and diff_out < 300, (diff_in, diff_out)
    v.track_fx = "blur"
    argv, _t = render.build_command(p2, j("blur.mp4"), width=320, height=180)
    run(argv)
    # um título que segue o objeto (clipe de sobreposição com keyframes gerados)
    ff("-f", "lavfi", "-i", "color=c=yellow:s=64x64:d=1", "-frames:v", "1", j("selo.png"))
    S = media.probe(j("selo.png"))
    p2.media[S.id] = S
    o = model.make_clip_for_media(S)
    o.start, o.src_out, o.scale = 0.0, 4.0, 0.2
    p2.overlay.append(o)
    n = model.follow_track(p2, o, v)
    assert n >= 2 and o.keyframes[0]["x"] < o.keyframes[-1]["x"], o.keyframes

    # ---- máscara à mão numa sobreposição + curvas na V1
    p3 = model.Project()
    p3.width, p3.height = 320, 180
    ff("-f", "lavfi", "-i", "color=c=green:s=320x180:d=2", "-pix_fmt", "yuv420p", j("verde.mp4"))
    G = media.probe(j("verde.mp4"))
    p3.media[G.id], p3.media[M.id] = G, M
    base = model.make_clip_for_media(M)
    base.src_out = 2.0
    base.curves = {"master": [[0, 0], [0.5, 0.8], [1, 1]], "b": [[0, 0.2], [1, 1]]}
    assert base.has_curves() and base.has_effects()
    p3.storyline.append(base)
    ov = model.make_clip_for_media(G)
    ov.src_out, ov.start = 2.0, 0.0
    ov.mask = "path"
    ov.mask_points = [[0.05, 0.1], [0.45, 0.1], [0.45, 0.9], [0.05, 0.9]]
    p3.overlay.append(ov)
    out = j("mascara.mp4")
    argv, _t = render.build_command(p3, out, width=160, height=90)
    run(argv)
    fr = frame_rgb(out, 1.0)
    inside, outside = px(fr, 30, 45), px(fr, 130, 45)
    assert inside[1] > 100 and inside[0] < 60, inside
    assert outside[1] < 120 or outside[0] > 60, outside          # fundo com curvas, não verde puro
    ov.mask_invert = True
    argv, _t = render.build_command(p3, j("mascara-inv.mp4"), width=160, height=90)
    run(argv)
    fr = frame_rgb(j("mascara-inv.mp4"), 1.0)
    assert px(fr, 130, 45)[1] > 100 and px(fr, 30, 45)[1] < 120, (px(fr, 130, 45), px(fr, 30, 45))
    # curvas: o filtro entra e clareia os meios-tons
    plain = model.Project()
    plain.width, plain.height = 160, 90
    plain.media[M.id] = M
    b2 = model.make_clip_for_media(M)
    b2.src_out = 1.0
    plain.storyline.append(b2)
    argv, _t = render.build_command(plain, j("sem-curva.mp4"), width=160, height=90)
    run(argv)
    b2.curves = {"master": [[0, 0], [0.5, 0.8], [1, 1]]}
    argv, _t = render.build_command(plain, j("curva.mp4"), width=160, height=90)
    run(argv)
    assert px(frame_rgb(j("curva.mp4"), 0.5), 5, 5)[0] > px(frame_rgb(j("sem-curva.mp4"), 0.5), 5, 5)[0] + 15
    print("OK 0.7 — multicâmera (sincronia %.2f s), rastreamento (%d pontos), máscara à mão e curvas" %
          (shifts[1], len(pts)))


if __name__ == "__main__":
    main()
