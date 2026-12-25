"""Catálogo de efeitos de vídeo e áudio, e de transições.

Cada efeito declara seus parâmetros (tipo, faixa, padrão). A interface dos parâmetros
é sempre gerada pelo Directeur (ui/paramform.py), então efeitos nativos e plugins
(frei0r, LADSPA, LV2 — ver plugins.py) têm a mesma aparência e o mesmo comportamento
responsivo."""
import inspect
import uuid


class Param:
    __slots__ = ("key", "label", "type", "default", "lo", "hi", "step", "choices", "unit")

    def __init__(self, key, label, type="float", default=0.0, lo=0.0, hi=1.0, step=None,
                 choices=None, unit=""):
        self.key, self.label, self.type = key, label, type
        self.default, self.lo, self.hi = default, lo, hi
        self.step = step if step is not None else ((hi - lo) / 100.0 if type == "float" else 1)
        self.choices = choices or []      # [(valor, rótulo)]
        self.unit = unit


class Effect:
    def __init__(self, id, name, category, kind, params, build, desc="", source="builtin",
                 min_ffmpeg=0, filter_name=None, stage="pre"):
        self.id, self.name, self.category, self.kind = id, name, category, kind
        self.params = params
        self._build = build
        self.desc = desc
        self.source = source              # builtin | frei0r | ladspa | lv2
        self.min_ffmpeg = min_ffmpeg
        self.filter_name = filter_name    # filtro do FFmpeg exigido (para checar disponibilidade)
        self.broken = False               # plugin que falhou no teste automático
        # pre: antes do enquadramento (tamanho da fonte); post: depois, já no tamanho da tela
        self.stage = stage
        # efeitos que recebem o contexto (tamanho da tela etc.) têm 2 parâmetros obrigatórios;
        # parâmetros com valor padrão (ex.: lambda v, u=u) são capturas, não contexto
        try:
            req = [q for q in inspect.signature(build).parameters.values()
                   if q.default is q.empty and q.kind in (q.POSITIONAL_ONLY, q.POSITIONAL_OR_KEYWORD)]
            self._ctx = len(req) >= 2
        except (TypeError, ValueError):
            self._ctx = False

    def defaults(self):
        return {p.key: p.default for p in self.params}

    def build(self, values, ctx=None):
        """ctx: {"W", "H", "FPS", "SR"} (tamanho da tela, quadros/s, amostragem)."""
        v = self.defaults()
        v.update(values or {})
        if self._ctx:
            return self._build(v, ctx or {"W": 1920, "H": 1080, "FPS": 30, "SR": 48000})
        return self._build(v)


EFFECTS = {}
CATEGORIES_VIDEO = ["Cor e aparência", "Desfoque e nitidez", "Estilo", "Distorção", "Correção",
                    "Tempo", "Plugins frei0r"]
CATEGORIES_AUDIO = ["Equalização", "Dinâmica", "Espaço", "Modulação", "Voz e limpeza", "Canais",
                    "Plugins LADSPA", "Plugins LV2"]


def register(e):
    EFFECTS[e.id] = e
    return e


def get(eid):
    return EFFECTS.get(eid)


def list_effects(kind=None):
    return [e for e in EFFECTS.values() if kind is None or e.kind == kind]


def new_instance(eid, params=None):
    spec = get(eid)
    vals = spec.defaults() if spec else {}
    vals.update(params or {})
    return {"uid": uuid.uuid4().hex[:8], "id": eid, "on": True, "params": vals}


def F(key, label, d, lo, hi, step=None, unit=""):
    return Param(key, label, "float", d, lo, hi, step, unit=unit)


def I(key, label, d, lo, hi, unit=""):
    return Param(key, label, "int", d, lo, hi, 1, unit=unit)


def C(key, label, d, choices):
    return Param(key, label, "choice", d, choices=choices)


def B(key, label, d=False):
    return Param(key, label, "bool", d)


def P(key, label, d="#ffffff"):
    return Param(key, label, "color", d)


def _rgb(hexcol):
    h = str(hexcol).lstrip("#")
    if len(h) != 6:
        h = "ffffff"
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _v(id, name, cat, params, build, desc="", **kw):
    return register(Effect("v." + id, name, cat, "video", params, build, desc, **kw))


def _a(id, name, cat, params, build, desc="", **kw):
    return register(Effect("a." + id, name, cat, "audio", params, build, desc, **kw))


# ---------------------------------------------------------------- vídeo
CV, BL, ST, DI, CO, TI = CATEGORIES_VIDEO[:6]

_v("bw", "Preto e branco", CV, [F("amount", "Intensidade", 1.0, 0, 1)],
   lambda p: f"eq=saturation={1 - p['amount']:.3f}")
_v("sepia", "Sépia", CV, [F("amount", "Intensidade", 1.0, 0, 1)],
   lambda p: ("colorchannelmixer=" + ":".join(
       f"{(1 - p['amount']) * i + p['amount'] * s:.3f}" for i, s in zip(
           (1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1),
           (.393, .769, .189, 0, .349, .686, .168, 0, .272, .534, .131)))))
_v("negate", "Negativo", CV, [], lambda p: "negate")
_v("vibrance", "Vibração", CV, [F("amount", "Intensidade", 0.4, -2, 2)],
   lambda p: f"vibrance=intensity={p['amount']:.3f}", filter_name="vibrance")
_v("curves", "Curvas prontas", CV,
   [C("preset", "Estilo", "vintage", [("vintage", "Vintage"), ("cross_process", "Processo cruzado"),
                                      ("lighter", "Mais claro"), ("darker", "Mais escuro"),
                                      ("increase_contrast", "Mais contraste"),
                                      ("strong_contrast", "Contraste forte"),
                                      ("medium_contrast", "Contraste médio"),
                                      ("color_negative", "Negativo colorido")])],
   lambda p: f"curves=preset={p['preset']}")
_v("posterize", "Posterizar", CV, [I("levels", "Níveis por cor", 5, 2, 32)],
   lambda p: "lutrgb=" + ":".join(f"{ch}='floor(val/{256 / p['levels']:.3f})*{256 / p['levels']:.3f}'"
                                  for ch in "rgb"))
_v("colortemp", "Temperatura (Kelvin)", CV, [I("k", "Temperatura", 6500, 1000, 40000, "K"),
                                             F("mix", "Mistura", 1.0, 0, 1)],
   lambda p: f"colortemperature=temperature={p['k']}:mix={p['mix']:.2f}", min_ffmpeg=5,
   filter_name="colortemperature")
_v("cinematic", "Cinema (azul e laranja)", CV, [F("amount", "Intensidade", 0.6, 0, 1),
                                               B("bars", "Faixas pretas 2,39:1", True)],
   lambda p: (f"curves=preset=increase_contrast,colorbalance=rs={-.08 * p['amount']:.3f}:"
              f"bs={.12 * p['amount']:.3f}:rh={.12 * p['amount']:.3f}:bh={-.08 * p['amount']:.3f}"
              + (",drawbox=x=0:y=0:w=iw:h=ih*0.12:color=black:t=fill,"
                 "drawbox=x=0:y=ih*0.88:w=iw:h=ih*0.12:color=black:t=fill" if p["bars"] else "")))
_v("dream", "Sonho", CV, [F("blur", "Brilho difuso", 3.0, 0, 12), F("sat", "Saturação", 1.3, 0, 3)],
   lambda p: f"gblur=sigma={p['blur']:.2f},eq=brightness=0.05:saturation={p['sat']:.2f}")
_v("bleach", "Desbotado", CV, [F("amount", "Intensidade", 0.5, 0, 1)],
   lambda p: f"eq=saturation={1 - 0.7 * p['amount']:.3f}:contrast={1 + 0.4 * p['amount']:.3f}")

_v("gblur", "Desfoque gaussiano", BL, [F("sigma", "Raio", 4.0, 0, 50)],
   lambda p: f"gblur=sigma={max(0.01, p['sigma']):.2f}")
_v("boxblur", "Desfoque de caixa", BL, [I("r", "Raio", 6, 1, 60)],
   lambda p: f"boxblur=luma_radius='min({p['r']},min(w,h)/2-1)':luma_power=1")
