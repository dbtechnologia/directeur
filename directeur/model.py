"""Modelo de dados do projeto: mídia, clipes, trilhas e histórico de desfazer."""
import copy
import inspect
import json
import os
import uuid

IMAGE_DEFAULT_DURATION = 5.0
MIN_CLIP = 0.1          # duração mínima de um clipe (s)
AUDIO_LANES = 2         # trilhas de áudio padrão de um projeto novo (A1, A2)
MAX_TRACKS = 16
CURVE_CHANNELS = ("master", "r", "g", "b")
TITLE_DEFAULT_DURATION = 4.0
TRANSITIONS = [  # (id do xfade do FFmpeg, nome)
    ("fade", "Dissolver"), ("fadeblack", "Passar pelo preto"), ("fadewhite", "Passar pelo branco"),
    ("dissolve", "Dissolver granulado"), ("wipeleft", "Cortina para a esquerda"),
    ("wiperight", "Cortina para a direita"), ("wipeup", "Cortina para cima"),
    ("wipedown", "Cortina para baixo"), ("slideleft", "Deslizar para a esquerda"),
    ("slideright", "Deslizar para a direita"), ("circleopen", "Círculo abrindo"),
    ("circleclose", "Círculo fechando"), ("radial", "Radial"), ("pixelize", "Pixelizar"),
    ("zoomin", "Zoom"),
]


def new_id():
    return uuid.uuid4().hex[:10]


def _from_dict(cls, d):
    """Cria o objeto ignorando chaves desconhecidas (projetos de outras versões)."""
    names = set(inspect.signature(cls.__init__).parameters) - {"self"}
    return cls(**{k: v for k, v in d.items() if k in names})


class MediaItem:
    """Um arquivo importado na biblioteca."""

    def __init__(self, path, kind, duration, width=0, height=0, fps=0.0,
                 has_audio=False, has_video=False, id=None, rotation=0, sar=1.0, hdr="",
                 interlaced=False, audio_streams=0, seq_pattern="", seq_start=0, seq_count=0,
                 codec="", source="", channels=0, sample_rate=0):
        self.id = id or new_id()
        self.path = path
        self.kind = kind            # 'video' | 'audio' | 'image'
        self.duration = duration    # segundos (imagens: infinito lógico)
        self.width = width
        self.height = height
        self.fps = fps
        self.has_audio = has_audio
        self.has_video = has_video
        self.rotation = rotation          # graus (metadado de celular); o FFmpeg já gira ao decodificar
        self.sar = sar                    # proporção do pixel (anamórfico, DV, HDV)
        self.hdr = hdr                    # "" | "pq" | "hlg"
        self.interlaced = interlaced
        self.audio_streams = audio_streams
        self.seq_pattern = seq_pattern    # sequência de imagens: padrão printf (ex.: quadro_%04d.png)
        self.seq_start = seq_start
        self.seq_count = seq_count
        self.codec = codec
        self.source = source              # arquivo original quando foi convertido (SVG, HEIC…)
        self.channels = channels
        self.sample_rate = sample_rate

    @property
    def name(self):
        if getattr(self, "seq_pattern", ""):
            import re
            base = os.path.basename(self.path)
            mm = re.match(r"^(.*)%0(\d+)d(\.[^.]+)$", base)
            if mm:
                pre, w, ext = mm.group(1), int(mm.group(2)), mm.group(3)
                a, b = self.seq_start, self.seq_start + max(1, self.seq_count) - 1
                return f"{pre}[{a:0{w}d}–{b:0{w}d}]{ext}"
        return os.path.basename(getattr(self, "source", "") or self.path)

    def to_dict(self):
        return dict(self.__dict__)

    @classmethod
    def from_dict(cls, d):
        return cls(**d)


