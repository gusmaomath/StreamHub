"""Liga e desliga o microfone do Windows (Core Audio), valendo para qualquer programa."""
import ctypes
import time
import uuid
from ctypes import wintypes as W

_cache = [0.0, None]  # quando leu, está mudo


def _guid(texto):
    return (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID(texto).bytes_le)


def _chamar(objeto, posicao, *argumentos, tipos=()):
    """Chama o método de um objeto COM pela posição na tabela."""
    tabela = ctypes.cast(objeto, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    funcao = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *tipos)(tabela[posicao])
    codigo = funcao(objeto, *argumentos)
    if codigo < 0:
        raise OSError(f"microfone: erro {codigo & 0xFFFFFFFF:08X}")


def _soltar(objeto):
    if objeto:
        tabela = ctypes.cast(objeto, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        ctypes.WINFUNCTYPE(W.ULONG, ctypes.c_void_p)(tabela[2])(objeto)


def _microfones(usar):
    """Aplica `usar` ao microfone padrão e ao de chamadas (podem ser diferentes)."""
    ole = ctypes.OleDLL("ole32")
    try:
        ole.CoInitializeEx(None, 0)
    except OSError:
        pass  # a thread já usa COM de outro jeito
    lista = ctypes.c_void_p()
    ole.CoCreateInstance(_guid("BCDE0395-E52F-467C-8E3D-C4579291692E"), None, 23,
                         _guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), ctypes.byref(lista))
    resultados = []
    try:
        for funcao in (2, 0):  # comunicações primeiro: é o que as chamadas usam
            aparelho, volume = ctypes.c_void_p(), ctypes.c_void_p()
            try:
                _chamar(lista, 4, 1, funcao, ctypes.byref(aparelho),
                        tipos=(ctypes.c_int, ctypes.c_int, ctypes.c_void_p))
                _chamar(aparelho, 3, _guid("5CDF2C82-841E-4546-9722-0CF74078229A"), 23, None, ctypes.byref(volume),
                        tipos=(ctypes.c_void_p, W.DWORD, ctypes.c_void_p, ctypes.c_void_p))
                resultados.append(usar(volume))
            finally:
                _soltar(volume)
                _soltar(aparelho)
    finally:
        _soltar(lista)
    return resultados


def _ler(volume):
    estado = W.BOOL()
    _chamar(volume, 15, ctypes.byref(estado), tipos=(ctypes.c_void_p,))
    return bool(estado.value)


def mudo():
    """True/False, ou None se não houver microfone."""
    if time.time() - _cache[0] >= 0.5:
        try:
            _cache[1] = _microfones(_ler)[0]
        except (OSError, IndexError):
            _cache[1] = None
        _cache[0] = time.time()
    return _cache[1]


def definir(estado):
    _microfones(lambda v: _chamar(v, 14, int(estado), None, tipos=(W.BOOL, ctypes.c_void_p)))
    _cache[0], _cache[1] = time.time(), bool(estado)


def alternar():
    _cache[0] = 0
    atual = mudo()
    if atual is None:
        raise OSError("nenhum microfone encontrado")
    definir(not atual)
