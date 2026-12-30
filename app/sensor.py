"""Temperatura do processador AMD Ryzen, sem outro programa aberto.

Quem lê é o StreamHubTemp.exe (pasta sensor/), pelo driver PawnIO. Ele fica em
Arquivos de Programas, onde só administrador altera, e grava o número num
arquivo que este programa apenas lê: o Stream Hub não roda como administrador.
"""
import ctypes as C
import hashlib
import io
import os
import platform
import re
import sys
import tempfile
import threading
import time
import urllib.request
import zipfile
from ctypes import wintypes as W
from pathlib import Path

PASTA = Path(os.environ.get("ProgramW6432") or os.environ.get("ProgramFiles") or r"C:\Program Files")
DESTINO = PASTA / "Stream Hub Sensor"
LEITOR = (Path(sys._MEIPASS) if getattr(sys, "frozen", False)
          else Path(__file__).parent.parent / "build") / "StreamHubTemp.exe"

# versões fixas e conferidas; o leitor confere de novo antes de usar
PAWNIO = ("https://github.com/namazso/PawnIO.Setup/releases/download/2.2.0/PawnIO_setup.exe",
          "1f519a22e47187f70a1379a48ca604981c4fcf694f4e65b734aaa74a9fba3032")
MODULOS = ("https://github.com/namazso/PawnIO.Modules/releases/download/0.2.12/release_0_2_12.zip",
           "09698897ce19b92f1043a2e322cfcf0b1fe823e0b576971b178a65244fb0af9d")

_uma_vez = threading.Lock()


def suportado(cpu=None):
    """Só AMD das famílias 17h a 1Ah (Ryzen), que é o que o módulo de leitura atende."""
    cpu = platform.processor() if cpu is None else cpu
    familia = re.search(r"Family (\d+)", cpu)
    return "AuthenticAMD" in cpu and bool(familia) and 0x17 <= int(familia.group(1)) <= 0x1A


def instalado():
    return (DESTINO / "StreamHubTemp.exe").is_file()


def ler():
    """Graus, ou None quando o leitor não está instalado ou parou de atualizar."""
    arquivo = DESTINO / "temp.txt"
    try:
        if not -5 < time.time() - arquivo.stat().st_mtime < 15:
            return None
        graus = float(arquivo.read_text(encoding="ascii"))
    except (OSError, ValueError):
        return None
    return graus if 0 < graus < 130 else None


def situacao():
    return {"suportado": suportado(), "instalado": instalado(), "graus": ler()}


def _baixar(url, resumo):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "StreamHub"}), timeout=60) as r:
        dados = r.read(30_000_000)
    if hashlib.sha256(dados).hexdigest() != resumo:
        raise ValueError("o arquivo baixado não confere com o esperado")
    return dados


class _Execucao(C.Structure):
    _fields_ = [("cbSize", W.DWORD), ("fMask", W.ULONG), ("hwnd", W.HWND), ("lpVerb", W.LPCWSTR),
                ("lpFile", W.LPCWSTR), ("lpParameters", W.LPCWSTR), ("lpDirectory", W.LPCWSTR), ("nShow", C.c_int),
                ("hInstApp", W.HINSTANCE), ("lpIDList", C.c_void_p), ("lpClass", W.LPCWSTR), ("hkeyClass", W.HKEY),
                ("dwHotKey", W.DWORD), ("hIcon", W.HANDLE), ("hProcess", W.HANDLE)]


def _como_administrador(argumentos, programa=None):
    """Roda o leitor (ou outro programa) pedindo permissão ao Windows e devolve o código de saída."""
    k = C.WinDLL("kernel32", use_last_error=True)
    k.WaitForSingleObject.argtypes = [W.HANDLE, W.DWORD]
    k.GetExitCodeProcess.argtypes = [W.HANDLE, C.POINTER(W.DWORD)]
    k.CloseHandle.argtypes = [W.HANDLE]
    info = _Execucao(cbSize=C.sizeof(_Execucao), fMask=0x40, lpVerb="runas", lpFile=str(programa or LEITOR),
                     lpParameters=argumentos, lpDirectory=str(Path(programa or LEITOR).parent), nShow=1)
    if not C.WinDLL("shell32", use_last_error=True).ShellExecuteExW(C.byref(info)):
        raise OSError("a permissão de administrador não foi dada")
    k.WaitForSingleObject(info.hProcess, 600_000)
    codigo = W.DWORD(1)
    k.GetExitCodeProcess(info.hProcess, C.byref(codigo))
    k.CloseHandle(info.hProcess)
    return codigo.value


ERROS = {3: "o driver PawnIO não foi instalado", 4: "o Windows não criou a tarefa de inicialização",
         5: "a tarefa foi criada, mas não iniciou"}


def _conferir(codigo):
    if codigo:
        raise OSError(ERROS.get(codigo, f"não deu certo (código {codigo})"))


def ativar():
    if not suportado():
        raise ValueError("Esta leitura só funciona em processadores AMD Ryzen")
    if not LEITOR.is_file():
        raise OSError("o leitor não veio nesta instalação")
    if not _uma_vez.acquire(blocking=False):
        raise OSError("já está em andamento")
    try:
        with tempfile.TemporaryDirectory(prefix="streamhub-sensor-") as pasta:
            modulo = Path(pasta) / "AMDFamily17.bin"
            with zipfile.ZipFile(io.BytesIO(_baixar(*MODULOS))) as z:
                modulo.write_bytes(z.read("AMDFamily17.bin"))
            argumentos = f'instalar "{modulo}"'
            if not (PASTA / "PawnIO" / "PawnIOLib.dll").is_file():
                setup = Path(pasta) / "PawnIO_setup.exe"
                setup.write_bytes(_baixar(*PAWNIO))
                argumentos += f' "{setup}"'
            _conferir(_como_administrador(argumentos))
    finally:
        _uma_vez.release()


def desativar():
    if instalado():
        _conferir(_como_administrador("remover"))
