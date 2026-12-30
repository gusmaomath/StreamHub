"""Aparelhos Logitech e bateria, perguntando ao G HUB que já roda no PC (só leitura).

O G HUB atende em ws://127.0.0.1:9010. É uma interface não documentada pela
Logitech: se uma atualização dele mudar, as teclas passam a mostrar "sem G HUB".
"""
import base64
import json
import os
import socket
import struct
import threading
import time

PORTA = 9010
_aparelhos = []  # [{"id", "nome", "tipo", "bateria", "carregando"}]
_conectado = False
_ligado = threading.Lock()


def _abrir():
    s = socket.create_connection(("127.0.0.1", PORTA), timeout=3)
    chave = base64.b64encode(os.urandom(16)).decode()
    s.sendall((f"GET / HTTP/1.1\r\nHost: 127.0.0.1:{PORTA}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
               f"Sec-WebSocket-Key: {chave}\r\nSec-WebSocket-Version: 13\r\n"
               "Sec-WebSocket-Protocol: json\r\nOrigin: file://\r\n\r\n").encode())
    leitura = s.makefile("rb")
    if b" 101 " not in leitura.readline():
        raise OSError("o G HUB recusou a ligação")
    while leitura.readline() not in (b"\r\n", b""):
        pass
    return s, leitura


def _mandar(s, objeto):
    dados = json.dumps(objeto).encode()
    n, mascara = len(dados), os.urandom(4)
    cabecalho = bytes([0x81, 0x80 | n]) if n < 126 else bytes([0x81, 0xFE]) + struct.pack(">H", n)
    s.sendall(cabecalho + mascara + bytes(b ^ mascara[i % 4] for i, b in enumerate(dados)))


def _ler(leitura):
    def exato(n):
        d = leitura.read(n)
        if len(d) != n:
            raise OSError("fim")
        return d

    mensagem = b""
    while True:
        a, b = exato(2)
        n = b & 0x7F
        if n >= 126:
            n = int.from_bytes(exato(2 if n == 126 else 8), "big")
        if n > 4_000_000:
            raise OSError("resposta grande demais")
        dados = exato(n)
        if a & 0x0F == 8:
            raise OSError("fim")
        if a & 0x0F in (0, 1, 2):
            mensagem += dados
            if a & 0x80:
                return json.loads(mensagem)


def _perguntar(s, leitura, caminho):
    _mandar(s, {"msgId": caminho, "verb": "GET", "path": caminho})
    for _ in range(50):  # o G HUB também manda avisos que não pedimos
        m = _ler(leitura)
        if m.get("msgId") == caminho:
            return m.get("payload") or {}
    raise OSError("o G HUB não respondeu")


def consultar():
    """Lista atual. Levanta OSError/ValueError se o G HUB não estiver disponível."""
    s, leitura = _abrir()
    try:
        lista = []
        for d in _perguntar(s, leitura, "/devices/list").get("deviceInfos", []):
            item = {"id": str(d.get("id")), "tipo": str(d.get("deviceType", "")).lower(),
                    "nome": str(d.get("extendedDisplayName") or d.get("displayName") or "Logitech"),
                    "bateria": None, "carregando": False}
            if (d.get("capabilities") or {}).get("hasBatteryStatus"):
                estado = _perguntar(s, leitura, f"/battery/{item['id']}/state")
                if isinstance(estado.get("percentage"), (int, float)):
                    item["bateria"] = round(estado["percentage"])
                    item["carregando"] = bool(estado.get("charging"))
            lista.append(item)
        return lista
    finally:
        s.close()


def _acompanhar():
    global _aparelhos, _conectado
    while True:
        try:
            _aparelhos, _conectado = consultar(), True
        except (OSError, ValueError, AttributeError, TypeError):
            _conectado = False
        time.sleep(20)


def aparelhos():
    """Última lista lida; a consulta roda em segundo plano para não travar as teclas."""
    if _ligado.acquire(blocking=False):
        threading.Thread(target=_acompanhar, daemon=True).start()
    return _aparelhos


def valor(escolha):
    """(texto, legenda) para a tecla. `escolha` é o nome do aparelho ou o tipo (mouse, headset)."""
    lista = aparelhos()
    if not _conectado:
        return "…", "sem G HUB"
    alvo = escolha.strip().lower()
    com_bateria = [a for a in lista if a["bateria"] is not None]
    achado = next((a for a in com_bateria if alvo in (a["nome"].lower(), a["tipo"])), None)
    if not achado and not alvo and com_bateria:
        achado = com_bateria[0]
    if not achado:
        return "?", "desligado"
    legenda = "carregando" if achado["carregando"] else {"mouse": "mouse", "headset": "fone",
                                                         "keyboard": "teclado"}.get(achado["tipo"], "bateria")
    return f"{achado['bateria']}%", legenda