_v("sharpen", "Nitidez", BL, [F("amount", "Intensidade", 1.0, 0, 3), I("size", "Tamanho", 5, 3, 13)],
   lambda p: f"unsharp={p['size'] | 1}:{p['size'] | 1}:{p['amount']:.2f}")
_v("motionblur", "Desfoque de movimento", BL, [I("frames", "Quadros misturados", 3, 2, 12)],
   lambda p: f"tmix=frames={p['frames']}")
_v("denoise", "Reduzir ruído", BL, [F("s", "Intensidade", 4.0, 0, 20)],
   lambda p: f"hqdn3d={p['s']:.1f}:{p['s'] * .75:.1f}:{p['s'] * 1.5:.1f}:{p['s'] * 1.1:.1f}")
_v("nlmeans", "Reduzir ruído forte (lento)", BL, [F("s", "Intensidade", 3.0, 1, 30)],
   lambda p: f"nlmeans=s={p['s']:.1f}")

_v("edges", "Bordas", ST, [F("low", "Limiar baixo", 0.1, 0, 1), F("high", "Limiar alto", 0.3, 0, 1),
                           C("mode", "Modo", "colormix", [("colormix", "Colorido"), ("wires", "Traço"),
                                                          ("canny", "Canny")])],
   lambda p: f"edgedetect=low={p['low']:.2f}:high={p['high']:.2f}:mode={p['mode']}")
_v("sketch", "Desenho a lápis", ST, [F("high", "Traço", 0.15, 0.01, 1)],
   lambda p: f"edgedetect=low=0.05:high={p['high']:.2f}:mode=wires,negate")
_v("pixelize", "Pixelizar", ST, [I("n", "Tamanho do pixel", 16, 2, 128)],
   lambda p: f"scale=trunc(iw/{p['n']}/2)*2:trunc(ih/{p['n']}/2)*2,"
             f"scale=iw*{p['n']}:ih*{p['n']}:flags=neighbor")
_v("grain", "Granulação de filme", ST, [I("amount", "Intensidade", 18, 0, 100)],
   lambda p: f"noise=alls={p['amount']}:allf=t+u")
_v("vignette2", "Vinheta", ST, [F("angle", "Abertura", 0.6, 0.1, 1.5)],
   lambda p: f"vignette=angle={p['angle']:.3f}")
_v("oldfilm", "Filme antigo", ST, [I("grain", "Granulação", 25, 0, 100), B("bw", "Preto e branco", False)],
   lambda p: f"noise=alls={p['grain']}:allf=t,curves=preset=vintage,vignette=PI/4"
             + (",eq=saturation=0" if p["bw"] else ""))
_v("vhs", "Fita VHS", ST, [I("shift", "Separação de cor", 3, 0, 20), I("noise", "Ruído", 12, 0, 60)],
   lambda p: f"rgbashift=rh={p['shift']}:bh={-p['shift']},noise=alls={p['noise']}:allf=t,"
             f"eq=saturation=1.25,gblur=sigma=0.6", filter_name="rgbashift")
_v("emboss", "Relevo", ST, [],
   lambda p: "convolution='-2 -1 0 -1 1 1 0 1 2:-2 -1 0 -1 1 1 0 1 2:-2 -1 0 -1 1 1 0 1 2:-2 -1 0 -1 1 1 0 1 2'")
_v("trails", "Rastro de luz", ST, [F("decay", "Duração do rastro", 0.95, 0.5, 0.999)],
   lambda p: f"lagfun=decay={p['decay']:.3f}", filter_name="lagfun")
_v("letterbox", "Faixas de cinema", ST, [F("h", "Altura de cada faixa", 0.12, 0, 0.4)],
   lambda p: f"drawbox=x=0:y=0:w=iw:h=ih*{p['h']:.3f}:color=black:t=fill,"
             f"drawbox=x=0:y=ih*{1 - p['h']:.3f}:w=iw:h=ih*{p['h']:.3f}:color=black:t=fill")

_v("chromaab", "Aberração cromática", DI, [I("px", "Deslocamento", 4, 0, 40)],
   lambda p: f"rgbashift=rh={p['px']}:bh={-p['px']}", filter_name="rgbashift")
_v("lens", "Lente (barril/almofada)", DI, [F("k1", "Curvatura", -0.2, -1, 1), F("k2", "Curvatura fina", 0.0, -1, 1)],
   lambda p: f"lenscorrection=k1={p['k1']:.3f}:k2={p['k2']:.3f}")
_v("rotate", "Girar", DI, [F("deg", "Ângulo", 0.0, -180, 180, 1, "°")],
   lambda p: f"rotate={p['deg']:.2f}*PI/180:fillcolor=black")
_v("crop", "Recortar", DI, [F("x", "Esquerda", 0.0, 0, 0.9), F("y", "Topo", 0.0, 0, 0.9),
                            F("w", "Largura", 1.0, 0.1, 1), F("h", "Altura", 1.0, 0.1, 1)],
   lambda p: f"crop=trunc(iw*{min(p['w'], 1 - p['x']):.4f}/2)*2:trunc(ih*{min(p['h'], 1 - p['y']):.4f}/2)*2:"
             f"iw*{p['x']:.4f}:ih*{p['y']:.4f}")
_v("mirror_h", "Espelhar na horizontal", DI, [], lambda p: "hflip")
_v("mirror_v", "Espelhar na vertical", DI, [], lambda p: "vflip")

_v("deshake", "Estabilizar", CO, [I("range", "Alcance", 16, 4, 64)],
   lambda p: f"deshake=rx={p['range'] // 2 * 2}:ry={p['range'] // 2 * 2}")
_v("deflicker", "Remover cintilação", CO, [I("size", "Janela (quadros)", 5, 2, 129)],
   lambda p: f"deflicker=size={p['size']}")
_v("normalize", "Ajuste automático de níveis", CO, [F("smooth", "Suavização", 50, 0, 200)],
   lambda p: f"normalize=smoothing={int(p['smooth'])}", filter_name="normalize")
_v("gamma", "Levantar sombras", CO, [F("g", "Gama", 1.3, 0.3, 3)],
   lambda p: f"eq=gamma={p['g']:.3f}")

_v("strobe", "Estroboscópio", TI, [I("every", "Mostrar 1 a cada", 3, 2, 12, "quadros")],
   lambda p: f"framestep={p['every']}", desc="Efeito picotado (o quadro se repete até o próximo)")

# --- v0.6: aparência, looks e cor seletiva ---------------------------------
LOOKS = {
    "warm": ("Quente", "colorbalance=rs=0.06:gs=0.02:bs=-0.06:rm=0.05:bm=-0.04,eq=saturation=1.08"),
    "cool": ("Frio", "colorbalance=rs=-0.06:bs=0.07:rm=-0.04:bm=0.05,eq=saturation=0.95"),
    "vintage": ("Vintage", "curves=preset=vintage,eq=saturation=0.85:contrast=0.95,"
                           "colorbalance=rh=0.05:bh=-0.05"),
    "noir": ("Noir", "eq=saturation=0:contrast=1.35:brightness=-0.03,curves=preset=strong_contrast"),
    "pastel": ("Pastel", "eq=saturation=0.7:brightness=0.06:contrast=0.85:gamma=1.1"),
    "vivid": ("Vívido", "eq=saturation=1.45:contrast=1.08,unsharp=5:5:0.4"),
    "summer": ("Verão", "colorbalance=rs=0.04:gs=0.04:bs=-0.08:rh=0.06,eq=saturation=1.2:brightness=0.03"),
    "autumn": ("Outono", "colorbalance=rm=0.08:gm=0.02:bm=-0.1:rh=0.05,eq=saturation=1.1:contrast=1.05"),
    "night": ("Noite americana", "colorbalance=rs=-0.15:bs=0.2:rm=-0.12:bm=0.18,eq=brightness=-0.18:saturation=0.7"),
    "matte": ("Fosco", "curves=all='0/0.08 0.5/0.5 1/0.92',eq=saturation=0.9"),
    "film": ("Película", "curves=preset=medium_contrast,colorbalance=rs=0.03:bs=0.05:rh=0.04:bh=-0.03,"
                         "noise=alls=6:allf=t"),
    "bleachbypass": ("Bleach bypass", "eq=saturation=0.45:contrast=1.3,curves=preset=increase_contrast"),
}


