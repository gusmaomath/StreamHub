"""Números do computador para as teclas de desempenho. Só leitura, sem administrador.

Fontes: contadores do Windows (PDH), NVML (placas NVIDIA), tabela SMBIOS (memória) e o
próprio SSD. A temperatura do processador só é liberada a programas com driver; ela é lida
do leitor próprio (sensor.py) ou, na falta dele, do LibreHardwareMonitor com o
servidor web ligado (porta 8085).
"""
import ctypes as C
import json
import threading
import time
import urllib.request
from ctypes import wintypes as W

import sensor

_trava = threading.RLock()


def _guardado(segundos):
    """Guarda a resposta por um tempo: as teclas são redesenhadas várias vezes por segundo."""
    def decorar(funcao):
        memoria = [0.0, None]

        def chamar():
            with _trava:
                if time.time() - memoria[0] >= segundos:
                    memoria[:] = [time.time(), funcao()]
                return memoria[1]
        return chamar
    return decorar


# ---------- contadores do Windows ----------

class _Valor(C.Structure):
    _fields_ = [("status", W.DWORD), ("numero", C.c_double)]


class _Item(C.Structure):
    _fields_ = [("nome", W.LPWSTR), ("valor", _Valor)]


CONTADORES = {
    "disco_parado": r"\PhysicalDisk(_Total)\% Idle Time",
    "disco_ler": r"\PhysicalDisk(_Total)\Disk Read Bytes/sec",
    "disco_gravar": r"\PhysicalDisk(_Total)\Disk Write Bytes/sec",
    "rede_baixar": r"\Network Interface(*)\Bytes Received/sec",
    "rede_enviar": r"\Network Interface(*)\Bytes Sent/sec",
    "cpu_desempenho": r"\Processor Information(_Total)\% Processor Performance",
    "processos": r"\System\Processes",
    "threads": r"\System\Threads",
    "ligado": r"\System\System Up Time",
}
_pdh, _consulta, _alcas = None, None, {}


def _abrir_pdh():
    global _pdh, _consulta
    pdh = C.WinDLL("pdh")
    pdh.PdhOpenQueryW.argtypes = [W.LPCWSTR, C.c_size_t, C.POINTER(C.c_void_p)]
    pdh.PdhAddEnglishCounterW.argtypes = [C.c_void_p, W.LPCWSTR, C.c_size_t, C.POINTER(C.c_void_p)]
    pdh.PdhCollectQueryData.argtypes = [C.c_void_p]
    pdh.PdhGetFormattedCounterValue.argtypes = [C.c_void_p, W.DWORD, C.c_void_p, C.POINTER(_Valor)]
    pdh.PdhGetFormattedCounterArrayW.argtypes = [C.c_void_p, W.DWORD, C.POINTER(W.DWORD),
                                                 C.POINTER(W.DWORD), C.c_void_p]
    consulta = C.c_void_p()
    if pdh.PdhOpenQueryW(None, 0, C.byref(consulta)):
        raise OSError("sem contadores")
    for nome, caminho in CONTADORES.items():
        alca = C.c_void_p()
        if not pdh.PdhAddEnglishCounterW(consulta, caminho, 0, C.byref(alca)):
            _alcas[nome] = alca
    pdh.PdhCollectQueryData(consulta)
    _pdh, _consulta = pdh, consulta


@_guardado(1)
def contadores():
    """Nome -> número. Os de velocidade só aparecem a partir da segunda leitura."""
    try:
        if _consulta is None:
            _abrir_pdh()
            return {}
        _pdh.PdhCollectQueryData(_consulta)
    except OSError:
        return {}
    achados = {}
    for nome, alca in _alcas.items():
        if "(*)" not in CONTADORES[nome]:
            valor = _Valor()
            # 0x200 = número com casas; 0x8000 = sem limitar em 100%
            if not _pdh.PdhGetFormattedCounterValue(alca, 0x8200, None, C.byref(valor)):
                achados[nome] = valor.numero
            continue
        tamanho, quantos = W.DWORD(0), W.DWORD(0)
        _pdh.PdhGetFormattedCounterArrayW(alca, 0x200, C.byref(tamanho), C.byref(quantos), None)
        if not tamanho.value:
            continue
        buf = C.create_string_buffer(tamanho.value)
        if not _pdh.PdhGetFormattedCounterArrayW(alca, 0x200, C.byref(tamanho), C.byref(quantos), buf):
            itens = C.cast(buf, C.POINTER(_Item))
            achados[nome] = sum(itens[i].valor.numero for i in range(quantos.value))
    return achados


