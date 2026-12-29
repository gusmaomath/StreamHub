"""Saída de som e microfone padrão do Windows: lista os aparelhos e alterna entre dois."""
import ctypes
import re
import time
from ctypes import wintypes as W

from mic import _chamar, _guid, _soltar

P = ctypes.c_void_p
SAIDA, ENTRADA = 0, 1
_cache = {}  # fluxo -> (quando, lista, id do padrão)


class _Chave(ctypes.Structure):
    _fields_ = [("fmtid", ctypes.c_byte * 16), ("pid", W.DWORD)]


class _Variante(ctypes.Structure):
    _fields_ = [("vt", W.USHORT), ("r", W.USHORT * 3), ("texto", P), ("resto", P)]


def _ole():
    ole = ctypes.OleDLL("ole32")
    try:
        ole.CoInitializeEx(None, 0)
    except OSError:
        pass
    ole.CoTaskMemFree.argtypes = [P]
    ole.CoTaskMemFree.restype = None
    return ole


def _enumerador(ole):
    lista = P()
    ole.CoCreateInstance(_guid("BCDE0395-E52F-467C-8E3D-C4579291692E"), None, 23,
                         _guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), ctypes.byref(lista))
    return lista


def _id(ole, aparelho):
    texto = P()
    _chamar(aparelho, 5, ctypes.byref(texto), tipos=(P,))
    try:
        return ctypes.wstring_at(texto)
    finally:
        ole.CoTaskMemFree(texto)


def _nome(ole, aparelho):
    loja, valor = P(), _Variante()
    _chamar(aparelho, 4, 0, ctypes.byref(loja), tipos=(W.DWORD, P))
    try:
        chave = _Chave(_guid("a45c254e-df1c-4efd-8020-67d146a850e0"), 14)  # nome que o Windows mostra
        _chamar(loja, 5, ctypes.byref(chave), ctypes.byref(valor), tipos=(P, P))
        return ctypes.wstring_at(valor.texto) if valor.vt == 31 and valor.texto else "Sem nome"
    finally:
        ole.PropVariantClear(ctypes.byref(valor))
        _soltar(loja)


def _ler(fluxo):
    ole = _ole()
    enum = _enumerador(ole)
    colecao, achados, padrao = P(), [], ""
    try:
        _chamar(enum, 3, fluxo, 1, ctypes.byref(colecao), tipos=(ctypes.c_int, W.DWORD, P))
        quantos = ctypes.c_uint()
        _chamar(colecao, 3, ctypes.byref(quantos), tipos=(P,))
        for i in range(quantos.value):
            aparelho = P()
            _chamar(colecao, 4, i, ctypes.byref(aparelho), tipos=(ctypes.c_uint, P))
            try:
                achados.append({"id": _id(ole, aparelho), "nome": _nome(ole, aparelho)})
            finally:
                _soltar(aparelho)
        atual = P()
        try:
            _chamar(enum, 4, fluxo, 0, ctypes.byref(atual), tipos=(ctypes.c_int, ctypes.c_int, P))
            padrao = _id(ole, atual)
        except OSError:
            pass
        finally:
            _soltar(atual)
    finally:
        _soltar(colecao)
        _soltar(enum)
    return achados, padrao


def aparelhos(fluxo):
    """([{id, nome}], id do padrão). Guardado por um instante."""
    quando, lista, padrao = _cache.get(fluxo, (0, [], ""))
    if time.time() - quando >= 1.5:
        try:
            lista, padrao = _ler(fluxo)
        except OSError:
            lista, padrao = [], ""
        _cache[fluxo] = time.time(), lista, padrao
    return lista, padrao


def definir(ident):
    """Torna o aparelho o padrão para tudo (inclusive chamadas)."""
    ole = _ole()
    politica = P()
    # interface que o próprio painel de som do Windows usa
    ole.CoCreateInstance(_guid("870af99c-171d-4f9e-af0d-e63df40c2bc9"), None, 23,
                         _guid("f8679f50-850a-41cf-9c72-430f290290c8"), ctypes.byref(politica))
    try:
        for funcao in (0, 1, 2):
            _chamar(politica, 13, ident, funcao, tipos=(W.LPCWSTR, ctypes.c_int))
    finally:
        _soltar(politica)
    _cache.clear()


def fluxo_de(tipo):
    return ENTRADA if tipo == "audio.mic" else SAIDA


def curto(nome):
    """'Alto-falantes (Realtek Audio)' -> 'Alto-falantes'; 'Fone (G733 ...)' -> 'G733 ...'."""
    achado = re.fullmatch(r"(.*?)\s*\((.*)\)\s*", nome)
    if not achado:
        return nome[:14]
    generico = re.match(r"(?i)(alto-falantes?|speakers?|microfone|microphone|fones?|headphones?|headset)", achado[1])
    return re.sub(r"^\d+-\s*", "", achado[2] if generico else achado[1])[:14]


def proximo(escolha, atual):
    """`escolha` é "idA|idB": devolve o que não está em uso."""
    a, _, b = escolha.partition("|")
    if not a or not b or a == b:
        raise ValueError("escolha dois aparelhos diferentes no painel da tecla")
    return b if atual == a else a


def alternar(tipo, escolha):
    lista, atual = aparelhos(fluxo_de(tipo))
    alvo = proximo(escolha, atual)
    nomes = {x["id"]: x["nome"] for x in lista}
    if alvo not in nomes:
        raise ValueError("o outro aparelho está desligado ou desconectado")
    definir(alvo)
    return nomes[alvo]


def valor(tipo):
    """(nome curto do que está em uso, símbolo)."""
    lista, atual = aparelhos(fluxo_de(tipo))
    nome = next((x["nome"] for x in lista if x["id"] == atual), "")
    if not nome:
        return "—", "mic" if tipo == "audio.mic" else "caixa"
    if tipo == "audio.mic":
        return curto(nome), "mic"
    fone = re.search(r"(?i)fone|headphone|headset|earphone|buds|airpods", nome)
    return curto(nome), "fone" if fone else "caixa"