def _look(p):
    name, f = LOOKS.get(p["look"], LOOKS["warm"])
    a = max(0.0, min(1.0, p["amount"]))
    if a >= 0.999:
        return f
    # mistura com o original: o look num ramo, o original no outro
    return ("format=gbrp,split=2[la{u}][lb{u}];[lb{u}]" + f +
            f",format=gbrp[lc{{u}}];[la{{u}}][lc{{u}}]blend=all_expr='A*{1 - a:.3f}+B*{a:.3f}',format=yuv420p")


_v("look", "Looks prontos", CV, [C("look", "Look", "warm", [(k, v[0]) for k, v in LOOKS.items()]),
                                 F("amount", "Intensidade", 1.0, 0, 1)], _look)
_v("exposure", "Exposição", CV, [F("ev", "Exposição", 0.5, -3, 3, 0.05, "EV"),
                                 F("black", "Ponto preto", 0.0, -0.1, 0.1, 0.005)],
   lambda p: f"exposure=exposure={p['ev']:.3f}:black={p['black']:.4f}", filter_name="exposure")
_v("levels", "Níveis", CV, [F("black", "Entrada: preto", 0.0, 0, 0.5, 0.01), F("white", "Entrada: branco", 1.0, 0.5, 1, 0.01),
                            F("gamma", "Meios-tons (gama)", 1.0, 0.3, 3, 0.05),
                            F("oblack", "Saída: preto", 0.0, 0, 0.5, 0.01), F("owhite", "Saída: branco", 1.0, 0.5, 1, 0.01)],
   lambda p: (f"colorlevels=rimin={p['black']:.3f}:gimin={p['black']:.3f}:bimin={p['black']:.3f}:"
              f"rimax={p['white']:.3f}:gimax={p['white']:.3f}:bimax={p['white']:.3f}:"
              f"romin={p['oblack']:.3f}:gomin={p['oblack']:.3f}:bomin={p['oblack']:.3f}:"
              f"romax={p['owhite']:.3f}:gomax={p['owhite']:.3f}:bomax={p['owhite']:.3f}"
              + (f",eq=gamma={p['gamma']:.3f}" if abs(p["gamma"] - 1) > 1e-3 else "")))
_v("colorize", "Colorir (monocromático)", CV, [F("hue", "Matiz", 210, 0, 360, 1, "°"), F("sat", "Saturação", 0.5, 0, 1),
                                               F("light", "Luminosidade", 0.5, 0, 1), F("mix", "Mistura", 1.0, 0, 1)],
   lambda p: f"colorize=hue={p['hue']:.1f}:saturation={p['sat']:.3f}:lightness={p['light']:.3f}:mix={p['mix']:.3f}",
   filter_name="colorize")
_v("colorhold", "Manter uma cor (resto P&B)", CV, [P("color", "Cor mantida", "#d83030"),
                                                   F("sim", "Semelhança", 0.25, 0.01, 1), F("blend", "Suavidade", 0.1, 0, 1)],
   lambda p: f"colorhold=color={p['color'].replace('#', '0x')}:similarity={p['sim']:.3f}:blend={p['blend']:.3f}",
   filter_name="colorhold")
_v("duotone", "Duotone", CV, [P("dark", "Sombras", "#1b1f6b"), P("light", "Luzes", "#ffb36b")],
   lambda p: "format=gray,format=rgb24,lutrgb=" + ":".join(
       f"{ch}='{_rgb(p['dark'])[i]}+({_rgb(p['light'])[i]}-{_rgb(p['dark'])[i]})*val/255'"
       for i, ch in enumerate("rgb")))
_v("channels", "Trocar canais de cor", CV, [C("map", "Mapa", "gbr", [("gbr", "R←G, G←B, B←R"), ("brg", "R←B, G←R, B←G"),
                                                                     ("bgr", "Trocar vermelho e azul")])],
   lambda p: {"gbr": "colorchannelmixer=0:1:0:0:0:0:1:0:1:0:0:0",
              "brg": "colorchannelmixer=0:0:1:0:1:0:0:0:0:1:0:0",
              "bgr": "colorchannelmixer=0:0:1:0:0:1:0:0:1:0:0:0"}[p["map"]])
_v("huesat", "Matiz e saturação", CV, [F("h", "Girar matiz", 0, -180, 180, 1, "°"), F("s", "Saturação", 1.0, 0, 3),
                                       F("b", "Brilho", 0.0, -1, 1, 0.02)],
   lambda p: f"hue=h={p['h']:.1f}:s={p['s']:.3f}:b={p['b'] * 10:.2f}")
_v("glow", "Brilho suave (glow)", CV, [F("radius", "Raio", 12, 1, 60), F("amount", "Intensidade", 0.6, 0, 1),
                                       F("thr", "Só nas luzes", 0.0, 0, 0.9)],
   lambda p: ("format=gbrp,split=2[ga{u}][gb{u}];[gb{u}]" +
              (f"curves=all='0/0 {p['thr']:.2f}/0 1/1'," if p["thr"] > 0.01 else "") +
              f"gblur=sigma={p['radius']:.1f}[gg{{u}}];[ga{{u}}][gg{{u}}]blend=all_mode=screen:"
              f"all_opacity={p['amount']:.3f},format=yuv420p"))
_v("bloom", "Luzes estouradas (bloom)", CV, [F("amount", "Intensidade", 0.7, 0, 1)],
   lambda p: ("format=gbrp,split=2[ba{u}][bb{u}];[bb{u}]curves=all='0/0 0.7/0 1/1',gblur=sigma=25[bg{u}];"
              f"[ba{{u}}][bg{{u}}]blend=all_mode=addition:all_opacity={p['amount']:.3f},format=yuv420p"))

_v("tiltshift", "Miniatura (tilt-shift)", BL, [F("pos", "Faixa nítida (altura)", 0.55, 0, 1), F("w", "Largura da faixa", 0.15, 0.02, 0.6),
                                               F("blur", "Desfoque", 10, 1, 40), F("sat", "Saturação", 1.35, 0.5, 2.5)],
   lambda p, ctx: (f"eq=saturation={p['sat']:.2f},format=yuva420p,split=3[ta{{u}}][tb{{u}}][tc{{u}}];"
                   f"[tc{{u}}]scale=32:32,format=gray,geq=lum='255*clip((abs(Y/H-{p['pos']:.3f})-{p['w'] / 2:.3f})"
                   f"/0.15,0,1)',scale={ctx['W']}:{ctx['H']}:flags=bilinear[tm{{u}}];"
                   f"[tb{{u}}]gblur=sigma={p['blur']:.1f}[tg{{u}}];[tg{{u}}][tm{{u}}]alphamerge[tx{{u}}];"
                   f"[ta{{u}}][tx{{u}}]overlay=format=auto,format=yuv420p"),
   stage="post", desc="Desfoca em cima e embaixo, deixando uma faixa nítida: parece maquete.")
_v("smartblur", "Suavizar pele / detalhes", BL, [F("r", "Raio", 2.5, 0.1, 5), F("s", "Intensidade", 0.6, 0, 1),
                                                 I("t", "Preservar bordas", 8, 0, 30)],
   lambda p: f"smartblur=lr={p['r']:.2f}:ls={-p['s']:.2f}:lt={-p['t']}", filter_name="smartblur")
_v("median", "Filtro mediana", BL, [I("r", "Raio", 2, 1, 20)],
   lambda p: f"median=radius={p['r']}", filter_name="median")
_v("cas", "Nitidez inteligente", BL, [F("s", "Intensidade", 0.6, 0, 1)],
   lambda p: f"cas=strength={p['s']:.3f}", filter_name="cas")
_v("bokeh", "Fundo desfocado (lente)", BL, [F("r", "Raio", 8, 1, 30)],
   lambda p: f"avgblur=sizeX={int(p['r'])},gblur=sigma={p['r'] / 2:.1f}", filter_name="avgblur")