@_guardado(3600)
def clock_base():
    import winreg
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as k:
        return winreg.QueryValueEx(k, "~MHz")[0]


# ---------- placa de vídeo NVIDIA ----------

class _Uso(C.Structure):
    _fields_ = [("gpu", C.c_uint), ("memoria", C.c_uint)]


class _Memoria(C.Structure):
    _fields_ = [("total", C.c_ulonglong), ("livre", C.c_ulonglong), ("usada", C.c_ulonglong)]


_nvml = None


def _placa():
    global _nvml
    if _nvml is None:
        lib = C.WinDLL(r"C:\Windows\System32\nvml.dll")
        if lib.nvmlInit_v2():
            raise OSError("NVML")
        alca = C.c_void_p()
        if lib.nvmlDeviceGetHandleByIndex_v2(0, C.byref(alca)):
            raise OSError("NVML")
        _nvml = lib, alca
    return _nvml


@_guardado(1)
def placa():
    """O que a placa NVIDIA informa; dicionário vazio em outras placas."""
    try:
        lib, alca = _placa()
    except (OSError, AttributeError):
        return {}
    achados = {}

    def ler(nome, funcao, destino, *antes):
        if not funcao(alca, *antes, C.byref(destino)):
            achados[nome] = destino
    ler("temp", lib.nvmlDeviceGetTemperature, C.c_uint(), 0)
    ler("uso", lib.nvmlDeviceGetUtilizationRates, _Uso())
    ler("memoria", lib.nvmlDeviceGetMemoryInfo, _Memoria())
    ler("clock", lib.nvmlDeviceGetClockInfo, C.c_uint(), 0)
    ler("clock_memoria", lib.nvmlDeviceGetClockInfo, C.c_uint(), 2)
    ler("consumo", lib.nvmlDeviceGetPowerUsage, C.c_uint())
    ler("ventoinha", lib.nvmlDeviceGetFanSpeed, C.c_uint())
    resposta = {n: (v.gpu if n == "uso" else v.usada if n == "memoria" else v.value) for n, v in achados.items()}
    if "memoria" in achados:
        resposta["memoria_total"] = achados["memoria"].total
    return resposta


# ---------- memória, SSD e processador ----------

def velocidade_no_smbios(tabela):
    """Velocidade configurada (MT/s) dos pentes, pelas estruturas do tipo 17."""
    i, achadas = 0, []
    while i + 4 <= len(tabela):
        tipo, tamanho = tabela[i], tabela[i + 1]
        if tamanho < 4 or tipo == 127:
            break
        if tipo == 17:
            ler = lambda pos: int.from_bytes(tabela[i + pos:i + pos + 2], "little") if tamanho >= pos + 2 else 0
            if ler(0x0C):  # há um pente neste encaixe
                achadas.append(ler(0x20) or ler(0x15))
        fim = tabela.find(b"\0\0", i + tamanho)  # depois vêm os textos, terminados em dois zeros
        if fim < 0:
            break
        i = fim + 2
    return max(achadas, default=0)


@_guardado(3600)
def memoria_mts():
    k = C.WinDLL("kernel32")
    tamanho = k.GetSystemFirmwareTable(0x52534D42, 0, None, 0)
    buf = C.create_string_buffer(tamanho)
    k.GetSystemFirmwareTable(0x52534D42, 0, buf, tamanho)
    return velocidade_no_smbios(buf.raw[8:])


