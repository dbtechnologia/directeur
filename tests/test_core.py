"""Testes do núcleo (sem interface gráfica). Requer ffmpeg/ffprobe."""
import os, subprocess, sys, tempfile, json
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from directeur import media, model, render

def ff(*a):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *a], check=True)

def main():
    d = tempfile.mkdtemp(prefix="directeur-test-")
    a, b, mu, im = (os.path.join(d, n) for n in ("a.mp4", "b.mp4", "m.wav", "i.png"))
    ff("-f", "lavfi", "-i", "testsrc2=size=320x240:rate=30", "-f", "lavfi", "-i", "sine=f=440",
       "-t", "4", "-pix_fmt", "yuv420p", a)
    ff("-f", "lavfi", "-i", "smptebars=size=640x360:rate=25", "-t", "3", "-pix_fmt", "yuv420p", b)
    ff("-f", "lavfi", "-i", "sine=f=220", "-t", "6", mu)
    ff("-f", "lavfi", "-i", "color=c=blue:size=400x300", "-frames:v", "1", i := im)
    p = model.Project()
    for f in (a, b, mu, im):
        m = media.probe(f); p.media[m.id] = m
    ma, mb, mm, mi = p.media.values()
    assert (ma.kind, mb.kind, mm.kind, mi.kind) == ("video", "video", "audio", "image")
    for m in (ma, mb, mi):
        p.storyline.append(model.make_clip_for_media(m))
    assert abs(p.storyline_duration() - 12) < 1e-6
    assert model.blade(p, 2.0) == 1 and len(p.storyline) == 4
    p.storyline[2].transition = 0.8
    p.clamp_transitions()
    assert abs(p.storyline_duration() - 11.2) < 1e-6
    c = model.make_clip_for_media(mm); c.start = 9; c.fade_out = 1; p.audio.append(c)
    assert abs(p.duration() - 15) < 1e-6
    h = model.History(p); h.push(); p.storyline.pop(); assert h.undo() and len(p.storyline) == 4
    path = os.path.join(d, "p.directeur"); p.save(path)
    q = model.Project(); q.load(path); assert len(q.storyline) == 4 and len(q.audio) == 1
    out = os.path.join(d, "out.mp4")
    argv, total = render.build_command(p, out, width=320, height=180)
    subprocess.run(argv, check=True, capture_output=True)
    info = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_format", "-print_format",
                                      "json", out], capture_output=True).stdout)
    got = float(info["format"]["duration"])
    assert abs(got - total) < 0.15, (got, total)
    # v0.2: velocidade, cor, transições, títulos, marcadores, intervalo, quadro, áudio
    p.storyline[0].speed = 2.0
    p.storyline[0].saturation = 0.0
    p.storyline[1].transition = 0.5
    p.storyline[1].transition_type = "wipeleft"
    p.titles.append(model.Title(start=0.5, duration=2, text="Teste\nduas linhas", background="box"))
    model.toggle_marker(p, 1.0)
    assert p.markers == [1.0]
    a = model.detach_audio(p, p.storyline[0].id)
    assert a is not None and p.storyline[0].volume == 0.0
    q2 = model.Project(); p.save(path); q2.load(path)
    assert q2.titles[0].text == "Teste\nduas linhas" and q2.storyline[0].speed == 2.0
    for preset, ext in (("MP4 H.264 (compatível)", "mp4"), ("Só áudio — WAV", "wav"), ("GIF animado", "gif")):
        o = os.path.join(d, "v2." + ext)
        argv, tot = render.build_command(p, o, preset, width=320, height=180, start=0.5, end=3.5)
        r = subprocess.run(argv, capture_output=True, text=True)
        assert r.returncode == 0, r.stderr[-800:]
        got2 = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                     "-of", "csv=p=0", o], capture_output=True, text=True).stdout)
        assert abs(got2 - 3.0) < 0.15, (preset, got2)
    fr = os.path.join(d, "quadro.png")
    subprocess.run(render.build_frame_command(p, 1.0, fr, 320, 180), check=True, capture_output=True)
    assert os.path.getsize(fr) > 1000
    assert render.atempo_chain(4.0).count("atempo") == 2
    # v0.3: V2 com chroma key e movimento, efeitos, áudio, ducking, inverter, SRT
    from directeur import srt
    g = os.path.join(d, "g.mp4")
    ff("-f", "lavfi", "-i", "color=c=0x00ff00:size=320x180:rate=25,drawbox=x=100:y=40:w=80:h=80:color=red:t=fill",
       "-t", "2", "-pix_fmt", "yuv420p", g)
    mg = media.probe(g); p.media[mg.id] = mg
    ov = model.make_clip_for_media(mg); ov.start = 0.5; ov.scale = 0.4; ov.chroma = "#00ff00"
    ov.animate = True; ov.x2 = -0.5; ov.opacity = 0.8; ov.fade_in = 0.3
    p.overlay.append(ov)
    c0 = p.storyline[0]
    c0.reverse = c0.stabilize = c0.vignette = c0.a_voice = c0.a_normalize = True
    c0.temperature, c0.hue, c0.sharpen = 0.5, 30, 0.8
    p.storyline[-1].animate = True; p.storyline[-1].scale2 = 1.5
    p.ducking = True
    o = os.path.join(d, "v3.mp4")
    argv, tot = render.build_command(p, o, width=320, height=180)
    r = subprocess.run(argv, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-1500:]
    got3 = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                 "-of", "csv=p=0", o], capture_output=True, text=True).stdout)
    assert abs(got3 - tot) < 0.15, (got3, tot)
    # v0.4: keyframes, volume animado, rodas de cor, máscara, trechos da prévia
    ov.keyframes = [dict(t=0, x=0.5, y=-0.5, scale=0.3), dict(t=1, x=0, y=0, scale=0.6),
                    dict(t=2, x=-0.5, y=0.5, scale=0.3)]
    ov.mask = "ellipse"
    c0.vol_keys = [dict(t=0, v=0.0), dict(t=1, v=1.0)]
    c0.wheel_mids = [0.3, 0.0, -0.3]
    assert abs(model.interp(ov.keyframes, "x", 0.5, "linear") - 0.25) < 1e-9
    o4 = os.path.join(d, "v4.mp4")
    argv, tot4 = render.build_command(p, o4, width=320, height=180)
    r = subprocess.run(argv, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-1500:]
    segs = model.segment_bounds(p)
    assert abs(segs[0][0]) < 1e-9 and abs(segs[-1][1] - p.duration()) < 1e-6
    soma = 0.0
    for k, (a_, b_) in enumerate(segs):
        sub = model.subproject(p, a_, b_)
        assert abs(sub.duration() - (b_ - a_)) < 1e-6, (a_, b_, sub.duration())
        so = os.path.join(d, f"seg{k}.mp4")
        argv, _ = render.build_command(sub, so, "__preview__", width=320, height=180)
        r = subprocess.run(argv, capture_output=True, text=True)
        assert r.returncode == 0, r.stderr[-1500:]
        soma += float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                      "-of", "csv=p=0", so], capture_output=True, text=True).stdout)
    assert abs(soma - tot4) < 0.1 * len(segs), (soma, tot4)
    # v0.5: trilhas dinâmicas, pilha de efeitos, plugins, mudo/solo, assistentes
    from directeur import effects as fxm, plugins as plg, assistants as asst
    plg.load_all()
    p.video_tracks, p.audio_tracks = 2, 3
    o2 = model.make_clip_for_media(mi); o2.lane = 1; o2.start = 0.2; o2.scale = 0.3
    p.overlay.append(o2)
    p.storyline[1].effects = [fxm.new_instance("v.vhs"), fxm.new_instance("v.sharpen")]
    c0.effects = [fxm.new_instance("a.eq3", {"low": 4}), fxm.new_instance("a.reverb")]
    f0 = [e for e in fxm.list_effects("video") if e.source == "frei0r"]
    la = [e for e in fxm.list_effects("audio") if e.source == "ladspa"]
    if f0:
        p.storyline[-1].effects.append(fxm.new_instance(f0[0].id))
    if la:
        p.storyline[1].effects.append(fxm.new_instance(la[0].id))
    p.track("A1")["mute"] = True
    assert p.audible("A2") and not p.audible("A1")
    p.track("A2")["solo"] = True
    assert not p.audible("A3") and p.audible("A2")
    p.track("A2")["solo"] = False
    o5 = os.path.join(d, "v5.mp4")
    argv, tot5 = render.build_command(p, o5, width=320, height=180)
    r = subprocess.run(argv, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-1500:]
    assert p.remove_track("A3") and p.audio_tracks == 2
    q5 = model.Project(); p.save(path); q5.load(path)
    assert q5.video_tracks == 2 and q5.tracks["A1"]["mute"] and len(q5.storyline[1].effects) >= 2
    # cenas: b.mp4 (barras fixas) depois de a.mp4 (padrão móvel) concatenados
    cat = os.path.join(d, "cat.mp4")
    ff("-i", os.path.join(d, "a.mp4"), "-i", os.path.join(d, "b.mp4"), "-filter_complex", "[0:v]scale=320:240,setsar=1,fps=25[x];[1:v]scale=320:240,setsar=1,fps=25[y];[x][y]concat=n=2:v=1:a=0",
       "-an", cat)
    sc = asst.detect_scenes(cat)
    assert any(3.5 < t < 4.5 for t in sc), sc
    sil = os.path.join(d, "sil.wav")
    ff("-f", "lavfi", "-i", "sine=f=300:d=1", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono:d=2",
       "-f", "lavfi", "-i", "sine=f=300:d=1", "-filter_complex", "[0][1][2]concat=n=3:v=0:a=1", sil)
    ss = asst.detect_silences(sil)
    assert ss and abs(ss[0][0] - 1.0) < 0.2 and abs(ss[0][1] - 3.0) < 0.2, ss
    e = srt.parse("1\n00:00:01,000 --> 00:00:02,500\nOi\n")
    assert e == [(1.0, 2.5, "Oi")]
    assert "00:00:01,000 --> 00:00:02,500" in srt.from_titles(srt.to_titles(e))
    print(f"OK — exportado {got:.2f}s (esperado {total:.2f}s) em {out}")

if __name__ == "__main__":
    main()