_v("neon", "Neon", ST, [P("color", "Cor do traço", "#40e0ff"), F("glow", "Brilho", 4, 0, 20),
                        F("dark", "Fundo", 0.2, 0, 1)],
   lambda p: ("format=gbrp,split=2[na{u}][nb{u}];[nb{u}]edgedetect=mode=wires:low=0.04:high=0.12,"
              "lutrgb=" + ":".join(f"{ch}='min(255,val*{_rgb(p['color'])[i] / 255 * 1.6:.3f})'"
                                    for i, ch in enumerate("rgb")) +
              f",split=2[ne{{u}}][nf{{u}}];[nf{{u}}]gblur=sigma={max(0.1, p['glow']):.1f},"
              "lutrgb=r='min(255,val*2)':g='min(255,val*2)':b='min(255,val*2)'[ng{u}];"
              "[ne{u}][ng{u}]blend=all_mode=screen[nn{u}];[na{u}]lutrgb="
              + ":".join(f"{ch}='val*{p['dark']:.3f}'" for ch in "rgb") +
              "[nd{u}];[nd{u}][nn{u}]blend=all_mode=screen,format=yuv420p"))
_v("cartoon", "Desenho animado", ST, [I("levels", "Cores", 6, 2, 16), F("line", "Traço", 0.25, 0.05, 0.8)],
   lambda p: ("format=gbrp,split=2[ca{u}][cb{u}];[cb{u}]edgedetect=low=0.08:high=" + f"{p['line']:.2f}" +
              ",negate[ce{u}];[ca{u}]smartblur=lr=3:ls=0.9,lutrgb=" +
              ":".join(f"{ch}='floor(val/{256 / p['levels']:.2f})*{256 / p['levels']:.2f}+{128 / p['levels']:.1f}'"
                       for ch in "rgb") +
              "[cp{u}];[cp{u}][ce{u}]blend=all_mode=multiply,format=yuv420p"), filter_name="smartblur")
_v("halftone", "Pontilhado (bitmap)", ST, [I("n", "Tamanho", 4, 2, 24)],
   lambda p: (f"format=gray,scale=trunc(iw/{p['n']}/2)*2:trunc(ih/{p['n']}/2)*2,"
              f"lut='if(gt(val,random(0)*255),255,0)',scale=iw*{p['n']}:ih*{p['n']}:flags=neighbor,format=yuv420p"))
_v("thermal", "Câmera térmica", ST, [],
   lambda p: "format=gray,format=rgb24,pseudocolor=preset=turbo", filter_name="pseudocolor")
_v("nightvision", "Visão noturna", ST, [I("noise", "Ruído", 20, 0, 60)],
   lambda p: (f"format=gray,eq=gamma=1.6:contrast=1.2,format=rgb24,colorchannelmixer=0.2:0.2:0.2:0:0.9:0.9:0.9:0:"
              f"0.2:0.2:0.2:0,noise=alls={p['noise']}:allf=t,vignette=PI/3.5"))
_v("glitch", "Glitch digital", ST, [I("shift", "Deslocamento", 12, 1, 60), I("noise", "Ruído", 25, 0, 100)],
   lambda p: (f"rgbashift=rh={p['shift']}:bh=-{p['shift']}:gv={p['shift'] // 3},"
              f"scale=trunc(iw*1.08/2)*2:ih,crop=w=trunc(iw/1.08/2)*2:h=ih:"
              f"x='(iw-ow)/2+(iw-ow)/2*gt(mod(t*7,1),0.8)*sin(t*97)':y=0,"
              f"noise=alls={p['noise']}:allf=t"),
   filter_name="rgbashift")
_v("scanlines", "Linhas de TV (CRT)", ST, [F("amount", "Intensidade", 0.35, 0, 1), I("gap", "Espaçamento", 3, 2, 8)],
   lambda p: (f"geq=lum='lum(X,Y)*(1-{p['amount']:.3f}*eq(mod(Y,{p['gap']}),0))':cb='cb(X,Y)':cr='cr(X,Y)',"
              "eq=saturation=1.15,gblur=sigma=0.5"))
_v("border", "Moldura", ST, [F("size", "Espessura", 0.04, 0.005, 0.25), P("color", "Cor", "#ffffff")],
   lambda p: (f"pad=w='iw+2*trunc(iw*{p['size']:.4f})':h='ih+2*trunc(iw*{p['size']:.4f})':"
              f"x='trunc(iw*{p['size']:.4f})':y='trunc(iw*{p['size']:.4f})':color={p['color'].replace('#', '0x')}"))
_v("timecode", "Código de tempo na imagem", ST, [F("size", "Tamanho", 0.04, 0.015, 0.15),
                                                C("pos", "Posição", "br", [("tl", "Topo, esquerda"), ("tr", "Topo, direita"),
                                                                            ("bl", "Base, esquerda"), ("br", "Base, direita")])],
   lambda p, ctx: (f"drawtext=text='%{{pts\\:hms}}':fontcolor=white:box=1:boxcolor=black@0.55:boxborderw=8:"
                   f"fontsize={max(8, int(ctx['H'] * p['size']))}:"
                   + {"tl": "x=20:y=20", "tr": "x=w-tw-20:y=20", "bl": "x=20:y=h-th-20",
                      "br": "x=w-tw-20:y=h-th-20"}[p["pos"]]),
   stage="post", filter_name="drawtext")

_v("kaleido", "Caleidoscópio (4 espelhos)", DI, [],
   lambda p: ("crop=trunc(iw/4)*2:trunc(ih/4)*2:0:0,split=2[ka{u}][kb{u}];[kb{u}]hflip[kh{u}];"
              "[ka{u}][kh{u}]hstack,split=2[kt{u}][ku{u}];[ku{u}]vflip[kv{u}];[kt{u}][kv{u}]vstack"))
_v("symmetry", "Simetria", DI, [C("axis", "Eixo", "h", [("h", "Esquerda espelhada"), ("hr", "Direita espelhada"),
                                                         ("v", "Topo espelhado"), ("vb", "Base espelhada")])],
   lambda p: {"h": "crop=trunc(iw/4)*2:ih:0:0,split=2[sa{u}][sb{u}];[sb{u}]hflip[sf{u}];[sa{u}][sf{u}]hstack",
              "hr": "crop=trunc(iw/4)*2:ih:iw-trunc(iw/4)*2:0,split=2[sa{u}][sb{u}];[sb{u}]hflip[sf{u}];[sf{u}][sa{u}]hstack",
              "v": "crop=iw:trunc(ih/4)*2:0:0,split=2[sa{u}][sb{u}];[sb{u}]vflip[sf{u}];[sa{u}][sf{u}]vstack",
              "vb": "crop=iw:trunc(ih/4)*2:0:ih-trunc(ih/4)*2,split=2[sa{u}][sb{u}];[sb{u}]vflip[sf{u}];[sf{u}][sa{u}]vstack"
              }[p["axis"]])
_v("rot90", "Girar 90° / 180°", DI, [C("r", "Rotação", "cw", [("cw", "90° horário"), ("ccw", "90° anti-horário"),
                                                             ("180", "180°")])],
   lambda p: {"cw": "transpose=1", "ccw": "transpose=2", "180": "hflip,vflip"}[p["r"]],
   desc="Corrige vídeo gravado de lado; o enquadramento se ajusta sozinho à tela.")
_v("keystone", "Corrigir perspectiva", DI, [F("v", "Vertical", 0.0, -0.4, 0.4, 0.01), F("h", "Horizontal", 0.0, -0.4, 0.4, 0.01)],
   lambda p: (f"perspective=x0='W*{max(0, p['v']):.4f}':y0='H*{max(0, p['h']):.4f}':"
              f"x1='W*(1-{max(0, p['v']):.4f})':y1='H*{max(0, -p['h']):.4f}':"
              f"x2='W*{max(0, -p['v']):.4f}':y2='H*(1-{max(0, p['h']):.4f})':"
              f"x3='W*(1-{max(0, -p['v']):.4f})':y3='H*(1-{max(0, -p['h']):.4f})':interpolation=cubic"),
   filter_name="perspective")
