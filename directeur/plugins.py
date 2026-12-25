"""Plugins livres instalados no sistema: frei0r (vídeo), LADSPA e LV2 (áudio).

A leitura dos metadados roda num processo separado (um plugin defeituoso não derruba o
Directeur) e o resultado fica em cache, revalidado quando os arquivos mudam. Cada plugin vira
um Effect do catálogo, com parâmetros declarados; a interface é gerada pelo Directeur."""
import glob
import hashlib
import json
import os
import shutil
import subprocess
import sys

from . import effects as fx
from .media import cache_dir, ffmpeg_has_filter, system_cache

FREI0R_DIRS = ["~/.frei0r-1/lib", "/usr/local/lib/frei0r-1", "/usr/lib/frei0r-1",
               "/usr/lib/x86_64-linux-gnu/frei0r-1", "/usr/lib/i386-linux-gnu/frei0r-1",
               "/usr/lib64/frei0r-1"]
LADSPA_DIRS = ["~/.ladspa", "~/.ladspa/lib", "/usr/local/lib/ladspa", "/usr/lib/ladspa",
               "/usr/lib/x86_64-linux-gnu/ladspa", "/usr/lib64/ladspa"]

STATUS = {"frei0r": 0, "ladspa": 0, "lv2": 0, "errors": []}


def _dirs(lst, env):
    out = [os.path.expanduser(d) for d in os.environ.get(env, "").split(":") if d]
    out += [os.path.expanduser(d) for d in lst]
    return [d for d in dict.fromkeys(out) if os.path.isdir(d)]


def frei0r_dirs():
    return _dirs(FREI0R_DIRS, "FREI0R_PATH")


def ladspa_dirs():
    return _dirs(LADSPA_DIRS, "LADSPA_PATH")


def export_paths():
    """O FFmpeg procura plugins nestas variáveis; garante que achará os mesmos que nós."""
    if frei0r_dirs():
        os.environ["FREI0R_PATH"] = ":".join(frei0r_dirs())
    if ladspa_dirs():
        os.environ["LADSPA_PATH"] = ":".join(ladspa_dirs())


# ------------------------------------------------------------------ varredura (subprocesso)
_SCANNER = r'''
import ctypes, json, sys, os
out = {"frei0r": [], "ladspa": []}
class F0rInfo(ctypes.Structure):
    _fields_ = [("name", ctypes.c_char_p), ("author", ctypes.c_char_p), ("plugin_type", ctypes.c_int),
                ("color_model", ctypes.c_int), ("frei0r_version", ctypes.c_int),
                ("major_version", ctypes.c_int), ("minor_version", ctypes.c_int),
                ("num_params", ctypes.c_int), ("explanation", ctypes.c_char_p)]
class F0rParam(ctypes.Structure):
    _fields_ = [("name", ctypes.c_char_p), ("type", ctypes.c_int), ("explanation", ctypes.c_char_p)]
class Color(ctypes.Structure):
    _fields_ = [("r", ctypes.c_float), ("g", ctypes.c_float), ("b", ctypes.c_float)]
class Pos(ctypes.Structure):
    _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double)]
def s(b):
    return b.decode("utf-8", "replace") if b else ""
for path in sys.argv[2].split("\n") if sys.argv[1] == "frei0r" else []:
    try:
        lib = ctypes.CDLL(path)
        lib.f0r_init()
        info = F0rInfo()
        lib.f0r_get_plugin_info(ctypes.byref(info))
        if info.plugin_type != 0:
            continue
        lib.f0r_construct.restype = ctypes.c_void_p
        inst = lib.f0r_construct(ctypes.c_uint(64), ctypes.c_uint(64))
        params = []
        for i in range(info.num_params):
            pi = F0rParam()
            lib.f0r_get_param_info(ctypes.byref(pi), i)
            d = None
            if inst:
                try:
                    if pi.type in (0, 1):
                        v = ctypes.c_double(0); lib.f0r_get_param_value(ctypes.c_void_p(inst), ctypes.byref(v), i); d = v.value
                    elif pi.type == 2:
                        v = Color(); lib.f0r_get_param_value(ctypes.c_void_p(inst), ctypes.byref(v), i); d = [v.r, v.g, v.b]
                    elif pi.type == 3:
                        v = Pos(); lib.f0r_get_param_value(ctypes.c_void_p(inst), ctypes.byref(v), i); d = [v.x, v.y]
                except Exception:
                    d = None
            params.append({"name": s(pi.name), "type": pi.type, "desc": s(pi.explanation), "default": d})
        if inst:
            lib.f0r_destruct.argtypes = [ctypes.c_void_p]
            lib.f0r_destruct(ctypes.c_void_p(inst))
        out["frei0r"].append({"file": os.path.basename(path)[:-3], "name": s(info.name),
                              "author": s(info.author), "desc": s(info.explanation), "params": params})
    except Exception as ex:
        pass

class Hint(ctypes.Structure):
    _fields_ = [("HintDescriptor", ctypes.c_int), ("LowerBound", ctypes.c_float), ("UpperBound", ctypes.c_float)]
class Desc(ctypes.Structure):
    _fields_ = [("UniqueID", ctypes.c_ulong), ("Label", ctypes.c_char_p), ("Properties", ctypes.c_int),
                ("Name", ctypes.c_char_p), ("Maker", ctypes.c_char_p), ("Copyright", ctypes.c_char_p),
                ("PortCount", ctypes.c_ulong), ("PortDescriptors", ctypes.POINTER(ctypes.c_int)),
                ("PortNames", ctypes.POINTER(ctypes.c_char_p)), ("PortRangeHints", ctypes.POINTER(Hint))]
for path in sys.argv[2].split("\n") if sys.argv[1] == "ladspa" else []:
    try:
        lib = ctypes.CDLL(path)
        fn = lib.ladspa_descriptor
        fn.restype = ctypes.POINTER(Desc)
        fn.argtypes = [ctypes.c_ulong]
        i = 0
        while i < 512:
            dp = fn(i)
            if not dp:
                break
            d = dp.contents
            ain = aout = 0
            ctrls = []
            for k in range(d.PortCount):
                pd = d.PortDescriptors[k]
                if pd & 0x8:
                    if pd & 0x1: ain += 1
                    if pd & 0x2: aout += 1
                elif pd & 0x4 and pd & 0x1:
                    h = d.PortRangeHints[k]
                    ctrls.append({"name": s(d.PortNames[k]), "hint": h.HintDescriptor,
                                  "lo": h.LowerBound, "hi": h.UpperBound})
            if 1 <= ain <= 2 and 1 <= aout <= 2:
                out["ladspa"].append({"file": os.path.basename(path)[:-3], "label": s(d.Label),
                                      "name": s(d.Name), "maker": s(d.Maker), "ctrls": ctrls,
                                      "ins": ain, "outs": aout})
            i += 1
    except Exception:
        pass
print(json.dumps(out))
'''


