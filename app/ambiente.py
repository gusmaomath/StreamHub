"""Clima (Open-Meteo) e ping, buscados em segundo plano para não travar as teclas."""
import ctypes
import json
import socket
import threading
import time
import urllib.parse
import urllib.request
from ctypes import wintypes as W

_guardados, _buscando, _trava = {}, set(), threading.Lock()


def _em_segundo_plano(chave, buscar, validade):
    """O último valor lido (ou None); renova fora da thread das teclas."""
    with _trava:
        quando, valor = _guardados.get(chave, (0, None))
        if time.time() - quando < validade or chave in _buscando:
            return valor
        _buscando.add(chave)

    def rodar():
        try:
            novo, ate = buscar(), time.time()
        except (OSError, ValueError, KeyError, IndexError, TypeError):
            novo, ate = valor, time.time() - validade + 30  # tenta de novo em 30 s
        with _trava:
            _guardados[chave] = ate, novo
            _buscando.discard(chave)

    threading.Thread(target=rodar, daemon=True).start()
    return valor


def _json(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "StreamHub"}), timeout=8) as r:
        return json.loads(r.read(1_000_000))


# ---------- clima ----------

def ceu(codigo, dia=True):
    """Código WMO -> símbolo desenhado na tecla."""
    if codigo in (0, 1):
        return "sol" if dia else "lua"
    if codigo == 2:
        return "parcial"
    if codigo in (3, 45, 48):
        return "nuvem"
    if codigo >= 95:
        return "raio"
    return "neve" if 71 <= codigo <= 77 or codigo in (85, 86) else "chuva"


def _prever(cidade):
    lugar = _json("https://geocoding-api.open-meteo.com/v1/search?count=1&language=pt&name="
                  + urllib.parse.quote(cidade)).get("results")
    if not lugar:
        return {"nao_achada": True}
    lugar = lugar[0]
    d = _json("https://api.open-meteo.com/v1/forecast?current=temperature_2m,weather_code,is_day"
              "&daily=precipitation_probability_max&forecast_days=1&timezone=auto"
              f"&latitude={float(lugar['latitude'])}&longitude={float(lugar['longitude'])}")
    agora = d["current"]
    chuva = (d.get("daily", {}).get("precipitation_probability_max") or [None])[0]
    return {"nome": lugar["name"], "graus": round(agora["temperature_2m"]),
            "ceu": ceu(agora["weather_code"], bool(agora["is_day"])), "chuva": chuva}


def clima(cidade):
    """(temperatura, "nome\nsímbolo\nchuva")."""
    cidade = cidade.strip()[:60]
    if not cidade:
        return "—", "cidade?\nnuvem\n"
    v = _em_segundo_plano(("clima", cidade.lower()), lambda: _prever(cidade), 600)
    if v is None:
        return "…", f"{cidade}\nnuvem\n"
    if v.get("nao_achada"):
        return "—", "não achei\nnuvem\n"
    chuva = "" if v["chuva"] is None else f"{v['chuva']}%"
    return f"{v['graus']}°", f"{v['nome']}\n{v['ceu']}\n{chuva}"


# ---------- ping ----------

def _medir(alvo):
    """Milissegundos de um eco (ICMP, o mesmo do comando ping), ou -1 sem resposta."""
    ip = socket.gethostbyname(alvo)
    api = ctypes.WinDLL("iphlpapi", use_last_error=True)
    api.IcmpCreateFile.restype = W.HANDLE
    api.IcmpCloseHandle.argtypes = [W.HANDLE]
    api.IcmpSendEcho.argtypes = [W.HANDLE, W.DWORD, ctypes.c_void_p, W.WORD, ctypes.c_void_p,
                                 ctypes.c_void_p, W.DWORD, W.DWORD]
    h = api.IcmpCreateFile()
    try:
        dados, resposta = ctypes.create_string_buffer(b"streamhub"), ctypes.create_string_buffer(256)
        endereco = int.from_bytes(socket.inet_aton(ip), "little")
        if not api.IcmpSendEcho(h, endereco, dados, 9, None, resposta, 256, 2000):
            return -1
        situacao, demora = (W.DWORD * 2).from_buffer(resposta, 4)
        return demora if situacao == 0 else -1
    finally:
        api.IcmpCloseHandle(h)


def ping(alvo):
    """(tempo, alvo)."""
    alvo = alvo.strip()[:100] or "1.1.1.1"

    def buscar():
        try:
            return _medir(alvo)
        except OSError:
            return -1
    ms = _em_segundo_plano(("ping", alvo), buscar, 3)
    if ms is None:
        return "…", alvo
    return ("sem rede" if ms < 0 else f"{ms}ms"), alvo