_v("pano360", "Vídeo 360° → plano", DI, [F("yaw", "Girar (horizontal)", 0, -180, 180, 1, "°"),
                                         F("pitch", "Inclinar (vertical)", 0, -90, 90, 1, "°"),
                                         F("fov", "Campo de visão", 90, 30, 150, 1, "°")],
   lambda p, ctx: (f"v360=input=equirect:output=flat:yaw={p['yaw']:.1f}:pitch={p['pitch']:.1f}:"
                   f"h_fov={p['fov']:.1f}:v_fov={p['fov'] * ctx['H'] / max(1, ctx['W']):.1f}:"
                   f"w={ctx['W'] // 2 * 2}:h={ctx['H'] // 2 * 2}"),
   filter_name="v360", desc="Escolha a direção e o ângulo de visão de um vídeo 360° (equiretangular).")
_v("swirl", "Ondulação", DI, [F("amp", "Amplitude", 0.01, 0, 0.05, 0.002), F("freq", "Frequência", 6, 1, 30)],
   lambda p: (f"geq=lum='lum(X+W*{p['amp']:.4f}*sin(Y/H*{p['freq']:.2f}*2*PI+T*3),Y)':"
              f"cb='cb(X+W*{p['amp']:.4f}*sin(Y/H*{p['freq']:.2f}*2*PI+T*3),Y)':"
              f"cr='cr(X+W*{p['amp']:.4f}*sin(Y/H*{p['freq']:.2f}*2*PI+T*3),Y)'"),
   desc="Efeito de água/calor (lento em alta resolução).")
_v("shake", "Câmera tremida", DI, [F("amount", "Intensidade", 0.5, 0, 1), F("speed", "Velocidade", 6, 0.5, 20, unit="Hz")],
   lambda p, ctx: (f"scale=trunc(iw*1.1/2)*2:trunc(ih*1.1/2)*2,"
                   f"crop=w=iw/1.1:h=ih/1.1:"
                   f"x='(iw-ow)/2+(iw-ow)/2*{p['amount']:.3f}*(0.6*sin(t*{p['speed']:.2f}*6.283)+0.4*sin(t*{p['speed'] * 2.3:.2f}*6.283+1.3))':"
                   f"y='(ih-oh)/2+(ih-oh)/2*{p['amount']:.3f}*(0.6*sin(t*{p['speed'] * 1.3:.2f}*6.283+0.7)+0.4*sin(t*{p['speed'] * 3.1:.2f}*6.283))',"
                   f"scale={ctx['W']}:{ctx['H']}"), stage="post")
_v("pulse", "Zoom no ritmo (pulsar)", DI, [F("bpm", "Batidas por minuto", 120, 40, 240, 1), F("z", "Zoom", 0.06, 0.01, 0.3)],
   lambda p, ctx: (f"scale=w='trunc({ctx['W']}*(1+{p['z']:.3f}*pow(1-mod(t*{p['bpm']:.1f}/60,1),3))/2)*2':"
                   f"h='trunc({ctx['H']}*(1+{p['z']:.3f}*pow(1-mod(t*{p['bpm']:.1f}/60,1),3))/2)*2':eval=frame,"
                   f"crop={ctx['W']}:{ctx['H']}"), stage="post", min_ffmpeg=5)
_v("splitscreen", "Repetir em grade", DI, [C("n", "Grade", "2", [("2", "2 × 2"), ("3", "3 × 3")])],
   lambda p: ("scale=trunc(iw/4)*2:trunc(ih/4)*2,split=2[ga{u}][gb{u}];[ga{u}][gb{u}]hstack,split=2[gc{u}][gd{u}];"
              "[gc{u}][gd{u}]vstack" if p["n"] == "2" else
              "scale=trunc(iw/6)*2:trunc(ih/6)*2,split=3[ga{u}][gb{u}][gc{u}];[ga{u}][gb{u}][gc{u}]hstack=inputs=3,"
              "split=3[gd{u}][ge{u}][gf{u}];[gd{u}][ge{u}][gf{u}]vstack=inputs=3"))

_v("deinterlace", "Remover entrelaçamento", CO, [C("m", "Método", "bwdif", [("bwdif", "Bwdif (melhor)"), ("yadif", "Yadif"),
                                                                            ("double", "Dobrar quadros (movimento fluido)")])],
   lambda p: {"bwdif": "bwdif=mode=send_frame", "yadif": "yadif", "double": "bwdif=mode=send_field"}[p["m"]])
_v("wb", "Balanço de branco automático", CO, [], lambda p: "grayworld", filter_name="grayworld")
_v("histeq", "Equalizar histograma", CO, [F("s", "Intensidade", 0.2, 0, 1)],
   lambda p: f"histeq=strength={p['s']:.3f}", filter_name="histeq")
_v("deband", "Remover faixas de cor (banding)", CO, [], lambda p: "deband", filter_name="deband")
_v("deblock", "Reduzir blocos de compressão", CO, [C("f", "Intensidade", "weak", [("weak", "Leve"), ("strong", "Forte")])],
   lambda p: f"deblock=filter={p['f']}", filter_name="deblock")
_v("fixfisheye", "Corrigir lente grande-angular", CO, [F("k", "Correção", 0.25, 0, 0.6)],
   lambda p: f"lenscorrection=k1={-p['k']:.3f}:k2={-p['k'] / 4:.3f}")
_v("hqx", "Ampliar com detalhe (2×)", CO, [],
   lambda p: "scale=iw*2:ih*2:flags=lanczos,cas=strength=0.4", filter_name="cas")

_v("stopmotion", "Stop-motion", TI, [F("fps", "Quadros por segundo", 8, 2, 15, 1)],
   lambda p, ctx: f"fps={p['fps']:.2f},fps={ctx['FPS']:g}", stage="post")
_v("echo", "Eco visual", TI, [I("frames", "Quadros", 4, 2, 10), F("decay", "Esmaecer", 0.5, 0.1, 0.9)],
   lambda p: "tmix=frames={}:weights='{}'".format(p["frames"], " ".join(
       f"{p['decay'] ** k:.3f}" for k in range(p["frames"]))))
_v("timelapse_blur", "Rastro de time-lapse", TI, [I("frames", "Quadros", 8, 2, 30)],
   lambda p: f"tmix=frames={p['frames']}")


# ---------------------------------------------------------------- áudio
EQ, DY, SP, MO, VO, CH = CATEGORIES_AUDIO[:6]
_EQ10 = (31, 62, 125, 250, 500, 1000, 2000, 4000, 8000, 16000)

_a("eq3", "Equalizador de 3 bandas", EQ, [F("low", "Graves", 0, -18, 18, 0.5, "dB"),
                                          F("mid", "Médios", 0, -18, 18, 0.5, "dB"),
                                          F("high", "Agudos", 0, -18, 18, 0.5, "dB")],
   lambda p: f"equalizer=f=100:t=q:w=0.8:g={p['low']:.1f},equalizer=f=1000:t=q:w=1:g={p['mid']:.1f},"
             f"equalizer=f=8000:t=q:w=0.8:g={p['high']:.1f}")
_a("eq10", "Equalizador gráfico de 10 bandas", EQ,
   [F(f"g{i}", (f"{f // 1000} kHz" if f >= 1000 else f"{f} Hz"), 0, -18, 18, 0.5, "dB")
    for i, f in enumerate(_EQ10)],
   lambda p: ",".join(f"equalizer=f={f}:t=o:w=1:g={p[f'g{i}']:.1f}" for i, f in enumerate(_EQ10)))
_a("bass", "Graves", EQ, [F("g", "Ganho", 6, -20, 20, 0.5, "dB")], lambda p: f"bass=g={p['g']:.1f}")
_a("treble", "Agudos", EQ, [F("g", "Ganho", 4, -20, 20, 0.5, "dB")], lambda p: f"treble=g={p['g']:.1f}")
_a("highpass", "Passa-altas", EQ, [I("f", "Frequência", 120, 20, 2000, "Hz")],
   lambda p: f"highpass=f={p['f']}")
