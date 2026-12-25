"""Importação e exportação de legendas no formato SubRip (.srt)."""
import re

from .model import Title

_TIME = re.compile(r"(\d+):(\d{1,2}):(\d{1,2})[,.](\d{1,3})")


def _t(s):
    m = _TIME.search(s)
    if not m:
        raise ValueError(f"tempo inválido: {s!r}")
    h, mi, se, ms = m.groups()
    return int(h) * 3600 + int(mi) * 60 + int(se) + int(ms.ljust(3, "0")) / 1000.0


def _fmt(t):
    t = max(0.0, t)
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def parse(text):
    """Retorna [(início, fim, texto)]."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").lstrip("﻿")
    out = []
    for block in re.split(r"\n\s*\n", text.strip()):
        lines = [l for l in block.split("\n")]
        idx = next((i for i, l in enumerate(lines) if "-->" in l), None)
        if idx is None:
            continue
        a, b = lines[idx].split("-->", 1)
        body = "\n".join(lines[idx + 1:]).strip()
        body = re.sub(r"</?[^>]+>", "", body)      # remove <i>, <b>, <font ...>
        body = re.sub(r"\{\\[^}]*\}", "", body)    # remove {\an8} etc.
        if body:
            out.append((_t(a), _t(b), body))
    return out


def to_titles(entries, offset=0.0):
    titles = []
    for a, b, txt in entries:
        if b - a < 0.05:
            continue
        titles.append(Title(start=a + offset, duration=b - a, text=txt, position="bottom",
                            background="box", size=0.055, bold=False, fade=0.1))
    return titles


def from_titles(titles):
    """Gera o texto .srt a partir dos títulos (ordenados por início)."""
    out = []
    for n, t in enumerate(sorted(titles, key=lambda x: x.start), 1):
        if not t.text.strip():
            continue
        out.append(f"{n}\n{_fmt(t.start)} --> {_fmt(t.start + t.duration)}\n{t.text.strip()}\n")
    return "\n".join(out)


def read_file(path):
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            with open(path, encoding=enc) as f:
                return parse(f.read())
        except UnicodeDecodeError:
            continue
    raise ValueError("Codificação do arquivo não reconhecida")