class Clip:
    """Trecho de uma mídia colocado na linha do tempo.

    Na trilha principal (magnética) a posição é calculada pela ordem;
    nas trilhas de áudio, `start` é absoluto.
    """

    def __init__(self, media_id, src_in, src_out, start=0.0, lane=0,
                 volume=1.0, transition=0.0, fade_in=0.0, fade_out=0.0,
                 speed=1.0, brightness=0.0, contrast=1.0, saturation=1.0, gamma=1.0,
                 hflip=False, vflip=False, transition_type="fade",
                 x=0.0, y=0.0, scale=1.0, animate=False, x2=0.0, y2=0.0, scale2=1.0,
                 opacity=1.0, chroma="", chroma_sim=0.12, chroma_blend=0.06,
                 stabilize=False, denoise=False, sharpen=0.0, blur=0.0, vignette=False,
                 temperature=0.0, hue=0.0, lut="", reverse=False,
                 a_denoise=False, a_voice=False, a_normalize=False, a_compress=False,
                 keyframes=None, vol_keys=None, ease="smooth",
                 wheel_shadows=None, wheel_mids=None, wheel_highs=None,
                 mask="", mask_w=0.8, mask_h=0.8, mask_feather=0.05,
                 effects=None, transition_params=None, label="", color="",
                 fit="", channels="stereo", audio_stream=0, slowmo="none",
                 mask_points=None, mask_invert=False, curves=None,
                 track=None, track_w=0.15, track_h=0.15, track_fx="", track_amount=0.5,
                 mc_group="", mc_angle=0,
                 id=None):
        self.id = id or new_id()
        self.media_id = media_id
        self.src_in = src_in
        self.src_out = src_out
        self.start = start
        self.lane = lane            # índice da trilha de áudio (0..AUDIO_LANES-1)
        self.volume = volume
        self.transition = transition  # dissolução com o clipe anterior (s)
        self.fade_in = fade_in
        self.fade_out = fade_out
        self.speed = speed            # 0.25 .. 4
        self.brightness = brightness  # -1 .. 1   (eq do FFmpeg)
        self.contrast = contrast      # 0 .. 2
        self.saturation = saturation  # 0 .. 3
        self.gamma = gamma            # 0.1 .. 3
        self.hflip = hflip
        self.vflip = vflip
        self.transition_type = transition_type
        # posição/escala (V1: zoom >= 1 e enquadramento; V2: tamanho e posição)
        self.x, self.y, self.scale = x, y, scale
        self.animate = animate               # anima de (x, y, scale) até (x2, y2, scale2)
        self.x2, self.y2, self.scale2 = x2, y2, scale2
        self.opacity = opacity
        self.chroma = chroma                 # cor a remover, ex. "#00ff00" ("" = desligado)
        self.chroma_sim = chroma_sim
        self.chroma_blend = chroma_blend
        # efeitos de vídeo
        self.stabilize = stabilize
        self.denoise = denoise
        self.sharpen = sharpen               # 0..2
        self.blur = blur                     # 0..20
        self.vignette = vignette
        self.temperature = temperature       # -1 (frio) .. 1 (quente)
        self.hue = hue                       # graus
        self.lut = lut                       # arquivo .cube
        self.reverse = reverse
        # efeitos de áudio
        self.a_denoise = a_denoise
        self.a_voice = a_voice
        self.a_normalize = a_normalize
        self.a_compress = a_compress
        # keyframes de movimento: [{"t": s desde o início do clipe, "x", "y", "scale"}]
        self.keyframes = [dict(k) for k in (keyframes or [])]
        if animate and not self.keyframes:       # projetos da 0.3
            self.keyframes = [dict(t=0.0, x=x, y=y, scale=scale),
                              dict(t=round(self.duration, 4), x=x2, y=y2, scale=scale2)]
        self.animate = False
        self.vol_keys = [dict(k) for k in (vol_keys or [])]   # [{"t", "v"}]
        self.ease = ease                          # linear | smooth
        # rodas de cor: deslocamento (r, g, b) em -1..1 para sombras, meios-tons e luzes
        self.wheel_shadows = list(wheel_shadows or (0.0, 0.0, 0.0))
        self.wheel_mids = list(wheel_mids or (0.0, 0.0, 0.0))
        self.wheel_highs = list(wheel_highs or (0.0, 0.0, 0.0))
        # máscara de forma (V2): "" | ellipse | rounded | rect
        self.mask = mask
        self.mask_w, self.mask_h, self.mask_feather = mask_w, mask_h, mask_feather
        # pilha de efeitos (catálogo em effects.py, plugins incluídos):
        # [{"uid", "id", "on": bool, "params": {...}}], aplicados em ordem
        self.effects = [dict(e, params=dict(e.get("params", {}))) for e in (effects or [])]
        self.transition_params = dict(transition_params or {})
        self.label = label                    # nome dado pelo usuário
        self.color = color                    # cor da etiqueta na linha do tempo
        self.fit = fit                        # "" = padrão do projeto | fit | fill | stretch | blur
        self.channels = channels              # stereo | left | right | mono | swap
        self.audio_stream = audio_stream      # faixa de áudio da fonte (0 = primeira)
        self.slowmo = slowmo                  # none | blend | flow  (suavização em câmera lenta)
        # máscara desenhada à mão (mask == "path"): [[x, y], ...] em 0..1 do quadro do clipe
        self.mask_points = [list(map(float, pt)) for pt in (mask_points or [])]
        self.mask_invert = bool(mask_invert)
        # curvas de cor: {"master"|"r"|"g"|"b": [[x, y], ...]} em 0..1
        self.curves = {k: [list(map(float, pt)) for pt in v]
                       for k, v in (curves or {}).items() if k in CURVE_CHANNELS and v}
        # rastreamento de movimento: [{"t": tempo NA FONTE (s), "x", "y"}], centro em 0..1
        self.track = [dict(k) for k in (track or [])]
        self.track_w, self.track_h = track_w, track_h
        self.track_fx = track_fx                 # "" | blur | pixelate
        self.track_amount = track_amount         # 0..1
        # multicâmera: grupo em project.multicam e ângulo ativo
        self.mc_group = mc_group
        self.mc_angle = mc_angle

    @property
    def span(self):
        """Trecho usado da fonte (s)."""
        return self.src_out - self.src_in

    @property
    def duration(self):
        """Duração na linha do tempo (s), já considerando a velocidade."""
        return (self.src_out - self.src_in) / (self.speed or 1.0)

    def has_color(self):
        return (abs(self.brightness) > 1e-3 or abs(self.contrast - 1) > 1e-3 or
                abs(self.saturation - 1) > 1e-3 or abs(self.gamma - 1) > 1e-3)

    def has_wheels(self):
        return any(abs(v) > 1e-3 for v in self.wheel_shadows + self.wheel_mids + self.wheel_highs)

    def has_curves(self):
        return any(not _identity_curve(v) for v in self.curves.values())

    def active_effects(self, kind=None):
        from .effects import get as _get
        out = []
        for e in self.effects:
            if not e.get("on", True):
                continue
            spec = _get(e["id"])
            if spec is None or (kind and spec.kind != kind):
                continue
            out.append((spec, e))
        return out

    def has_effects(self):
        return bool(self.has_color() or self.has_wheels() or self.has_curves() or (self.track_fx and self.track) or
                    self.mask or self.effects or self.stabilize or self.denoise or self.sharpen > 0.01 or
                    self.blur > 0.01 or self.vignette or abs(self.temperature) > 0.01 or
                    abs(self.hue) > 0.5 or self.lut or self.reverse or self.chroma)

    def has_motion(self):
        return bool(self.keyframes or abs(self.scale - 1) > 1e-3 or abs(self.x) > 1e-3 or abs(self.y) > 1e-3)

    def motion_at_time(self, lt):
        """(x, y, escala) no tempo lt (s desde o início do clipe)."""
        if not self.keyframes:
            return self.x, self.y, self.scale
        return tuple(interp(self.keyframes, f, lt, self.ease) for f in ("x", "y", "scale"))

    def motion_at(self, frac):
        return self.motion_at_time(frac * self.duration)

    def volume_at(self, lt):
        if not self.vol_keys:
            return self.volume
        return interp(self.vol_keys, "v", lt, self.ease)

    def to_dict(self):
        return dict(self.__dict__)

    @classmethod
    def from_dict(cls, d):
        return _from_dict(cls, d)