def _scan(kind, files):
    if not files:
        return []
    try:
        r = subprocess.run([sys.executable, "-I", "-c", _SCANNER, kind, "\n".join(files)],
                           capture_output=True, text=True, timeout=180)
        return json.loads(r.stdout or "{}").get(kind, [])
    except Exception as ex:
        STATUS["errors"].append(f"{kind}: {ex}")
        return []


def _files(dirs):
    return sorted({f for d in dirs for f in glob.glob(os.path.join(d, "*.so"))})


def _stamp(files):
    h = hashlib.sha1()
    for f in files:
        try:
            h.update(f"{f}:{os.path.getmtime(f)}".encode())
        except OSError:
            pass
    return h.hexdigest()


def _cached(kind, files):
    path = os.path.join(cache_dir(), f"plugins-{kind}.json")
    st = _stamp(files)
    try:
        with open(path) as f:
            d = json.load(f)
        if d.get("stamp") == st:
            return d["items"]
    except Exception:
        pass
    try:   # pouOS: resultado pré-calculado com o sistema (mesmos arquivos e datas)
        with open(system_cache(f"plugins-{kind}.json")) as f:
            d = json.load(f)
        if d.get("stamp") == st:
            try:
                with open(path, "w") as f:
                    json.dump(d, f)
            except OSError:
                pass
            return d["items"]
    except Exception:
        pass
    items = _scan(kind, files)
    try:
        with open(path, "w") as f:
            json.dump({"stamp": st, "items": items}, f)
    except OSError:
        pass
    return items


