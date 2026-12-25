"""Testes da v0.6: compatibilidade de mídia, formatos de tela, efeitos, transições,
áudio (mixer e loudness), reprodução e exportação em todos os formatos. Requer ffmpeg."""
import json
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from directeur import media, model, render, effects as fx, formats as F   # noqa: E402
from directeur.timeline import parse_tc                                   # noqa: E402


def ff(*a):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *a], check=True)


def probe(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                        "stream=codec_name,codec_type,width,height,sample_rate,channels:format=duration",
                        "-of", "json", path], capture_output=True, text=True)
    return json.loads(r.stdout or "{}")


def run(argv):
    r = subprocess.run(argv, capture_output=True, text=True, timeout=900)
    assert r.returncode == 0, r.stderr[-1500:]
    return r


def main():
    d = tempfile.mkdtemp(prefix="directeur-test-")
    j = lambda n: os.path.join(d, n)   # noqa: E731
    # ---- mídias "difíceis"
    ff("-f", "lavfi", "-i", "testsrc2=s=320x240:r=30:d=2", "-f", "lavfi", "-i", "sine=f=440:d=2",
       "-pix_fmt", "yuv420p", "-shortest", j("a.mp4"))
    ff("-f", "lavfi", "-i", "smptebars=s=320x240:r=25:d=2", "-pix_fmt", "yuv420p", j("b.mp4"))
    ff("-display_rotation:v:0", "90", "-i", j("a.mp4"), "-c", "copy", j("rot.mp4"))
    ff("-f", "lavfi", "-i", "testsrc=s=360x240:r=25:d=2", "-vf", "setsar=32/27", "-pix_fmt", "yuv420p", j("anam.mp4"))
    ff("-f", "lavfi", "-i", "testsrc2=s=320x240:r=25:d=2", "-flags", "+ilme+ildct", "-x264opts", "tff=1",
       "-pix_fmt", "yuv420p", j("inter.mp4"))
    ff("-f", "lavfi", "-i", "smptehdbars=s=320x180:r=25:d=2", "-c:v", "libx265", "-x265-params", "log-level=error",
       "-pix_fmt", "yuv420p10le", "-color_primaries", "bt2020", "-color_trc", "smpte2084",
       "-colorspace", "bt2020nc", j("hdr.mp4"))
    ff("-f", "lavfi", "-i", "sine=f=300:d=2", "-f", "lavfi", "-i", "sine=f=900:d=2", "-f", "lavfi",
       "-i", "testsrc2=s=160x120:r=25:d=2", "-filter_complex", "[0][1]join=inputs=2:channel_layout=stereo[st]",
       "-map", "2:v", "-map", "[st]", "-map", "0:a", "-c:v", "libx264", "-c:a", "aac", j("multi.mkv"))
    ff("-f", "lavfi", "-i", "mandelbrot=s=120x120:r=10", "-t", "1", j("anim.gif"))
    os.makedirs(j("seq"))
    ff("-f", "lavfi", "-i", "testsrc=s=160x120:r=10:d=1.2", j("seq/q_%04d.png"))
    with open(j("logo.svg"), "w") as f:
        f.write('<svg xmlns="http://www.w3.org/2000/svg" width="100" height="60"><rect width="100" height="60" '
                'fill="#3B47C4"/></svg>')
    ff("-f", "lavfi", "-i", "sine=f=220:d=3", j("m.wav"))

    m_rot = media.probe(j("rot.mp4"))
    assert (m_rot.width, m_rot.height, m_rot.rotation) == (240, 320, 90), (m_rot.width, m_rot.height)
    m_an = media.probe(j("anam.mp4"))
    assert abs(m_an.sar - 32 / 27) < 1e-3
    assert media.probe(j("inter.mp4")).interlaced
    assert media.probe(j("hdr.mp4")).hdr == "pq"
    m_multi = media.probe(j("multi.mkv"))
    assert m_multi.audio_streams == 2 and m_multi.channels == 2
    assert media.probe(j("anim.gif")).kind == "video"
    m_svg = media.probe(j("logo.svg"))
    assert m_svg.kind == "image" and m_svg.name == "logo.svg"   # SVG direto (librsvg) ou convertido p/ PNG
    flat, seqs = media.expand_paths([d])
    assert len(seqs) == 1 and not any("q_0" in x for x in flat), (flat, seqs)
    m_seq = media.probe_sequence(seqs[0], 10)
    assert m_seq.seq_count == 12 and abs(m_seq.duration - 1.2) < 1e-6 and "[0001–0012]" in m_seq.name
    assert media.needs_compat(m_seq) and media.make_thumbnail(m_seq)
    # reconectar
    moved = j("moved")
    os.makedirs(moved)
    os.rename(j("b.mp4"), os.path.join(moved, "b.mp4"))
    m_b = media.probe(os.path.join(moved, "b.mp4"))
    m_b.path = j("b.mp4")
    assert not media.media_exists(m_b)
    found = media.relink([m_b], d)
    assert found and found[0][1].endswith("moved/b.mp4")
    media.relink_apply(m_b, found[0][1])
    assert media.media_exists(m_b)
    lu = media.measure_loudness(media.probe(j("m.wav")))
    assert lu and -30 < lu[0] < -5, lu

    # ---- projeto vertical com tudo junto
    p = model.Project()
    p.width, p.height, p.fit_mode, p.sample_rate = 360, 640, "blur", 44100
    items = [media.probe(j("a.mp4")), m_rot, m_an, media.probe(j("inter.mp4")), media.probe(j("hdr.mp4")),
             m_multi, media.probe(j("anim.gif")), m_svg, m_seq, m_b]
    for m in items:
        p.media[m.id] = m
    fits = ["", "fill", "fit", "stretch", "blur"]
    for k, m in enumerate(items):
        c = model.make_clip_for_media(m)
        c.src_out = min(c.src_out, 1.0)
        c.fit = fits[k % len(fits)]
        if m is m_multi:
            c.audio_stream, c.channels = 1, "right"
        if k == 0:
            c.speed, c.slowmo, c.fade_in, c.fade_out = 0.5, "blend", 0.2, 0.2
        p.storyline.append(c)
    mm = media.probe(j("m.wav"))
    p.media[mm.id] = mm
    ac = model.make_clip_for_media(mm)
    ac.lane = 0
    p.audio.append(ac)
    p.track("A1")["gain"], p.track("A1")["pan"] = -6.0, -0.5
    p.master_gain, p.loudness = -1.0, -16.0
    p.titles.append(model.Title(start=0.1, duration=2, text="Créditos\nlinha", animation="roll"))
    p.titles.append(model.Title(start=2.5, duration=1.5, text="Entra", animation="slide_left"))
    out = j("vertical.mp4")
    argv, total = render.build_command(p, out, width=180, height=320)
    run(argv)
    info = probe(out)
    v = [s for s in info["streams"] if s["codec_type"] == "video"][0]
    a = [s for s in info["streams"] if s["codec_type"] == "audio"][0]
    assert (v["width"], v["height"]) == (180, 320) and a["sample_rate"] == "44100"
    assert abs(float(info["format"]["duration"]) - total) < 0.2
    # projeto salvo e reaberto mantém tudo
    path = j("p.directeur")
    p.save(path)
    q = model.Project()
    q.load(path)
    assert (q.fit_mode, q.sample_rate, q.loudness, q.master_gain) == ("blur", 44100, -16.0, -1.0)
    assert q.storyline[1].fit == "fill" and q.titles[0].animation == "roll"
    assert any(mx.seq_pattern for mx in q.media.values())
    # medição da mixagem
    r = subprocess.run(render.build_loudness_command(p), capture_output=True, text=True)
    assert media.parse_ebur128(r.stderr), r.stderr[-500:]

    # ---- efeitos, transições (todas), em projeto pequeno
    fx.mark_unavailable(media.ffmpeg_major(), media.ffmpeg_has_filter)
    A = media.probe(j("a.mp4"))
    B = m_b

    def small(eid=None, tid=None):
        s = model.Project()
        s.width, s.height = 160, 90
        s.media[A.id], s.media[B.id] = A, B
        c1 = model.make_clip_for_media(A)
        c1.src_out = 0.8
        if eid:
            c1.effects.append(fx.new_instance(eid))
        s.storyline.append(c1)
        if tid:
            c2 = model.make_clip_for_media(B)
            c2.src_out = 0.8
            c2.transition, c2.transition_type = 0.4, tid
            s.storyline.append(c2)
        return s
    n_fx = n_tr = 0
    for e in fx.list_effects():
        if e.source != "builtin" or e.broken or e.id in ("v.nlmeans",):
            continue
        argv, _t = render.build_command(small(eid=e.id), j("fx.mp4"), width=160, height=90)
        r = subprocess.run(argv, capture_output=True, text=True, timeout=300)
        assert r.returncode == 0, (e.id, r.stderr[-600:])
        n_fx += 1
    for g, items_ in fx.transitions(media.ffmpeg_major() or 99):
        for tid, _n in items_:
            argv, _t = render.build_command(small(tid=tid), j("tr.mp4"), width=160, height=90)
            r = subprocess.run(argv, capture_output=True, text=True, timeout=300)
            assert r.returncode == 0, (tid, r.stderr[-600:])
            n_tr += 1
    assert n_fx >= 135 and n_tr >= 60, (n_fx, n_tr)

    # ---- exportação: todos os formatos disponíveis
    s = small()
    n_exp = 0
    for g, its in F.video_formats(include_hw=True):
        for fid, _l in its:
            vf = F.vformat(fid)
            for ext in vf[4]:
                o = j(f"x_{fid}.{ext}")
                spec = dict(kind="video", vfmt=fid, ext=ext, quality="low", speed="fast",
                            profile=vf[6][0][0] if vf[6] else None)
                if fid == "dnxhr":
                    spec["size"] = (320, 180)
                argv, _t = render.build_export_command(s, o, spec)
                run(argv)
                assert os.path.getsize(o) > 500, o
                n_exp += 1
    for afid, _l, ext, codecs in F.audio_formats():
        for codec in codecs:
            o = j(f"x_{afid}_{codec}.{ext}")
            argv, _t = render.build_export_command(s, o, dict(kind="audio", afmt=afid, acodec=codec, sr=44100))
            run(argv)
            n_exp += 1
    for fid, _l, ext, _e, args in F.image_formats():
        run(render.build_frame_command(s, 0.3, j(f"i.{ext}"), codec_args=args))
        n_exp += 1
    argv, _t = render.build_export_command(s, j("seq_%04d.png"), dict(kind="sequence", ifmt="png"))
    run(argv)
    assert len([f for f in os.listdir(d) if f.startswith("seq_")]) >= 20
    argv, _t = render.build_export_command(s, j("contato.jpg"), dict(kind="contact", ifmt="jpg", cols=3, rows=2))
    run(argv)
    argv, _t = render.build_export_command(p, j("stem.wav"), dict(kind="audio", afmt="wav", solo="A1"))
    run(argv)
    assert not p.track("V1").get("solo"), "exportar stem não pode alterar o projeto"
    argv, _t = render.build_export_command(p, j("social.mp4"), dict(kind="video", vfmt="h264", size=(128, 128),
                                                                   fit="fill", quality="low", loudness=-14.0))
    run(argv)
    assert probe(j("social.mp4"))["streams"][0]["width"] == 128
    assert n_exp >= 50, n_exp

    # ---- LV2: URI com "http:" escapada e plugins mono rodando por canal
    from directeur import plugins
    assert plugins.lv2_filter("http://a/b", mono=False) == "lv2=p='http\\://a/b'"
    import shutil
    if shutil.which("lv2ls") and media.ffmpeg_has_filter("lv2"):
        uris = subprocess.run(["lv2ls"], capture_output=True, text=True).stdout.split()
        if uris:
            e = fx.Effect("lv2." + uris[0], "t", "Plugins LV2", "audio", [], lambda v: "", source="lv2")
            assert plugins._validate_lv2(e), uris[0]

    # ---- código de tempo digitado
    assert parse_tc("01:00:02:15", 30) == 3602.5
    assert abs(parse_tc("10204", 30) - 62.1333) < 1e-3
    assert parse_tc("+2s", 30, 10.0) == 12.0 and parse_tc("-15", 30, 10.0) == 9.5
    assert parse_tc("abc", 30) is None
    print(f"OK v0.6 — {n_fx} efeitos, {n_tr} transições, {n_exp} exportações; projeto vertical {total:.2f}s")
    print("pasta:", d)


if __name__ == "__main__":
    main()