def _identity_curve(pts):
    return all(abs(x - y) < 1e-3 for x, y in pts)


def ease_fn(x, ease):
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x) if ease == "smooth" else x


def interp(keys, field, t, ease="linear"):
    """Interpola o campo dos keyframes (ordenados por t) no tempo t."""
    if not keys:
        return 0.0
    if t <= keys[0]["t"]:
        return keys[0][field]
    for a, b in zip(keys, keys[1:]):
        if t < b["t"]:
            span = b["t"] - a["t"]
            f = ease_fn((t - a["t"]) / span, ease) if span > 1e-9 else 1.0
            return a[field] + (b[field] - a[field]) * f
    return keys[-1][field]


def set_key(keys, t, values, tol=0.02):
    """Cria ou atualiza o keyframe no tempo t. Retorna o keyframe."""
    for k in keys:
        if abs(k["t"] - t) <= tol:
            k.update(values)
            return k
    k = dict(t=round(t, 4), **values)
    keys.append(k)
    keys.sort(key=lambda k: k["t"])
    return k


def key_at(keys, t, tol=0.02):
    return next((k for k in keys if abs(k["t"] - t) <= tol), None)


class Title:
    """Texto sobreposto ao vídeo (trilha T)."""

    def __init__(self, start=0.0, duration=TITLE_DEFAULT_DURATION, text="Título",
                 font="Sans Serif", size=0.08, color="#ffffff", bold=True, italic=False,
                 position="center", background="none", fade=0.4, animation="none", id=None):
        self.id = id or new_id()
        self.start = start
        self.duration = duration
        self.text = text
        self.font = font
        self.size = size              # fração da altura do quadro
        self.color = color
        self.bold = bold
        self.italic = italic
        self.position = position      # top | center | lower | bottom
        self.background = background  # none | box | band | shadow
        self.fade = fade
        self.animation = animation    # none | slide_up | slide_left | slide_right | roll

    def to_dict(self):
        return dict(self.__dict__)

    @classmethod
    def from_dict(cls, d):
        return _from_dict(cls, d)


