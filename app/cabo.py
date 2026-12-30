"""Instala o VB-Cable (VB-Audio, donationware) quando a pessoa pede.

O pacote oficial é baixado de vb-audio.com, conferido e instalado sem alterações, como a
licença permite: https://vb-audio.com/Services/licensing.htm
"""
import ctypes
import io
import os
import platform
import tempfile
import threading
import time
import winreg
import zipfile
from ctypes import wintypes as W
from pathlib import Path

import audio
import microfone
import sensor

PACOTE = ("https://download.vb-audio.com/Download_CABLE/VBCABLE_Driver_Pack46.zip",
          "bc44e8974191a5a2427d6c979e2dab08dbb09925f3f435dfa2f0ba3e45b6eb90")
INSTALADOR = "VBCABLE_Setup_x64.exe"
SERVICO = r"SYSTEM\CurrentControlSet\Services\VBAudioVACMME"
_uma_vez = threading.Lock()


def suportado():
    return platform.machine().upper() in ("AMD64", "X86_64")


def instalado():
    """O driver já está no Windows (o aparelho pode só aparecer depois de reiniciar)."""
    try:  # o arquivo do driver fica no DriverStore; o serviço é o que o registro mostra
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, SERVICO))
        return True
    except OSError:
        return False


def _travar(arquivo):
    """Enquanto o identificador estiver aberto, ninguém troca nem apaga o arquivo."""
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateFileW.restype = W.HANDLE
    k.CreateFileW.argtypes = [W.LPCWSTR, W.DWORD, W.DWORD, ctypes.c_void_p, W.DWORD, W.DWORD, W.HANDLE]
    alca = k.CreateFileW(str(arquivo), 0x80000000, 1, None, 3, 0, None)  # ler; os outros só podem ler
    if alca == W.HANDLE(-1).value:
        raise OSError("não consegui proteger os arquivos baixados")
    return lambda: k.CloseHandle(W.HANDLE(alca))


def _padroes():
    return [audio.aparelhos(f)[1] for f in (audio.SAIDA, audio.ENTRADA)]


def _devolver(antes):
    """O instalador costuma virar o padrão do Windows: volta para os aparelhos de antes."""
    for fluxo, anterior in zip((audio.SAIDA, audio.ENTRADA), antes):
        lista, atual = audio.aparelhos(fluxo)
        if anterior and atual != anterior and any(x["id"] == anterior for x in lista):
            audio.definir(anterior)


def instalar():
    if not suportado():
        raise ValueError("Neste computador, instale pelo site vb-audio.com/Cable")
    if microfone._aparelhos()[1] is not None:
        return  # já está funcionando
    repetir = instalado()  # ficou pela metade: só abre o instalador para a pessoa decidir
    if not _uma_vez.acquire(blocking=False):
        raise OSError("a instalação já está em andamento")
    try:
        with tempfile.TemporaryDirectory(prefix="streamhub-cabo-", ignore_cleanup_errors=True) as pasta:
            conteudo = sensor._baixar(*PACOTE)
            travas = []
            try:
                with zipfile.ZipFile(io.BytesIO(conteudo)) as z:
                    for item in z.infolist():
                        if Path(item.filename).name != item.filename:
                            raise ValueError("pacote inesperado")
                        alvo = Path(pasta) / item.filename
                        alvo.write_bytes(z.read(item))
                        travas.append(_travar(alvo))
                        if alvo.read_bytes() != z.read(item):
                            raise ValueError("um arquivo mudou depois de extraído")
                antes = _padroes()
                programa = Path(pasta) / INSTALADOR
                try:
                    if not repetir:
                        sensor._como_administrador("-i -h", programa)  # sem janelas
                        for _ in range(20):
                            if instalado():
                                break
                            time.sleep(1)
                    if repetir or not instalado():
                        sensor._como_administrador("", programa)  # a pessoa clica em Install Driver
                    if not instalado():
                        raise OSError("o VB-Cable não foi instalado")
                finally:
                    _devolver(antes)
            finally:
                for soltar in travas:
                    soltar()
    finally:
        _uma_vez.release()