@_guardado(1)
def memoria():
    class Estado(C.Structure):
        _fields_ = [("tamanho", W.DWORD), ("carga", W.DWORD), ("total", C.c_ulonglong), ("livre", C.c_ulonglong),
                    ("resto", C.c_ulonglong * 5)]
    e = Estado(tamanho=C.sizeof(Estado))
    C.windll.kernel32.GlobalMemoryStatusEx(C.byref(e))
    return e.total - e.livre, e.total


def memoria_usada():
    return memoria()[0]


def memoria_total():
    return memoria()[1]


@_guardado(5)
def ssd_temperatura():
    """Temperatura do primeiro disco, ou None."""
    k = C.WinDLL("kernel32")
    k.CreateFileW.argtypes = [W.LPCWSTR, W.DWORD, W.DWORD, C.c_void_p, W.DWORD, W.DWORD, W.HANDLE]
    k.CreateFileW.restype = W.HANDLE
    k.DeviceIoControl.argtypes = [W.HANDLE, W.DWORD, C.c_void_p, W.DWORD, C.c_void_p, W.DWORD,
                                  C.POINTER(W.DWORD), C.c_void_p]
    k.CloseHandle.argtypes = [W.HANDLE]
    disco = k.CreateFileW(r"\\.\PhysicalDrive0", 0, 3, None, 3, 0, None)  # acesso 0: só perguntas
    if disco == W.HANDLE(-1).value:
        return None

    def perguntar(*pergunta):
        entrada = (C.c_uint32 * 140)(*pergunta)
        resposta, n = C.create_string_buffer(1024), W.DWORD()
        ok = k.DeviceIoControl(disco, 0x002D1400, entrada, C.sizeof(entrada), resposta, 1024, C.byref(n), None)
        return resposta.raw[:n.value] if ok else b""
    try:
        # NVMe: página de saúde (2) do próprio SSD, em kelvin, depois de 48 bytes de cabeçalho
        r = perguntar(50, 0, 3, 2, 2, 0, 40, 512)
        graus = int.from_bytes(r[49:51], "little") - 273 if len(r) >= 51 else 0
        if not 0 < graus < 120:  # SATA: a pergunta de temperatura do próprio Windows
            r = perguntar(52, 0)
            graus = int.from_bytes(r[26:28], "little", signed=True) if len(r) >= 28 else 0
        return graus if 0 < graus < 120 else None
    finally:
        k.CloseHandle(disco)


def temperatura_no_relatorio(no):
    """Temperatura do processador na árvore do LibreHardwareMonitor, ou None."""
    achadas = {}

    def andar(n, no_processador):
        texto, sensor = str(n.get("Text", "")), str(n.get("SensorId", ""))
        no_processador = no_processador or any(p in texto for p in ("Ryzen", "Intel Core", "Xeon", "Threadripper"))
        valor = str(n.get("Value", ""))
        if "°C" in valor and (no_processador or "cpu" in sensor):
            try:
                achadas[texto] = float(valor.replace("°C", "").strip().replace(",", "."))
            except ValueError:
                pass
        for filho in n.get("Children", []):
            andar(filho, no_processador)
    andar(no, False)
    for preferido in ("Tctl", "Package", "Average", "Core"):
        for nome, graus in achadas.items():
            if preferido in nome and "Distance" not in nome:
                return graus
    return None


_sem_monitor = 0.0


@_guardado(2)
def cpu_temperatura():
    global _sem_monitor
    graus = sensor.ler()
    if graus is not None:
        return graus
    if time.time() < _sem_monitor:
        return None
    try:
        with urllib.request.urlopen("http://127.0.0.1:8085/data.json", timeout=0.4) as r:
            return temperatura_no_relatorio(json.loads(r.read(3_000_000)))
    except (OSError, ValueError, AttributeError):
        _sem_monitor = time.time() + 20  # fechado: não insiste, para não travar as teclas
        return None


# ---------- o que cada tecla mostra: (número com unidade, legenda) ----------

def _br(n):
    return (f"{n:.1f}" if n < 100 else f"{n:.0f}").replace(".", ",")


def _taxa(nome, legenda, vezes, unidade):
    n = contadores().get(nome)
    if n is None:
        return "…", legenda
    n *= vezes
    if n >= 1e6:
        return f"{_br(n / 1e6)}M{unidade}", legenda
    return f"{n / 1e3:.0f}K{unidade}", legenda