_a("lowpass", "Passa-baixas", EQ, [I("f", "Frequência", 6000, 500, 20000, "Hz")],
   lambda p: f"lowpass=f={p['f']}")

_a("compressor", "Compressor", DY, [F("thr", "Limiar", -18, -60, 0, 1, "dB"), F("ratio", "Razão", 4, 1, 20),
                                    I("att", "Ataque", 10, 1, 200, "ms"), I("rel", "Liberação", 200, 10, 2000, "ms"),
                                    F("makeup", "Ganho de compensação", 2, 1, 8)],
   lambda p: f"acompressor=threshold={10 ** (p['thr'] / 20):.5f}:ratio={p['ratio']:.2f}:"
             f"attack={p['att']}:release={p['rel']}:makeup={p['makeup']:.2f}")
_a("limiter", "Limitador", DY, [F("limit", "Teto", -1, -20, 0, 0.5, "dB")],
   lambda p: f"alimiter=limit={10 ** (p['limit'] / 20):.4f}:level=disabled")
_a("gate", "Portão de ruído", DY, [F("thr", "Limiar", -40, -80, 0, 1, "dB")],
   lambda p: f"agate=threshold={10 ** (p['thr'] / 20):.5f}")
_a("loudnorm", "Normalizar volume (LUFS)", DY, [F("target", "Alvo", -16, -30, -8, 0.5, "LUFS")],
   lambda p: f"loudnorm=I={p['target']:.1f}:TP=-1.5:LRA=11,aresample=48000")
_a("gain", "Ganho", DY, [F("db", "Ganho", 3, -30, 30, 0.5, "dB")], lambda p: f"volume={p['db']:.1f}dB")

_a("reverb", "Reverberação", SP, [C("room", "Ambiente", "room", [("room", "Sala"), ("hall", "Salão"),
                                                                ("church", "Igreja")]),
                                  F("mix", "Mistura", 0.4, 0, 1)],
   lambda p: {"room": "aecho=0.8:{m}:40|61|83:0.4|0.3|0.2",
              "hall": "aecho=0.8:{m}:80|120|170|230:0.5|0.4|0.3|0.2",
              "church": "aecho=0.8:{m}:150|260|400|600:0.6|0.5|0.4|0.3"}[p["room"]].format(
                  m=f"{0.5 + 0.45 * p['mix']:.2f}"))
_a("echo", "Eco", SP, [I("delay", "Atraso", 400, 20, 2000, "ms"), F("decay", "Decaimento", 0.4, 0.05, 0.95)],
   lambda p: f"aecho=0.8:0.88:{p['delay']}:{p['decay']:.2f}")
_a("widen", "Alargar estéreo", SP, [F("amount", "Intensidade", 0.6, 0, 1)],
   lambda p: f"stereowiden=delay=20:feedback={0.3 * p['amount']:.2f}:crossfeed={0.3 * p['amount']:.2f}",
   filter_name="stereowiden")

_a("chorus", "Coro", MO, [F("depth", "Profundidade", 0.25, 0.05, 1)],
   lambda p: f"chorus=0.6:0.9:55:0.4:{p['depth']:.2f}:2")
_a("flanger", "Flanger", MO, [F("depth", "Profundidade", 2, 0, 10), F("speed", "Velocidade", 0.5, 0.1, 10, unit="Hz")],
   lambda p: f"flanger=depth={p['depth']:.2f}:speed={p['speed']:.2f}")
_a("phaser", "Phaser", MO, [F("speed", "Velocidade", 0.5, 0.1, 2, unit="Hz")],
   lambda p: f"aphaser=speed={p['speed']:.2f}")
_a("tremolo", "Tremolo", MO, [F("f", "Frequência", 5, 0.1, 20, unit="Hz"), F("d", "Profundidade", 0.5, 0, 1)],
   lambda p: f"tremolo=f={p['f']:.2f}:d={max(0.01, p['d']):.2f}")
_a("vibrato", "Vibrato", MO, [F("f", "Frequência", 5, 0.1, 20, unit="Hz"), F("d", "Profundidade", 0.5, 0, 1)],
   lambda p: f"vibrato=f={p['f']:.2f}:d={max(0.01, p['d']):.2f}")
_a("pitch", "Tom (sem mudar a duração)", MO, [F("semi", "Semitons", 0, -12, 12, 0.5)],
   lambda p: _pitch(p["semi"]))
_a("robot", "Voz robótica", MO, [],
   lambda p: "afftfilt=real='hypot(re,im)*sin(0)':imag='hypot(re,im)*cos(0)':win_size=512:overlap=0.75")

_a("denoise", "Reduzir ruído de fundo", VO, [F("nf", "Nível de ruído", -25, -80, -20, 1, "dB")],
   lambda p: f"afftdn=nf={p['nf']:.0f}")
_a("denoise2", "Reduzir ruído forte", VO, [F("s", "Intensidade", 0.0005, 0.00001, 0.01)],
   lambda p: f"anlmdn=s={p['s']:.5f}", filter_name="anlmdn")
_a("deesser", "De-esser (chiado do S)", VO, [F("i", "Intensidade", 0.4, 0, 1)],
   lambda p: f"deesser=i={p['i']:.2f}", filter_name="deesser")
_a("voice", "Realçar voz", VO, [F("presence", "Presença", 4, 0, 12, 0.5, "dB")],
   lambda p: f"highpass=f=80,equalizer=f=3000:t=q:w=1:g={p['presence']:.1f},equalizer=f=250:t=q:w=1:g=-2")
_a("telephone", "Telefone", VO, [], lambda p: "highpass=f=300,lowpass=f=3400,acompressor=ratio=6")
_a("radio", "Rádio AM", VO, [I("bits", "Resolução", 8, 2, 16)],
   lambda p: f"highpass=f=500,lowpass=f=4000,acrusher=bits={p['bits']}:mix=0.5")

_a("mono", "Mono", CH, [], lambda p: "pan=stereo|c0=0.5*c0+0.5*c1|c1=0.5*c0+0.5*c1")
_a("swap", "Inverter esquerda/direita", CH, [], lambda p: "pan=stereo|c0=c1|c1=c0")
_a("pan", "Balanço", CH, [F("pos", "Posição", 0, -1, 1)],
   lambda p: f"pan=stereo|c0={min(1, 1 - p['pos']):.3f}*c0|c1={min(1, 1 + p['pos']):.3f}*c1")

# --- v0.6: mais áudio -------------------------------------------------------
_a("parametric", "Equalizador paramétrico", EQ,
   [I("f1", "Banda 1: frequência", 100, 20, 20000, "Hz"), F("g1", "Banda 1: ganho", 0, -24, 24, 0.5, "dB"),
    F("q1", "Banda 1: largura (Q)", 1.0, 0.1, 10),
    I("f2", "Banda 2: frequência", 1000, 20, 20000, "Hz"), F("g2", "Banda 2: ganho", 0, -24, 24, 0.5, "dB"),
    F("q2", "Banda 2: largura (Q)", 1.0, 0.1, 10),
    I("f3", "Banda 3: frequência", 6000, 20, 20000, "Hz"), F("g3", "Banda 3: ganho", 0, -24, 24, 0.5, "dB"),
    F("q3", "Banda 3: largura (Q)", 1.0, 0.1, 10)],
   lambda p: ",".join(f"equalizer=f={p[f'f{k}']}:t=q:w={p[f'q{k}']:.2f}:g={p[f'g{k}']:.1f}"
                      for k in (1, 2, 3) if abs(p[f"g{k}"]) > 0.05) or "anull")
_a("eq18", "Equalizador de 18 bandas", EQ,
   [F(f"b{k}", lab, 0, -20, 20, 0.5, "dB") for k, lab in enumerate(
       ["65 Hz", "92 Hz", "131 Hz", "185 Hz", "262 Hz", "370 Hz", "523 Hz", "740 Hz", "1 kHz", "1,5 kHz",
        "2 kHz", "3 kHz", "4 kHz", "6 kHz", "8 kHz", "12 kHz", "16 kHz", "20 kHz"], 1)],
   lambda p: "superequalizer=" + ":".join(f"{k}b={10 ** (p[f'b{k}'] / 20):.4f}" for k in range(1, 19)),
   filter_name="superequalizer")