# ------------------------------------------------------------------ registro no catálogo
def _f0r_effect(p):
    params, kinds = [], []
    for i, q in enumerate(p["params"]):
        key = f"p{i}"
        label = q["name"] or key
        d = q.get("default")
        t = q["type"]
        if t == 0:
            params.append(fx.Param(key, label, "bool", bool(d and d >= 0.5)))
        elif t == 1:
            dv = float(d) if isinstance(d, (int, float)) else 0.5
            params.append(fx.Param(key, label, "float", dv, min(0.0, dv), max(1.0, dv)))
        elif t == 2:
            col = d if isinstance(d, list) and len(d) == 3 else [1, 1, 1]
            params.append(fx.Param(key, label, "color", "#%02x%02x%02x" % tuple(int(max(0, min(1, c)) * 255) for c in col)))
        elif t == 3:
            pos = d if isinstance(d, list) and len(d) == 2 else [0.5, 0.5]
            params.append(fx.Param(key + "x", label + " (x)", "float", float(pos[0]), 0, 1))
            params.append(fx.Param(key + "y", label + " (y)", "float", float(pos[1]), 0, 1))
        else:
            kinds.append(None)
            continue
        kinds.append(t)

    plist = [(f"p{i}", q["type"]) for i, q in enumerate(p["params"]) if q["type"] in (0, 1, 2, 3)]

    def build(v, plist=plist, name=p["file"]):
        vals = []
        for key, t in plist:
            if t == 0:
                vals.append("y" if v.get(key) else "n")
            elif t == 1:
                vals.append(f"{float(v.get(key, 0)):.5f}")
            elif t == 2:
                c = str(v.get(key, "#ffffff")).lstrip("#")
                r, g, b = (int(c[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
                vals.append(f"{r:.4f}/{g:.4f}/{b:.4f}")
            elif t == 3:
                vals.append(f"{float(v.get(key + 'x', 0.5)):.4f}/{float(v.get(key + 'y', 0.5)):.4f}")
        return f"frei0r=filter_name={name}" + (":filter_params=" + "|".join(vals) if vals else "")

    name = p["name"] or p["file"]
    return fx.Effect("f0r." + p["file"], name, "Plugins frei0r", "video", params, build,
                     desc=p.get("desc", ""), source="frei0r", filter_name="frei0r")


def _ladspa_default(c, sr=48000):
    h, lo, hi = c["hint"], c["lo"], c["hi"]
    if h & 0x8:          # proporcional à taxa de amostragem
        lo, hi = lo * sr, hi * sr
    if not h & 0x1:
        lo = min(0.0, hi) if h & 0x2 else 0.0
    if not h & 0x2:
        hi = max(lo + 1.0, 1.0)
    log = bool(h & 0x10) and lo > 0
    dm = h & 0x3C0

    def mix(a):
        if log:
            import math
            return math.exp(math.log(lo) * (1 - a) + math.log(hi) * a)
        return lo * (1 - a) + hi * a
    d = {0x40: lo, 0x80: mix(0.25), 0xC0: mix(0.5), 0x100: mix(0.75), 0x140: hi,
         0x200: 0.0, 0x240: 1.0, 0x280: 100.0, 0x2C0: 440.0}.get(dm, mix(0.5) if (h & 0x3) == 0x3 else lo)
    return lo, hi, d


def _ladspa_effect(p):
    params = []
    used = []
    for i, c in enumerate(p["ctrls"]):
        if c["hint"] & 0x8:
            # controles proporcionais à taxa de amostragem: o FFmpeg valida a faixa sem
            # converter, então ficam no valor padrão do plugin
            continue
        used.append(i)
        lo, hi, d = _ladspa_default(c)
        key = f"c{i}"
        if c["hint"] & 0x4:
            params.append(fx.Param(key, c["name"], "bool", d >= 0.5))
        elif c["hint"] & 0x20:
            params.append(fx.Param(key, c["name"], "int", int(round(d)), int(lo), int(max(lo + 1, hi))))
        else:
            params.append(fx.Param(key, c["name"], "float", float(d), float(lo), float(max(lo + 1e-6, hi))))
    def build(v, used=tuple(used), f=p["file"], lab=p["label"]):
        parts = []
        for i in used:
            x = v.get(f"c{i}", 0)
            x = (1.0 if x else 0.0) if isinstance(x, bool) else float(x)
            if x != x or x in (float("inf"), float("-inf")):
                continue
            parts.append(f"c{i}={x:.6g}")
        ctl = "|".join(parts)
        s = f"ladspa=file={f}:plugin={lab}"
        return s + (f":controls={ctl}" if ctl else "")

    return fx.Effect(f"ladspa.{p['file']}.{p['label']}", p["name"] or p["label"], "Plugins LADSPA",
                     "audio", params, build, desc=p.get("maker", ""), source="ladspa", filter_name="ladspa")


def _lv2_effects():
    if not shutil.which("lv2ls") or not ffmpeg_has_filter("lv2"):
        return []
    try:
        uris = subprocess.run(["lv2ls"], capture_output=True, text=True, timeout=30).stdout.split()
    except Exception:
        return []
    out = []
    for u in uris:
        name = u.rstrip("/").split("/")[-1].split("#")[-1].replace("_", " ").replace("-", " ")
        out.append(fx.Effect("lv2." + u, name.title() or u, "Plugins LV2", "audio", [],
                             lambda v, u=u: lv2_filter(u), desc=u, source="lv2", filter_name="lv2"))
    return out


LV2_MONO = set()     # URIs de plugins com saída mono: rodam uma instância por canal


def _lv2_uri(u):
    # os dois-pontos da URI (http://…) separariam opções do filtro: escapa dentro de aspas
    return "'" + u.replace("\\", "\\\\").replace(":", "\\:").replace("'", "") + "'"


def lv2_filter(u, mono=None):
    q = _lv2_uri(u)
    if mono if mono is not None else (u in LV2_MONO):
        return (f"channelsplit=channel_layout=stereo[lvl{{u}}][lvr{{u}}];"
                f"[lvl{{u}}]lv2=p={q},pan=mono|c0=c0[lvo{{u}}];[lvr{{u}}]lv2=p={q},pan=mono|c0=c0[lvp{{u}}];"
                f"[lvo{{u}}][lvp{{u}}]amerge=inputs=2,pan=stereo|c0=c0|c1=c1")
    return f"lv2=p={q}"


_LOADED = False


def load_all(force=False):
    """Descobre os plugins instalados e os registra no catálogo de efeitos."""
    global _LOADED
    if _LOADED and not force:
        return STATUS
    export_paths()
    if ffmpeg_has_filter("frei0r"):
        items = _cached("frei0r", _files(frei0r_dirs()))
        for p in items:
            fx.register(_f0r_effect(p))
        STATUS["frei0r"] = len(items)
    if ffmpeg_has_filter("ladspa"):
        items = _cached("ladspa", _files(ladspa_dirs()))
        for p in items:
            fx.register(_ladspa_effect(p))
        STATUS["ladspa"] = len(items)
    lv2 = _lv2_effects()
    for e in lv2:
        fx.register(e)
    STATUS["lv2"] = len(lv2)
    _LOADED = True
    return STATUS


# ------------------------------------------------------------------ validação
def _validate_one(e):
    from .media import ffmpeg_bin
    if e.source == "lv2":
        return _validate_lv2(e)
    try:
        f = e.build({})
    except Exception:
        return False
    if e.kind == "video":
        argv = [ffmpeg_bin(), "-v", "error", "-nostdin", "-f", "lavfi", "-i",
                "color=c=gray:s=96x64:r=10:d=0.3", "-vf", f"format=yuv420p,{f}", "-f", "null", "-"]
    else:
        argv = [ffmpeg_bin(), "-v", "error", "-nostdin", "-f", "lavfi", "-i",
                "sine=frequency=440:sample_rate=48000:duration=0.3",
                "-af", f"aformat=sample_rates=48000:channel_layouts=stereo,{f}", "-f", "null", "-"]
    try:
        return subprocess.run(argv, capture_output=True, timeout=30).returncode == 0
    except Exception:
        return False


def _validate_lv2(e):
    """LV2: testa em estéreo; se o plugin sair em mono, testa e usa o modo por canal.
    Retorna True, "mono" ou False."""
    from .media import ffmpeg_bin
    uri = e.id[4:]
    src = ["-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=0.3"]
    pre = "aformat=sample_rates=48000:channel_layouts=stereo,"
    try:
        r = subprocess.run([ffmpeg_bin(), "-hide_banner", "-nostdin"] + src +
                           ["-af", pre + lv2_filter(uri, mono=False), "-f", "null", "-"],
                           capture_output=True, text=True, timeout=30)
    except Exception:
        return False
    if r.returncode == 0:
        outs = [ln for ln in r.stderr.splitlines() if "Stream #0:0" in ln and "Audio:" in ln]
        if not outs or (" 1 channels" not in outs[-1] and "mono" not in outs[-1]):
            return True
    f = lv2_filter(uri, mono=True).replace("{u}", "x")
    try:
        r = subprocess.run([ffmpeg_bin(), "-v", "error", "-nostdin"] + src +
                           ["-filter_complex", "[0]" + pre + f, "-f", "null", "-"],
                           capture_output=True, timeout=30)
    except Exception:
        return False
    return "mono" if r.returncode == 0 else False


def validate_all(progress=None):
    """Testa cada plugin uma vez (resultado em cache). Os incompatíveis ficam marcados
    e escondidos do navegador de efeitos."""
    ids = sorted(e.id for e in fx.list_effects() if e.source != "builtin")
    path = os.path.join(cache_dir(), "plugins-validos-2.json")
    try:
        with open(path) as f:
            known = json.load(f)
    except Exception:
        known = {}
    if not known:   # pouOS: validação pré-calculada com o sistema (cada plugin testado uma vez na construção)
        try:
            with open(system_cache("plugins-validos-2.json")) as f:
                known = json.load(f)
        except Exception:
            known = {}
    for n, eid in enumerate(ids):
        if eid not in known:
            known[eid] = _validate_one(fx.get(eid))
            if progress:
                progress(n + 1, len(ids))
    try:
        with open(path, "w") as f:
            json.dump(known, f)
    except OSError:
        pass
    LV2_MONO.clear()
    for eid, ok in known.items():
        e = fx.get(eid)
        if e is not None:
            e.broken = not ok
            if ok == "mono" and eid.startswith("lv2."):
                LV2_MONO.add(eid[4:])
    STATUS["broken"] = sorted(k for k, v in known.items() if not v)
    return known