def _gpu(nome, legenda, formato):
    n = placa().get(nome)
    return ("—", "sem NVIDIA") if n is None else (formato(n), legenda)


def _contagem(nome, legenda):
    n = contadores().get(nome)
    return ("…" if n is None else str(int(n))), legenda


def _temperatura(graus, legenda, sem):
    return ("—", sem) if graus is None else (f"{graus:.0f}°C", legenda)


def _clock():
    n = contadores().get("cpu_desempenho")
    return ("…" if n is None else f"{_br(clock_base() * n / 100000)}GHz"), "CPU"


def _disco_ativo():
    n = contadores().get("disco_parado")
    return ("…" if n is None else f"{max(0, min(100, 100 - n)):.0f}%"), "Disco"


def _ligado():
    s = contadores().get("ligado")
    if s is None:
        return "…", "Ligado"
    horas, minutos = int(s) // 3600, int(s) // 60 % 60
    return (f"{horas // 24}d{horas % 24}h" if horas >= 24 else f"{horas}h{minutos:02}"), "Ligado"


LEITURAS = {
    "mon.cpu.clock": _clock,
    "mon.cpu.temp": lambda: _temperatura(cpu_temperatura(), "CPU", "ver Ajustes"),
    "mon.ram.gb": lambda: (f"{_br(memoria_usada() / 2**30)}GB", "RAM"),
    "mon.ram.mhz": lambda: (f"{memoria_mts()}MT/s" if memoria_mts() else "—", "RAM"),
    "mon.gpu.temp": lambda: _gpu("temp", "GPU", lambda n: f"{n}°C"),
    "mon.gpu.uso": lambda: _gpu("uso", "GPU", lambda n: f"{n}%"),
    "mon.gpu.vram": lambda: _gpu("memoria", "VRAM", lambda n: f"{_br(n / 2**30)}GB"),
    "mon.gpu.clock": lambda: _gpu("clock", "GPU", lambda n: f"{n}MHz"),
    "mon.gpu.memclock": lambda: _gpu("clock_memoria", "VRAM", lambda n: f"{n}MHz"),
    "mon.gpu.watts": lambda: _gpu("consumo", "GPU", lambda n: f"{n / 1000:.0f}W"),
    "mon.gpu.fan": lambda: _gpu("ventoinha", "Ventoinha", lambda n: f"{n}%"),
    "mon.disco.ativo": _disco_ativo,
    "mon.disco.ler": lambda: _taxa("disco_ler", "Leitura", 1, "B/s"),
    "mon.disco.gravar": lambda: _taxa("disco_gravar", "Gravação", 1, "B/s"),
    "mon.disco.temp": lambda: _temperatura(ssd_temperatura(), "SSD", "sem sensor"),
    "mon.rede.baixar": lambda: _taxa("rede_baixar", "↓ Rede", 8, "b/s"),
    "mon.rede.enviar": lambda: _taxa("rede_enviar", "↑ Rede", 8, "b/s"),
    "mon.sys.processos": lambda: _contagem("processos", "Processos"),
    "mon.sys.threads": lambda: _contagem("threads", "Threads"),
    "mon.sys.ligado": _ligado,
}


def fracao(tipo, texto):
    """Quanto encher a barra da tecla (0 a 1), ou None para as que não têm máximo."""
    if tipo == "mon.ram.gb":
        return memoria_usada() / memoria_total()
    if tipo == "mon.gpu.vram":
        usada, total = placa().get("memoria"), placa().get("memoria_total")
        return usada / total if usada and total else None
    achado = texto[:-1] if texto.endswith("%") else texto[:-2] if texto.endswith("°C") else ""
    return min(int(achado), 100) / 100 if achado.isdigit() else None


def valor(tipo):
    """(texto grande, legenda), ou None se o tipo não for daqui."""
    leitura = LEITURAS.get(tipo)
    if not leitura:
        return None
    try:
        return leitura()
    except (OSError, ValueError, AttributeError):
        return "?", "sem leitura"