_a("notch", "Cortar frequência (notch)", EQ, [I("f", "Frequência", 1000, 20, 20000, "Hz"), F("w", "Largura", 50, 1, 2000, 1, "Hz")],
   lambda p: f"bandreject=f={p['f']}:width_type=h:w={p['w']:.0f}")
_a("bandpass", "Passa-faixa", EQ, [I("f", "Centro", 1000, 20, 20000, "Hz"), F("w", "Largura (Q)", 1.0, 0.1, 10)],
   lambda p: f"bandpass=f={p['f']}:width_type=q:w={p['w']:.2f}")
_a("loudness_eq", "Graves e agudos para volume baixo", EQ, [F("amount", "Intensidade", 4, 0, 12, 0.5, "dB")],
   lambda p: f"bass=g={p['amount']:.1f}:f=100,treble=g={p['amount'] * 0.6:.1f}:f=8000")

_a("dynaudnorm", "Nivelador automático", DY, [I("f", "Janela", 500, 100, 4000, "ms"), I("g", "Suavização", 31, 3, 301),
                                              F("p", "Pico máximo", 0.95, 0.1, 1)],
   lambda p: f"dynaudnorm=f={p['f']}:g={p['g'] | 1}:p={p['p']:.2f}",
   desc="Iguala trechos baixos e altos ao longo do clipe (ótimo para entrevistas).")
_a("multiband", "Compressor multibanda", DY, [F("amount", "Intensidade", 0.5, 0, 1),
                                                I("lo", "Corte graves/médios", 250, 60, 800, "Hz"),
                                                I("hi", "Corte médios/agudos", 2500, 1000, 8000, "Hz")],
   lambda p: (f"acrossover=split={p['lo']} {p['hi']}[mb1{{u}}][mb2{{u}}][mb3{{u}}];"
              + ";".join(f"[mb{k}{{u}}]acompressor=threshold={0.25 - 0.2 * p['amount']:.3f}:ratio={1.5 + 4 * p['amount']:.2f}:"
                         f"attack={at}:release={rl}[mc{k}{{u}}]" for k, at, rl in ((1, 20, 250), (2, 10, 150), (3, 5, 80)))
              + f";[mc1{{u}}][mc2{{u}}][mc3{{u}}]amix=inputs=3:normalize=0,volume={1 + p['amount']:.2f}"),
   filter_name="acrossover", desc="Comprime graves, médios e agudos separadamente (som mais denso).")
_a("expander", "Expansor (abafar fundo)", DY, [F("thr", "Limiar", -35, -70, -10, 1, "dB"), F("ratio", "Razão", 2, 1.1, 9)],
   lambda p: f"agate=threshold={10 ** (p['thr'] / 20):.5f}:ratio={p['ratio']:.2f}:range=0.06:attack=5:release=120")
_a("softclip", "Saturação (aquecer)", DY, [C("type", "Tipo", "tanh", [("tanh", "Válvula"), ("atan", "Fita"),
                                                                    ("cubic", "Suave"), ("hard", "Dura")]),
                                         F("drive", "Drive", 6, 0, 24, 0.5, "dB")],
   lambda p: f"volume={p['drive']:.1f}dB,asoftclip=type={p['type']},volume={-p['drive'] * 0.7:.1f}dB",
   filter_name="asoftclip")
_a("exciter", "Exciter (brilho)", DY, [F("amount", "Intensidade", 2, 0, 9), I("freq", "A partir de", 7500, 2000, 12000, "Hz")],
   lambda p: f"aexciter=amount={p['amount']:.2f}:freq={p['freq']}", filter_name="aexciter")

_a("cave", "Caverna", SP, [], lambda p: "aecho=0.8:0.85:120|250|400:0.5|0.35|0.25,lowpass=f=6000")
_a("stadium", "Estádio", SP, [], lambda p: "aecho=0.7:0.8:300|620|900:0.45|0.3|0.2,highpass=f=120")
_a("underwater", "Debaixo d'água", SP, [F("depth", "Profundidade", 0.7, 0, 1)],
   lambda p: f"lowpass=f={int(1500 - 1200 * p['depth'])},chorus=0.6:0.9:50:0.4:0.25:2,volume=1.4")
_a("delay", "Atraso estéreo (ping-pong)", SP, [I("ms", "Atraso", 250, 10, 1500, "ms"), F("mix", "Mistura", 0.35, 0, 1)],
   lambda p: (f"asplit=2[da{{u}}][db{{u}}];[db{{u}}]adelay={p['ms']}|{p['ms'] * 2},volume={p['mix']:.2f}[dc{{u}}];"
              "[da{u}][dc{u}]amix=inputs=2:duration=first:normalize=0"))

_a("autopan", "Auto-pan", MO, [F("hz", "Velocidade", 0.5, 0.05, 10, 0.05, "Hz"), F("amount", "Intensidade", 0.8, 0, 1)],
   lambda p: f"apulsator=hz={p['hz']:.3f}:amount={p['amount']:.2f}", filter_name="apulsator")
_a("bitcrush", "Bitcrusher (8 bits)", MO, [I("bits", "Bits", 8, 2, 16), F("mix", "Mistura", 1.0, 0, 1)],
   lambda p: f"acrusher=bits={p['bits']}:mix={p['mix']:.2f}:mode=log:aa=1", filter_name="acrusher")
_a("helium", "Voz de hélio", MO, [], lambda p: _pitch(7))
_a("monster", "Voz de monstro", MO, [], lambda p: _pitch(-7) + ",bass=g=6")
_a("megaphone", "Megafone", MO, [],
   lambda p: "highpass=f=500,lowpass=f=4000,volume=6dB,asoftclip=type=hard,volume=-4dB", filter_name="asoftclip")
_a("reverse_echo", "Eco ao contrário", MO, [], lambda p: "areverse,aecho=0.8:0.7:200|400:0.4|0.25,areverse")

_a("declick", "Remover cliques e estalos", VO, [], lambda p: "adeclick", filter_name="adeclick")
_a("declip", "Reparar áudio estourado", VO, [], lambda p: "adeclip", filter_name="adeclip")
_a("hum", "Remover zumbido elétrico", VO, [C("f", "Rede elétrica", "60", [("60", "60 Hz (Brasil, EUA)"),
                                                                          ("50", "50 Hz (Europa)")])],
   lambda p: ",".join(f"bandreject=f={int(p['f']) * k}:width_type=q:w=30" for k in (1, 2, 3, 4)))
_a("podcast", "Voz de podcast", VO, [],
   lambda p: ("highpass=f=80,afftdn=nf=-25,equalizer=f=200:t=q:w=1:g=2,equalizer=f=3500:t=q:w=1.2:g=3,"
              "acompressor=threshold=-20dB:ratio=3.5:attack=8:release=150:makeup=3,"
              "alimiter=limit=0.89"))
_a("breath", "Suavizar respiração", VO, [F("thr", "Limiar", -38, -60, -20, 1, "dB")],
   lambda p: f"agate=threshold={10 ** (p['thr'] / 20):.5f}:ratio=3:range=0.25:attack=3:release=80")

_a("karaoke", "Karaokê (remover voz central)", CH, [],
   lambda p: "pan=stereo|c0=c0-c1|c1=c1-c0,volume=1.3", desc="Funciona em gravações estéreo com a voz no centro.")
_a("center", "Isolar centro (voz)", CH, [], lambda p: "pan=stereo|c0=0.5*c0+0.5*c1|c1=0.5*c0+0.5*c1,highpass=f=100")
_a("phase", "Inverter fase", CH, [C("ch", "Canal", "both", [("both", "Ambos"), ("l", "Esquerdo"), ("r", "Direito")])],
   lambda p: {"both": "pan=stereo|c0=-1*c0|c1=-1*c1", "l": "pan=stereo|c0=-1*c0|c1=c1",
              "r": "pan=stereo|c0=c0|c1=-1*c1"}[p["ch"]])