class Project:
    def __init__(self):
        self.media = {}          # id -> MediaItem
        self.storyline = []      # [Clip] trilha principal, magnética
        self.audio = []          # [Clip] trilhas de áudio livres
        self.width = 1920
        self.height = 1080
        self.fps = 30
        self.fade_in = 0.0       # fade do projeto inteiro
        self.fade_out = 0.0
        self.titles = []         # [Title]
        self.overlay = []        # [Clip] trilhas V2..Vn (lane 0 = V2), início livre
        self.video_tracks = 1    # quantas trilhas de sobreposição (V2..)
        self.audio_tracks = AUDIO_LANES
        self.tracks = {}         # "V1"/"V2"/"A1"…: {"mute","solo","lock","height","name"}
        self.ducking = False     # abaixa A1/A2 quando há som na V1
        self.markers = []        # [float]
        self.range_in = None     # intervalo de exportação
        self.range_out = None
        self.path = None
        self.pad_to = 0.0        # usado por subprojetos de prévia (não salvo)
        self.fit_mode = "fit"    # ajuste padrão dos clipes à tela: fit | fill | stretch | blur
        self.sample_rate = 48000
        self.master_gain = 0.0   # dB
        self.loudness = None     # alvo de loudness na exportação (LUFS) ou None
        self.bg_color = "#000000"
        self.multicam = {}       # id -> {"id", "name", "angles": [{"media_id", "shift"}], "audio_angle"}

    # ---------- geometria da linha do tempo ----------
    def storyline_layout(self):
        """Lista de (clip, inicio) com as sobreposições das transições."""
        out, t = [], 0.0
        for i, c in enumerate(self.storyline):
            if i > 0:
                t -= c.transition
            out.append((c, t))
            t += c.duration
        return out

    def storyline_duration(self):
        lay = self.storyline_layout()
        if not lay:
            return 0.0
        c, s = lay[-1]
        return s + c.duration

    def duration(self):
        d = self.storyline_duration()
        for c in self.audio + self.titles + self.overlay:
            d = max(d, c.start + c.duration)
        return max(d, self.pad_to)

    # ---------- trilhas ----------
    def track_names(self):
        """Ordem de cima para baixo: Vn..V2, V1, A1..An."""
        vids = [f"V{i + 2}" for i in reversed(range(self.video_tracks))]
        return vids + ["V1"] + [f"A{i + 1}" for i in range(self.audio_tracks)]

    def track(self, name):
        t = self.tracks.get(name)
        if t is None:
            t = self.tracks[name] = dict(mute=False, solo=False, lock=False, height=1.0, name="")
        return t

    @staticmethod
    def track_of(clip_kind, lane=0):
        return {"story": "V1", "overlay": f"V{lane + 2}", "audio": f"A{lane + 1}"}[clip_kind]

    def clip_track(self, c):
        if c in self.storyline:
            return "V1"
        if c in self.overlay:
            return f"V{c.lane + 2}"
        if c in self.audio:
            return f"A{c.lane + 1}"
        return "T"

    def audible(self, trackname):
        """Considera mudo e solo (só para som)."""
        solos = [n for n, t in self.tracks.items() if t.get("solo")]
        t = self.tracks.get(trackname, {})
        if t.get("mute"):
            return False
        return not solos or trackname in solos

    def visible(self, trackname):
        return not self.tracks.get(trackname, {}).get("mute", False)

    def add_track(self, kind):
        if kind == "video" and self.video_tracks < MAX_TRACKS:
            self.video_tracks += 1
        elif kind == "audio" and self.audio_tracks < MAX_TRACKS:
            self.audio_tracks += 1

    def remove_track(self, name):
        """Remove uma trilha vazia (V2+ ou A1+). Retorna False se tiver clipes."""
        if name.startswith("V") and name != "V1":
            lane = int(name[1:]) - 2
            if any(c.lane == lane for c in self.overlay) or self.video_tracks <= 1:
                return False
            for c in self.overlay:
                if c.lane > lane:
                    c.lane -= 1
            self.video_tracks -= 1
        elif name.startswith("A"):
            lane = int(name[1:]) - 1
            if any(c.lane == lane for c in self.audio) or self.audio_tracks <= 1:
                return False
            for c in self.audio:
                if c.lane > lane:
                    c.lane -= 1
            self.audio_tracks -= 1
        else:
            return False
        # renumera estados das trilhas
        self.tracks = {k: v for k, v in self.tracks.items() if k in self.track_names()}
        return True

    def clip_by_id(self, cid):
        for c in self.storyline + self.audio + self.titles + self.overlay:
            if c.id == cid:
                return c
        return None

    def max_transition(self, index):
        """Maior transição permitida entre storyline[index-1] e storyline[index]."""
        if index <= 0 or index >= len(self.storyline):
            return 0.0
        a, b = self.storyline[index - 1], self.storyline[index]
        lim = min(a.duration, b.duration) / 2.0
        # não pode invadir a transição do outro lado de 'a'
        lim = min(lim, a.duration - a.transition - MIN_CLIP)
        if index + 1 < len(self.storyline):
            lim = min(lim, b.duration - self.storyline[index + 1].transition - MIN_CLIP)
        return max(0.0, lim)

    def clamp_transitions(self):
        for i, c in enumerate(self.storyline):
            if i == 0:
                c.transition = 0.0
            else:
                c.transition = min(c.transition, self.max_transition(i))

    def source_limit(self, clip):
        if isinstance(clip, Title):
            return None
        m = self.media[clip.media_id]
        return None if m.kind == "image" else m.duration

    # ---------- serialização ----------
    def to_dict(self):
        return dict(
            format="directeur-project", version=3,
            settings=dict(width=self.width, height=self.height, fps=self.fps,
                          fade_in=self.fade_in, fade_out=self.fade_out,
                          range_in=self.range_in, range_out=self.range_out,
                          ducking=self.ducking, video_tracks=self.video_tracks,
                          audio_tracks=self.audio_tracks, fit_mode=self.fit_mode,
                          sample_rate=self.sample_rate, master_gain=self.master_gain,
                          loudness=self.loudness, bg_color=self.bg_color),
            tracks=self.tracks,
            multicam=list(self.multicam.values()),
            media=[m.to_dict() for m in self.media.values()],
            storyline=[c.to_dict() for c in self.storyline],
            audio=[c.to_dict() for c in self.audio],
            titles=[t.to_dict() for t in self.titles],
            overlay=[c.to_dict() for c in self.overlay],
            markers=list(self.markers),
        )

    def load_dict(self, d):
        if d.get("format") not in ("directeur-project", "ciseaux-project", "tesoura-project"):
            raise ValueError("Arquivo não é um projeto do Directeur")
        s = d.get("settings", {})
        self.width = int(s.get("width", 1920))
        self.height = int(s.get("height", 1080))
        self.fps = s.get("fps", 30)
        self.fade_in = float(s.get("fade_in", 0))
        self.fade_out = float(s.get("fade_out", 0))
        self.range_in = s.get("range_in")
        self.range_out = s.get("range_out")
        self.media = {m["id"]: _from_dict(MediaItem, m) for m in d.get("media", [])}
        self.storyline = [Clip.from_dict(c) for c in d.get("storyline", [])]
        self.audio = [Clip.from_dict(c) for c in d.get("audio", [])]
        self.titles = [Title.from_dict(t) for t in d.get("titles", [])]
        self.overlay = [Clip.from_dict(c) for c in d.get("overlay", [])]
        self.ducking = bool(s.get("ducking", False))
        self.tracks = dict(d.get("tracks", {}))
        self.multicam = {g["id"]: dict(g) for g in d.get("multicam", [])}
        self.video_tracks = int(s.get("video_tracks", 1))
        self.audio_tracks = int(s.get("audio_tracks", AUDIO_LANES))
        self.fit_mode = s.get("fit_mode", "fit")
        self.sample_rate = int(s.get("sample_rate", 48000))
        self.master_gain = float(s.get("master_gain", 0.0))
        self.loudness = s.get("loudness")
        self.bg_color = s.get("bg_color", "#000000")
        if self.overlay:
            self.video_tracks = max(self.video_tracks, max(c.lane for c in self.overlay) + 1)
        if self.audio:
            self.audio_tracks = max(self.audio_tracks, max(c.lane for c in self.audio) + 1)
        self.markers = sorted(float(x) for x in d.get("markers", []))

    def save(self, path):
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.to_dict(), f, ensure_ascii=False, indent=1)
        os.replace(tmp, path)
        self.path = path

    def load(self, path):
        with open(path, encoding="utf-8") as f:
            self.load_dict(json.load(f))
        self.path = path

    def snapshot(self):
        return copy.deepcopy(self.to_dict())


