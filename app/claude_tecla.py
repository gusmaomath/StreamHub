"""Teclas que levam o texto selecionado para uma conversa nova no claude.ai.

Não usa chave de API: abre o site, onde você já está conectado.
"""
import ctypes
import idioma
import time
import urllib.parse
from ctypes import wintypes as W

PEDIDOS = {
    "claude.explicar": "Explique de forma simples e direta:",
    "claude.traduzir": "Traduza para português; se já estiver em português, traduza para inglês:",
    "claude.corrigir": "Corrija a ortografia e a gramática, mantendo o meu jeito de escrever. Devolva só o texto corrigido:",
    "claude.resumir": "Resuma em poucos tópicos:",
}


def ler_area():
    u, k = ctypes.windll.user32, ctypes.windll.kernel32
    u.GetClipboardData.restype = k.GlobalLock.restype = ctypes.c_void_p
    k.GlobalLock.argtypes = k.GlobalUnlock.argtypes = [ctypes.c_void_p]
    for _ in range(10):
        if u.OpenClipboard(None):
            break
        time.sleep(0.03)
    else:
        return ""
    try:
        bloco = u.GetClipboardData(13)
        ponteiro = bloco and k.GlobalLock(bloco)
        if not ponteiro:
            return ""
        texto = ctypes.wstring_at(ponteiro)
        k.GlobalUnlock(bloco)
        return texto
    finally:
        u.CloseClipboard()


def escrever_area(texto):
    u, k = ctypes.windll.user32, ctypes.windll.kernel32
    k.GlobalAlloc.restype = k.GlobalLock.restype = ctypes.c_void_p
    k.GlobalAlloc.argtypes = [W.UINT, ctypes.c_size_t]
    k.GlobalLock.argtypes = k.GlobalUnlock.argtypes = [ctypes.c_void_p]
    u.SetClipboardData.argtypes = [W.UINT, ctypes.c_void_p]
    dados = ctypes.create_unicode_buffer(texto)
    if not u.OpenClipboard(None):
        raise OSError("não consegui usar a área de transferência")
    try:
        u.EmptyClipboard()
        bloco = k.GlobalAlloc(0x0002, ctypes.sizeof(dados))
        ctypes.memmove(k.GlobalLock(bloco), dados, ctypes.sizeof(dados))
        k.GlobalUnlock(bloco)
        u.SetClipboardData(13, bloco)
    finally:
        u.CloseClipboard()


def selecao(teclar):
    """O texto selecionado, ou "" se nada foi copiado agora.

    Usa Ctrl+Insert: copia como Ctrl+C, mas não interrompe programas no terminal.
    """
    u = ctypes.windll.user32
    antes = u.GetClipboardSequenceNumber()
    teclar([0x11, 0x2D])
    for _ in range(20):
        time.sleep(0.02)
        if u.GetClipboardSequenceNumber() != antes:
            return ler_area().strip()
    return ""  # nunca envia o que já estava copiado antes


def perguntar(instrucao, teclar, abrir):
    """Abre a conversa. Devolve um aviso se o texto precisar ser colado à mão."""
    texto = selecao(teclar)
    pedido = f"{idioma.t(instrucao.strip())}\n\n{texto}".strip()
    endereco = "https://claude.ai/new"
    if not pedido:
        abrir(endereco)
        return ""
    completo = f"{endereco}?q={urllib.parse.quote(pedido)}"
    if len(completo) <= 2000:
        abrir(completo)
        return ""
    escrever_area(pedido)
    abrir(endereco)
    return "Texto grande: cole na conversa com Ctrl+V"