_a("left_only", "Só o canal esquerdo", CH, [], lambda p: "pan=stereo|c0=c0|c1=c0")
_a("right_only", "Só o canal direito", CH, [], lambda p: "pan=stereo|c0=c1|c1=c1")


def _pitch(semi):
    r = 2 ** (semi / 12.0)
    try:
        from .media import ffmpeg_has_filter
        if ffmpeg_has_filter("rubberband"):
            return f"rubberband=pitch={r:.5f}"
    except Exception:
        pass
    from .render import atempo_chain
    return f"asetrate={48000 * r:.0f},aresample=48000,{atempo_chain(1 / r)}"


# ---------------------------------------------------------------- transições (xfade)
TRANSITION_GROUPS = [
    ("Dissolver", [("fade", "Dissolver"), ("dissolve", "Dissolver granulado"),
                   ("fadeblack", "Passar pelo preto"), ("fadewhite", "Passar pelo branco"),
                   ("fadegrays", "Passar pelo cinza"), ("distance", "Distância"),
                   ("fadefast", "Dissolver rápido", 5), ("fadeslow", "Dissolver lento", 5)]),
    ("Cortinas", [("wipeleft", "Para a esquerda"), ("wiperight", "Para a direita"),
                  ("wipeup", "Para cima"), ("wipedown", "Para baixo"),
                  ("wipetl", "Diagonal ↖"), ("wipetr", "Diagonal ↗"), ("wipebl", "Diagonal ↙"),
                  ("wipebr", "Diagonal ↘"), ("diagtl", "Canto ↖"), ("diagtr", "Canto ↗"),
                  ("diagbl", "Canto ↙"), ("diagbr", "Canto ↘")]),
    ("Deslizar e empurrar", [("slideleft", "Deslizar ←"), ("slideright", "Deslizar →"),
                             ("slideup", "Deslizar ↑"), ("slidedown", "Deslizar ↓"),
                             ("squeezeh", "Espremer na horizontal"), ("squeezev", "Espremer na vertical"),
                             ("coverleft", "Cobrir ←", 5), ("coverright", "Cobrir →", 5),
                             ("revealleft", "Revelar ←", 5), ("revealright", "Revelar →", 5)]),
    ("Formas", [("circleopen", "Círculo abrindo"), ("circleclose", "Círculo fechando"),
                ("circlecrop", "Círculo no preto"), ("rectcrop", "Retângulo no preto"),
                ("horzopen", "Abrir na horizontal"), ("horzclose", "Fechar na horizontal"),
                ("vertopen", "Abrir na vertical"), ("vertclose", "Fechar na vertical"),
                ("radial", "Radial")]),
    ("Estilizadas", [("pixelize", "Pixelizar"), ("hblur", "Desfoque horizontal"),
                     ("zoomin", "Zoom"), ("hlslice", "Fatias ←"), ("hrslice", "Fatias →"),
                     ("vuslice", "Fatias ↑"), ("vdslice", "Fatias ↓"),
                     ("hlwind", "Vento ←", 5), ("hrwind", "Vento →", 5)]),
    ("Criativas", [("x.blinds_h", "Persianas horizontais"), ("x.blinds_v", "Persianas verticais"),
                   ("x.diagblinds", "Persianas diagonais"), ("x.checker", "Xadrez"),
                   ("x.blocks", "Blocos aleatórios"), ("x.dots", "Bolhas"),
                   ("x.diamond", "Losango"), ("x.cross", "Cruz"), ("x.box", "Caixa abrindo"),
                   ("x.clock", "Relógio"), ("x.spiral", "Espiral"), ("x.wave", "Onda"),
                   ("x.stripes", "Tiras alternadas"), ("x.softiris", "Íris suave"),
                   ("x.softdiag", "Diagonal suave"), ("x.softwipe", "Cortina suave →"),
                   ("x.heart", "Coração")]),
]

# Transições próprias por expressão do xfade (P vai de 1 a 0; A = clipe que sai, B = que entra).
_Q = "(1-P)"
_ANG = "(mod(atan2(X/W-0.5,0.5-Y/H)+2*PI,2*PI)/(2*PI))"
_RAD = "(hypot(X/W-0.5,(Y/H-0.5)*H/W)/hypot(0.5,0.5*H/W))"
CUSTOM_XFADE = {
    "x.blinds_h": f"if(lt(mod(Y/H*10,1),{_Q}),B,A)",
    "x.blinds_v": f"if(lt(mod(X/W*12,1),{_Q}),B,A)",
    "x.diagblinds": f"if(lt(mod((X/W+Y/H)*6,1),{_Q}),B,A)",
    "x.checker": f"if(lt(mod(X/W*8,1)+mod(floor(X/W*8)+floor(Y/H*8*H/W),2),{_Q}*2),B,A)",
    "x.blocks": f"if(lt(mod(sin(floor(X/W*16)*12.9898+floor(Y/H*9)*78.233)*43758.5453,1),{_Q}),B,A)",
    "x.dots": f"if(lt(hypot(mod(X/W*16,1)-0.5,mod(Y/W*16,1)-0.5),{_Q}*0.72),B,A)",
    "x.diamond": f"if(lt(abs(X/W-0.5)+abs(Y/H-0.5),{_Q}),B,A)",
    "x.cross": f"if(lt(min(abs(X/W-0.5),abs(Y/H-0.5))*2,{_Q}),B,A)",
    "x.box": f"if(lt(max(abs(X/W-0.5),abs(Y/H-0.5))*2,{_Q}),B,A)",
    "x.clock": f"if(lt({_ANG},{_Q}),B,A)",
    "x.spiral": f"if(lt(({_RAD}*3+{_ANG})/4,{_Q}),B,A)",
    "x.wave": f"if(lt(X/W,{_Q}*1.2-0.1+0.08*sin(Y/H*4*PI)),B,A)",
    "x.stripes": f"if(lt(if(mod(floor(X/W*10),2),Y/H,1-Y/H),{_Q}),B,A)",
    "x.softiris": f"A+(B-A)*clip(({_Q}*1.3-{_RAD})/0.3,0,1)",
    "x.softdiag": f"A+(B-A)*clip(({_Q}*1.3-(X/W+Y/H)/2)/0.3,0,1)",
    "x.softwipe": f"A+(B-A)*clip(({_Q}*1.25-X/W)/0.25,0,1)",
    # coração: (x²+y²−1)³ − x²y³ ≤ 0, crescendo a partir do centro
    "x.heart": (f"if(lte(pow(pow((X/W-0.5)*W/H*2.6/(0.001+{_Q}*1.6),2)+pow((0.45-Y/H)*2.6/(0.001+{_Q}*1.6),2)-1,3)"
                f"-pow((X/W-0.5)*W/H*2.6/(0.001+{_Q}*1.6),2)*pow((0.45-Y/H)*2.6/(0.001+{_Q}*1.6),3),0),B,A)"),
}


def xfade_args(tid):
    """Argumentos do xfade para um id de transição (nativo ou criativa por expressão)."""
    expr = CUSTOM_XFADE.get(tid)
    if expr:
        return f"transition=custom:expr='{expr}'"
    return f"transition={tid}"


def transitions(ffmajor=99):
    """[(grupo, [(id, nome)])] filtrado pela versão do FFmpeg."""
    out = []
    for g, items in TRANSITION_GROUPS:
        ok = [(t[0], t[1]) for t in items if (t[2] if len(t) > 2 else 4) <= ffmajor]
        out.append((g, ok))
    return out


def mark_unavailable(ffmajor, has_filter):
    """Esconde efeitos do catálogo que este FFmpeg não consegue executar."""
    hidden = []
    for e in EFFECTS.values():
        if e.source != "builtin":
            continue
        need = e.filter_name
        names = need if isinstance(need, (tuple, list)) else ([need] if need else [])
        bad = (e.min_ffmpeg and ffmajor and ffmajor < e.min_ffmpeg) or any(not has_filter(n) for n in names)
        e.broken = bool(bad)
        if bad:
            hidden.append(e.id)
    return hidden


def transition_name(tid):
    for g, items in TRANSITION_GROUPS:
        for t in items:
            if t[0] == tid:
                return t[1]
    return tid