class History:
    """Desfazer/refazer por instantâneos do projeto."""

    def __init__(self, project, limit=200):
        self.project = project
        self.undo_stack = []
        self.redo_stack = []
        self.limit = limit

    def push(self):
        """Chamar ANTES de modificar o projeto."""
        self.undo_stack.append(self.project.snapshot())
        if len(self.undo_stack) > self.limit:
            self.undo_stack.pop(0)
        self.redo_stack.clear()

    def discard_last(self):
        if self.undo_stack:
            self.undo_stack.pop()

    def _restore(self, snap):
        path = self.project.path
        self.project.load_dict(snap)
        self.project.path = path

    def undo(self):
        if not self.undo_stack:
            return False
        self.redo_stack.append(self.project.snapshot())
        self._restore(self.undo_stack.pop())
        return True

    def redo(self):
        if not self.redo_stack:
            return False
        self.undo_stack.append(self.project.snapshot())
        self._restore(self.redo_stack.pop())
        return True

    def clear(self):
        self.undo_stack.clear()
        self.redo_stack.clear()


# ---------- operações de edição (puras, testáveis) ----------

def make_clip_for_media(media):
    dur = IMAGE_DEFAULT_DURATION if media.kind == "image" else media.duration
    return Clip(media.id, 0.0, max(dur, MIN_CLIP))


def storyline_index_at(project, t):
    """Índice de inserção na trilha principal para um tempo t."""
    for i, (c, s) in enumerate(project.storyline_layout()):
        if t < s + c.duration / 2.0:
            return i
    return len(project.storyline)


def blade(project, t, only_storyline=False):
    """Corta todo clipe sob o tempo t. Retorna o número de cortes."""
    cuts = 0
    for i, (c, s) in enumerate(project.storyline_layout()):
        if s + MIN_CLIP < t < s + c.duration - MIN_CLIP:
            off = (t - s) * c.speed
            right = Clip.from_dict({**c.to_dict(), "id": new_id(), "src_in": c.src_in + off,
                                    "transition": 0.0})
            right.fade_out, c.fade_out = c.fade_out, 0.0
            right.fade_in = 0.0
            c.src_out = c.src_in + off
            project.storyline.insert(i + 1, right)
            # a transição do próximo clipe continua válida? ajustar
            cuts += 1
            break
    if only_storyline:
        project.clamp_transitions()
        return cuts
    for c in list(project.audio) + list(project.overlay):
        if c.start + MIN_CLIP < t < c.start + c.duration - MIN_CLIP:
            off = (t - c.start) * c.speed
            right = Clip.from_dict({**c.to_dict(), "id": new_id(), "src_in": c.src_in + off,
                                    "start": t, "fade_in": 0.0})
            c.src_out = c.src_in + off
            c.fade_out = 0.0
            right.animate = c.animate = False
            (project.overlay if c in project.overlay else project.audio).append(right)
            cuts += 1
    for ti in list(project.titles):
        if ti.start + MIN_CLIP < t < ti.start + ti.duration - MIN_CLIP:
            right = Title.from_dict({**ti.to_dict(), "id": new_id(), "start": t,
                                     "duration": ti.start + ti.duration - t})
            ti.duration = t - ti.start
            project.titles.append(right)
            cuts += 1
    project.clamp_transitions()
    return cuts


def delete_clip(project, cid):
    for lst in (project.storyline, project.audio, project.titles, project.overlay):
        for c in lst:
            if c.id == cid:
                lst.remove(c)
                project.clamp_transitions()
                return True
    return False


def detach_audio(project, cid):
    """Copia o áudio de um clipe da V1 para uma trilha de áudio e silencia o original."""
    for c, s in project.storyline_layout():
        if c.id == cid:
            m = project.media[c.media_id]
            if not m.has_audio:
                return None
            used = {a.lane for a in project.audio
                    if a.start < s + c.duration and a.start + a.duration > s}
            lane = next((i for i in range(project.audio_tracks) if i not in used), None)
            if lane is None:
                project.add_track("audio")
                lane = project.audio_tracks - 1
            a = Clip.from_dict({**c.to_dict(), "id": new_id(), "start": s, "lane": lane,
                                "transition": 0.0})
            c.volume = 0.0
            project.audio.append(a)
            return a
    return None


