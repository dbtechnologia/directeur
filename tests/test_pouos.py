"""Testes de integração com o pouOS.

1. Edição de 32 bits (pouOS Légère): o sistema expõe o PyQt5 com o nome PyQt6. O Directeur precisa
   reconhecer a camada e usar a API do PyQt5, senão perde o player da prévia.
2. Caches de sistema (cache-sistema): só valem para o mesmo executável do FFmpeg."""
import os
import subprocess
import sys

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(AQUI)


def rodar(codigo, extra_path=""):
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen",
               PYTHONPATH=os.pathsep.join(p for p in (extra_path, RAIZ) if p))
    env.pop("DIRECTEUR_QT", None)
    r = subprocess.run([sys.executable, "-c", codigo], capture_output=True, text=True, env=env, timeout=120)
    assert r.returncode == 0, r.stderr[-2000:]
    return r.stdout.strip()


def main():
    shim = os.path.join(AQUI, "pouos-i386-shim")
    out = rodar("from directeur import qt; from directeur.qt import MediaPlayer; MediaPlayer().setVolume(50);"
                "print(qt.API, qt.QT6, qt.HAVE_MULTIMEDIA)", shim)
    assert out == "PyQt5 False True", out
    # sem a camada, o padrão continua sendo o PyQt6 quando ele existe
    try:
        import PyQt6.QtWidgets  # noqa: F401
        out = rodar("from directeur import qt; print(qt.API)")
        assert out == "PyQt6", out
    except ImportError:
        pass
    # cache de sistema com chave de outro FFmpeg é ignorado (nada de filtros errados)
    out = rodar("import directeur.media as m, json, os, tempfile;"
                "d = tempfile.mkdtemp(); p = os.path.join(d, 'ffmpeg.json');"
                "json.dump({'chave': '1:1', 'major': 1, 'filtros': ['nada']}, open(p, 'w'));"
                "m.system_cache = lambda n: os.path.join(d, n);"
                "print(m.ffmpeg_major() > 1, 'scale' in m.ffmpeg_filters())")
    assert out == "True True", out
    print("OK pouOS — camada PyQt6→PyQt5 do i386 reconhecida; caches de sistema só valem para o mesmo FFmpeg")


if __name__ == "__main__":
    main()
