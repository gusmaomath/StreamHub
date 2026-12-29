"""Volume e mudo de cada programa (o misturador do Windows)."""
import ctypes
import re
import time
from ctypes import wintypes as W
from pathlib import Path

import extras
from mic import _chamar, _guid, _soltar

_cache = [0.0, {}]  # quando leu, {exe: (volume 0-100, mudo)}
P = ctypes.c_void_p


def _exe(pid):
    k = ctypes.windll.kernel32
    k.OpenProcess.restype = W.HANDLE
    h = k.OpenProcess(0x1000, False, pid)
    if not h:
        return ""
    texto, tamanho = ctypes.create_unicode_buffer(1024), W.DWORD(1024)
    ok = k.QueryFullProcessImageNameW(W.HANDLE(h), 0, texto, ctypes.byref(tamanho))
    k.CloseHandle(W.HANDLE(h))
    return Path(texto.value).name.lower() if ok else ""


def _pedir(objeto, iid):
    novo = P()
    _chamar(objeto, 0, _guid(iid), ctypes.byref(novo), tipos=(P, P))
    return novo


def _sessoes(usar):
    """Chama usar(exe, volume) para cada programa com som na saída padrão."""
    ole = ctypes.OleDLL("ole32")
    try:
        ole.CoInitializeEx(None, 0)
    except OSError:
        pass
    abertos = []

    def guardar(objeto):
        abertos.append(objeto)
        return objeto

    try:
        lista = guardar(P())
        ole.CoCreateInstance(_guid("BCDE0395-E52F-467C-8E3D-C4579291692E"), None, 23,
                             _guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), ctypes.byref(lista))
        saida = guardar(P())
        _chamar(lista, 4, 0, 1, ctypes.byref(saida), tipos=(ctypes.c_int, ctypes.c_int, P))
        gerente = guardar(P())
        _chamar(saida, 3, _guid("77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F"), 23, None, ctypes.byref(gerente),
                tipos=(P, W.DWORD, P, P))
        todas = guardar(P())
        _chamar(gerente, 5, ctypes.byref(todas), tipos=(P,))
        quantas = ctypes.c_int()
        _chamar(todas, 3, ctypes.byref(quantas), tipos=(P,))
        for i in range(quantas.value):
            sessao = guardar(P())
            _chamar(todas, 4, i, ctypes.byref(sessao), tipos=(ctypes.c_int, P))
            detalhe = guardar(_pedir(sessao, "bfb7ff88-7239-4fc9-8fa2-07c950be9c6d"))
            pid = W.DWORD()
            _chamar(detalhe, 14, ctypes.byref(pid), tipos=(P,))
            nome = _exe(pid.value) if pid.value else ""
            if nome:
                usar(nome, guardar(_pedir(sessao, "87CE5498-68D6-44E5-9215-6DA47EF883D8")))
    finally:
        for objeto in reversed(abertos):
            _soltar(objeto)


def _ler(volume):
    nivel, mudo = ctypes.c_float(), W.BOOL()
    _chamar(volume, 4, ctypes.byref(nivel), tipos=(P,))
    _chamar(volume, 6, ctypes.byref(mudo), tipos=(P,))
    return round(nivel.value * 100), bool(mudo.value)


def programas():
    """{exe: (volume, mudo)} dos programas que têm som agora."""
    if time.time() - _cache[0] >= 0.7:
        achados = {}
        try:
            _sessoes(lambda exe, v: achados.setdefault(exe, _ler(v)))
        except OSError:
            pass
        _cache[0], _cache[1] = time.time(), achados
    return _cache[1]


def alvo(escolha):
    """Nome do executável; vazio quer dizer o programa que está na frente."""
    return escolha.strip().lower() or extras.em_uso()


def mudar(escolha, passo=0, mudo=False):
    """passo em pontos (+5, -5); mudo=True alterna o mudo."""
    exe, achou = alvo(escolha), []

    def aplicar(nome, v):
        if nome != exe:
            return
        nivel, calado = _ler(v)
        if mudo:
            _chamar(v, 5, int(not calado), None, tipos=(W.BOOL, P))
        else:
            _chamar(v, 3, ctypes.c_float(max(0, min(100, nivel + passo)) / 100), None,
                    tipos=(ctypes.c_float, P))
        achou.append(True)

    _sessoes(aplicar)
    _cache[0] = 0
    if not achou:
        raise ValueError(f"{nome_curto(exe) or 'o programa'} não está tocando som")


def nome_curto(exe):
    return re.sub(r"\.exe$", "", exe).replace("-win64-shipping", "")[:11]


def valor(escolha):
    """(texto, legenda) para a tecla."""
    exe = alvo(escolha)
    estado = programas().get(exe)
    if not estado:
        return "—", nome_curto(exe) or "sem som"
    return ("MUDO" if estado[1] else f"{estado[0]}%"), nome_curto(exe)