def toggle_marker(project, t, tol=0.05):
    for m in project.markers:
        if abs(m - t) <= tol:
            project.markers.remove(m)
            return False
    project.markers.append(round(t, 4))
    project.markers.sort()
    return True


# ---------- trechos para a prévia renderizada ----------

SEGMENT_MAX = 6.0


def segment_bounds(project):
    """Divide a linha do tempo em trechos que não cortam transições nem fades do projeto.
    Os pontos seguem os cortes da V1, para que editar um trecho não invalide os outros."""
    total = project.duration()
    if total <= 0:
        return []
    forbidden = []
    lay = project.storyline_layout()
    for c, s in lay:
        if c.transition > 0:
            forbidden.append((s - 0.02, s + c.transition + 0.02))
    if project.fade_in > 0:
        forbidden.append((0.0, project.fade_in + 0.02))
    if project.fade_out > 0:
        forbidden.append((total - project.fade_out - 0.02, total))
    cuts = []
    for i, (c, s) in enumerate(lay):
        a = s + c.transition + 0.05 if (i and c.transition > 0) else (s if i else 0.0)
        b = lay[i + 1][1] if i + 1 < len(lay) else s + c.duration
        cuts.append(a)
        n = int((b - a) // SEGMENT_MAX)
        for k in range(1, n + 1):
            if b - (a + k * SEGMENT_MAX) > 1.0:
                cuts.append(a + k * SEGMENT_MAX)
    t = project.storyline_duration()
    while t < total:
        cuts.append(t)
        t += SEGMENT_MAX
    cuts.append(total)
    pts = []
    for x in sorted(set(round(v, 4) for v in cuts)):
        if x <= 0 or x >= total:
            continue
        if any(a < x < b for a, b in forbidden):
            continue
        if pts and x - pts[-1] < 0.5:
            continue
        pts.append(x)
    bounds = [0.0] + pts + [total]
    if len(bounds) > 2 and bounds[-1] - bounds[-2] < 0.5:
        bounds.pop(-2)
    return list(zip(bounds, bounds[1:]))


def _trim_keys(keys, head, length):
    if not keys:
        return []
    out = []
    fields = [f for f in keys[0] if f != "t"]
    pts = sorted({0.0, length} | {k["t"] - head for k in keys if 0 < k["t"] - head < length})
    for t in pts:
        out.append(dict(t=round(t, 4), **{f: interp(keys, f, t + head, "linear") for f in fields}))
    return out


def subproject(project, a, b):
    """Projeto equivalente ao trecho [a, b), deslocado para começar em 0."""
    sub = Project()
    sub.media = project.media
    sub.width, sub.height, sub.fps = project.width, project.height, project.fps
    sub.ducking = project.ducking
    sub.fit_mode, sub.sample_rate, sub.bg_color = project.fit_mode, project.sample_rate, project.bg_color
    sub.master_gain, sub.loudness = project.master_gain, None   # loudness da mixagem só na exportação
    sub.tracks = project.tracks
    sub.multicam = project.multicam
    sub.video_tracks, sub.audio_tracks = project.video_tracks, project.audio_tracks
    total = project.duration()
    sub.fade_in = project.fade_in if a <= 1e-6 else 0.0
    sub.fade_out = project.fade_out if b >= total - 1e-6 else 0.0
    sub.pad_to = b - a

    def cut(c, s):
        e = s + c.duration
        head, tail = max(0.0, a - s), max(0.0, e - b)
        n = Clip.from_dict(copy.deepcopy(c.to_dict()))
        lim = project.source_limit(c)
        sp = c.speed if lim is not None else 1.0
        if lim is None:
            n.src_in, n.src_out = 0.0, c.duration - head - tail
        elif c.reverse:
            n.src_out = c.src_out - head * sp
            n.src_in = c.src_in + tail * sp
        else:
            n.src_in = c.src_in + head * sp
            n.src_out = c.src_out - tail * sp
        if head > 0:
            n.fade_in = 0.0
        if tail > 0:
            n.fade_out = 0.0
        if c.keyframes:
            ks = _trim_keys(c.keyframes, head, n.duration)
            n.keyframes = ks
        if c.vol_keys:
            n.vol_keys = _trim_keys(c.vol_keys, head, n.duration)
        return n, max(s, a) - a, head

    for i, (c, s) in enumerate(project.storyline_layout()):
        if s < b - 1e-6 and s + c.duration > a + 1e-6:
            n, ns, head = cut(c, s)
            if head > 0 or not sub.storyline:
                n.transition = 0.0
            sub.storyline.append(n)
    for c in project.audio + project.overlay:
        if c.start < b - 1e-6 and c.start + c.duration > a + 1e-6:
            n, ns, head = cut(c, c.start)
            n.start = ns
            (sub.overlay if c in project.overlay else sub.audio).append(n)
    for ti in project.titles:
        if ti.start < b - 1e-6 and ti.start + ti.duration > a + 1e-6:
            n = Title.from_dict(copy.deepcopy(ti.to_dict()))
            n.start = max(ti.start, a) - a
            n.duration = min(ti.start + ti.duration, b) - max(ti.start, a)
            n.cut_in = ti.start < a
            n.cut_out = ti.start + ti.duration > b
            sub.titles.append(n)
    return sub


# ---------- formatos de tela ----------
CANVAS_PRESETS = [
    # (grupo, nome, largura, altura)
    ("Horizontal 16:9", "4K UHD 3840×2160", 3840, 2160),
    ("Horizontal 16:9", "QHD 2560×1440", 2560, 1440),
    ("Horizontal 16:9", "Full HD 1920×1080", 1920, 1080),
    ("Horizontal 16:9", "HD 1280×720", 1280, 720),
    ("Horizontal 16:9", "SD 854×480", 854, 480),
    ("Cinema", "DCI 4K 4096×2160 (17:9)", 4096, 2160),
    ("Cinema", "DCI 2K 2048×1080 (17:9)", 2048, 1080),
    ("Cinema", "Panorâmico 2,39:1 3840×1608", 3840, 1608),
    ("Cinema", "Panorâmico 2,39:1 1920×804", 1920, 804),
    ("Cinema", "Ultrawide 21:9 2560×1080", 2560, 1080),
    ("Clássico", "4:3 1440×1080", 1440, 1080),
    ("Clássico", "4:3 1024×768", 1024, 768),
    ("Clássico", "4:3 640×480", 640, 480),
    ("Clássico", "3:2 1620×1080", 1620, 1080),
    ("Vertical 9:16", "Vertical 4K 2160×3840", 2160, 3840),
    ("Vertical 9:16", "Vertical Full HD 1080×1920", 1080, 1920),
    ("Vertical 9:16", "Vertical HD 720×1280", 720, 1280),
    ("Vertical", "Retrato 4:5 1080×1350", 1080, 1350),
    ("Vertical", "Retrato 3:4 1080×1440", 1080, 1440),
    ("Vertical", "Retrato 2:3 1080×1620", 1080, 1620),
    ("Quadrado 1:1", "Quadrado 2160×2160", 2160, 2160),
    ("Quadrado 1:1", "Quadrado 1080×1080", 1080, 1080),
    ("Quadrado 1:1", "Quadrado 720×720", 720, 720),
]
FPS_PRESETS = [23.976, 24, 25, 29.97, 30, 48, 50, 59.94, 60, 100, 120]
FIT_MODES = [("fit", "Encaixar (tarjas)"), ("fill", "Preencher (cortar)"), ("stretch", "Esticar"),
             ("blur", "Fundo desfocado")]


def orientation(w, h):
    r = w / float(h or 1)
    return "vertical" if r < 0.95 else ("quadrado" if r <= 1.05 else "horizontal")


def aspect_label(w, h):
    from math import gcd
    g = gcd(int(w), int(h)) or 1
    a, b = int(w) // g, int(h) // g
    known = {(16, 9): "16:9", (9, 16): "9:16", (4, 3): "4:3", (3, 4): "3:4", (1, 1): "1:1", (4, 5): "4:5",
             (2, 3): "2:3", (3, 2): "3:2", (256, 135): "17:9", (64, 27): "21:9", (12, 5): "2,4:1"}
    if (a, b) in known:
        return known[(a, b)]
    r = w / float(h)
    return f"{r:.2f}:1"


# ---------- multicâmera (vinda da linha 0.5.0 de 07/12) ----------

def mc_angles(project, c):
    g = project.multicam.get(getattr(c, "mc_group", "") or "")
    return g["angles"] if g else []


def make_multicam(project, media_ids, shifts, name="Multicâmera", audio_angle=0):
    """Cria um grupo multicâmera. shifts[k]: tempo do grupo = tempo da mídia k + shift."""
    gid = new_id()
    base = min(shifts)
    angles = [dict(media_id=m, shift=round(s - base, 4)) for m, s in zip(media_ids, shifts)]
    project.multicam[gid] = dict(id=gid, name=name, angles=angles, audio_angle=audio_angle)
    return gid


def multicam_clip(project, gid, angle=0):
    """Clipe da V1 que cobre o trecho em que o ângulo escolhido existe."""
    g = project.multicam[gid]
    a = g["angles"][angle]
    m = project.media[a["media_id"]]
    return Clip(m.id, 0.0, max(m.duration, MIN_CLIP), mc_group=gid, mc_angle=angle)


def angle_range(project, c, angle):
    """(src_in, src_out) do clipe c se ele trocasse para o ângulo dado, ou None se não couber."""
    angs = mc_angles(project, c)
    if not angs or not (0 <= angle < len(angs)):
        return None
    cur, new = angs[c.mc_angle], angs[angle]
    delta = cur["shift"] - new["shift"]
    ni, no = c.src_in + delta, c.src_out + delta
    m = project.media.get(new["media_id"])
    if m is None or ni < -1e-3 or no > m.duration + 1e-3:
        return None
    return max(0.0, ni), min(m.duration, no)


def switch_angle(project, c, angle):
    r = angle_range(project, c, angle)
    if r is None:
        return False
    c.src_in, c.src_out = r
    c.media_id = mc_angles(project, c)[angle]["media_id"]
    c.mc_angle = angle
    c.track = []          # o rastreamento era da imagem do outro ângulo
    return True


def cut_to_angle(project, t, angle):
    """Corta a V1 em t e põe o pedaço da direita no ângulo dado (edição ao vivo)."""
    lay = project.storyline_layout()
    hit = next(((c, s) for c, s in lay if s - 1e-6 <= t < s + c.duration and c.mc_group), None)
    if hit is None:
        return None
    c, s = hit
    if t - s > MIN_CLIP:
        blade(project, t, only_storyline=True)
        lay = project.storyline_layout()
        c = next(cc for cc, ss in lay if abs(ss - t) < 1e-3 and cc.mc_group)
    if c.mc_angle == angle:
        return c
    if angle_range(project, c, angle) is None and not c.reverse:
        # o ângulo novo acaba antes do clipe: corta onde ele acaba e troca só o começo
        angs = mc_angles(project, c)
        if not (0 <= angle < len(angs)):
            return None
        delta = angs[c.mc_angle]["shift"] - angs[angle]["shift"]
        m = project.media.get(angs[angle]["media_id"])
        if m is None or c.src_in + delta < -1e-3:
            return None
        cover = (m.duration - delta - c.src_in) / (c.speed or 1.0)
        if cover < MIN_CLIP:
            return None
        start = dict((x.id, st) for x, st in project.storyline_layout())[c.id]
        blade(project, start + cover - 1e-4, only_storyline=True)
    return c if switch_angle(project, c, angle) else None


def clip_audio_source(project, c):
    """(MediaItem, src_in) de onde vem o som de um clipe (multicâmera usa o ângulo de áudio)."""
    m = project.media[c.media_id]
    g = project.multicam.get(c.mc_group or "")
    if not g:
        return m, c.src_in
    aa = g.get("audio_angle", -1)
    if aa is None or aa < 0 or aa >= len(g["angles"]) or aa == c.mc_angle:
        return m, c.src_in
    cur, au = g["angles"][c.mc_angle], g["angles"][aa]
    am = project.media.get(au["media_id"])
    if am is None or not am.has_audio:
        return m, c.src_in
    a_in = c.src_in + cur["shift"] - au["shift"]
    # o ângulo do som não cobre este trecho (começou depois ou acabou antes): usa o som do próprio ângulo
    if a_in < -1e-3 or a_in + c.span > am.duration - 0.02:
        return m, c.src_in
    return am, max(0.0, a_in)


# ---------- rastreamento de movimento ----------

def track_at(c, src_t):
    """Centro (x, y) do rastreamento no tempo da fonte."""
    if not c.track:
        return None
    return interp(c.track, "x", src_t), interp(c.track, "y", src_t)


def source_time(c, lt):
    """Tempo na fonte para o tempo lt (s desde o início do clipe na linha do tempo)."""
    return (c.src_out - lt * c.speed) if c.reverse else (c.src_in + lt * c.speed)


def source_to_frame(media, project, c, x, y):
    """Converte um ponto normalizado da fonte para o quadro do projeto, conforme o enquadramento."""
    if c.hflip:
        x = 1 - x
    if c.vflip:
        y = 1 - y
    mw = (media.width or project.width) * (getattr(media, "sar", 1.0) or 1.0)
    mh = media.height or project.height
    ar_s, ar_o = mw / mh, project.width / project.height
    fit = c.fit or project.fit_mode
    if fit == "stretch":
        return x, y
    fill = fit == "fill"
    if (ar_s >= ar_o) != fill:      # sobra na vertical (tarjas em cima e embaixo) ou corte nas laterais
        y = 0.5 + (y - 0.5) * ar_o / ar_s
    else:
        x = 0.5 + (x - 0.5) * ar_s / ar_o
    return x, y


def simplify_keys(keys, fields=("x", "y"), tol=0.004):
    """Ramer-Douglas-Peucker: tira keyframes que a interpolação linear já reproduz."""
    if len(keys) <= 2:
        return list(keys)

    def err(a, b, k):
        span = b["t"] - a["t"]
        u = (k["t"] - a["t"]) / span if span > 1e-9 else 0.0
        return max(abs(k[f] - (a[f] + (b[f] - a[f]) * u)) for f in fields)
    keep = {0, len(keys) - 1}
    stack = [(0, len(keys) - 1)]
    while stack:
        i, j = stack.pop()
        if j - i < 2:
            continue
        e, idx = max((err(keys[i], keys[j], keys[k]), k) for k in range(i + 1, j))
        if e > tol:
            keep.add(idx)
            stack += [(i, idx), (idx, j)]
    return [keys[k] for k in sorted(keep)]


def follow_track(project, overlay_clip, source_clip, step=0.1):
    """Gera keyframes para o clipe de sobreposição seguir o rastreamento de um clipe da V1."""
    lay = dict((c.id, s) for c, s in project.storyline_layout())
    if source_clip.id not in lay or not source_clip.track:
        return 0
    s0 = lay[source_clip.id]
    m = project.media[source_clip.media_id]
    x0, y0, sc = overlay_clip.motion_at_time(0.0)
    a = max(0.0, s0 - overlay_clip.start)
    b = min(overlay_clip.duration, s0 + source_clip.duration - overlay_clip.start)
    if b - a < MIN_CLIP:
        return 0
    keys = []
    n = max(1, int((b - a) / step))
    for k in range(n + 1):
        lt_o = a + (b - a) * k / n
        lt_v = overlay_clip.start + lt_o - s0
        st = source_time(source_clip, lt_v)
        x, y = track_at(source_clip, st)
        fx, fy = source_to_frame(m, project, source_clip, x, y)
        keys.append(dict(t=round(lt_o, 4), x=round(2 * fx - 1, 5), y=round(2 * fy - 1, 5), scale=sc))
    overlay_clip.keyframes = simplify_keys(keys, tol=0.006)
    overlay_clip.ease = "linear"
    return len(overlay_clip.keyframes)
