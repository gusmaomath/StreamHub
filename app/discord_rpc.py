"""Controle direto do Discord pelo canal local dele (RPC), sem atalhos de teclado.

Funciona com o Discord em segundo plano. A pessoa usa um aplicativo dela no portal de
desenvolvedor: o Discord só libera esse acesso para o dono e os testadores do aplicativo.
Os códigos ficam criptografados pelo Windows em dados/discord.json.

A ligação fica aberta de propósito: quando um programa que mudou o mudo se desliga,
o Discord volta ao que era antes.
"""
import ctypes
import json
import msvcrt
import os
import struct
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from ctypes import wintypes as W
from pathlib import Path

import ia

CANAL = r"\\.\pipe\discord-ipc-{}"
TOKEN = "https://discord.com/api/oauth2/token"
VOLTA = "http://localhost"  # precisa estar em OAuth2 > Redirects no aplicativo
ESCOPOS = ["rpc", "rpc.voice.read", "rpc.voice.write"]

pasta = Path(".")  # o servidor define
_trava = threading.RLock()
_canal = None
_voz = None  # {"mute": bool, "deaf": bool} quando ligado
_erro = ""
_ligando = False
_vigia = threading.Lock()


def _config():
    try:
        salvo = json.loads((pasta / "discord.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        salvo = {}
    return salvo if isinstance(salvo, dict) else {}


def _gravar(dados):
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / "discord.json").write_text(json.dumps(dados), encoding="utf-8")


def configurado():
    c = _config()
    return bool(c.get("id") and c.get("segredo"))


def autorizado():
    return bool(_config().get("token"))


def situacao():
    """Para a tela de ajustes; nunca devolve o segredo nem o token."""
    vigiar()
    return {"id": _config().get("id", ""), "tem_segredo": bool(_config().get("segredo")),
            "autorizado": autorizado(), "ligado": _voz is not None, "ligando": _ligando, "erro": _erro,
            "voz": _voz}


def configurar(dados):
    ident, segredo = str(dados.get("id", "")).strip(), str(dados.get("segredo", "")).strip()
    if not (ident.isdigit() and 15 <= len(ident) <= 22):
        raise ValueError("o Application ID é o número de 17 a 20 dígitos do portal do Discord")
    atual = _config()
    if not segredo and not atual.get("segredo"):
        raise ValueError("cole o Client Secret do aplicativo")
    _desligar()
    _gravar({"id": ident, "segredo": ia.proteger(segredo) if segredo else atual["segredo"]})


def esquecer():
    global _erro
    _desligar()
    (pasta / "discord.json").unlink(missing_ok=True)
    _erro = ""


# ---------- canal local ----------

def _abrir(ident):
    for n in range(10):
        try:
            canal = open(CANAL.format(n), "r+b", buffering=0)
        except OSError:
            continue
        _mandar(canal, 0, {"v": 1, "client_id": ident})
        op, resposta = _receber(canal, 10)
        if op != 1 or resposta.get("evt") != "READY":
            canal.close()
            raise OSError(resposta.get("message") or "o Discord recusou a ligação; confira o Application ID")
        return canal
    raise OSError("o Discord não está aberto")


def _mandar(canal, op, objeto):
    dados = json.dumps(objeto).encode()
    canal.write(struct.pack("<II", op, len(dados)) + dados)


def _exato(canal, n, limite):
    """Lê n bytes sem ficar preso: só lê o que já chegou."""
    alca, lidos = W.HANDLE(msvcrt.get_osfhandle(canal.fileno())), b""
    while len(lidos) < n:
        chegou = W.DWORD()
        if not ctypes.windll.kernel32.PeekNamedPipe(alca, None, 0, None, ctypes.byref(chegou), None):
            raise OSError("o Discord fechou a ligação")
        if chegou.value:
            lidos += canal.read(min(n - len(lidos), chegou.value))
        elif time.time() > limite:
            raise OSError("o Discord não respondeu")
        else:
            time.sleep(0.02)
    return lidos


def _receber(canal, espera):
    limite = time.time() + espera
    op, tamanho = struct.unpack("<II", _exato(canal, 8, limite))
    if tamanho > 1_000_000:
        raise OSError("resposta grande demais")
    return op, json.loads(_exato(canal, tamanho, limite))


def _pedir(comando, args, espera=8):
    marca = uuid.uuid4().hex
    _mandar(_canal, 1, {"cmd": comando, "args": args, "nonce": marca})
    while True:
        op, r = _receber(_canal, espera)
        if op == 3:
            _mandar(_canal, 4, r)
        elif op == 2:
            raise OSError(r.get("message") or "o Discord fechou a ligação")
        elif r.get("nonce") == marca:
            if r.get("evt") == "ERROR":
                raise ValueError(f"Discord: {(r.get('data') or {}).get('message', 'erro')}")
            return r.get("data") or {}


def _trocar(campos):
    """Troca o código (ou o token de renovação) por um token de acesso."""
    c = _config()
    corpo = urllib.parse.urlencode({"client_id": c["id"], "client_secret": ia.revelar(c["segredo"]), **campos})
    pedido = urllib.request.Request(TOKEN, corpo.encode(), {
        "Content-Type": "application/x-www-form-urlencoded", "User-Agent": "StreamHub"})
    try:
        with urllib.request.urlopen(pedido, timeout=15) as r:
            resposta = json.loads(r.read(100_000))
    except urllib.error.HTTPError as erro:
        raise ValueError("o Discord recusou os códigos; confira o Client Secret e o Redirect "
                         f"{VOLTA} (erro {erro.code})") from None
    _gravar({**c, "token": ia.proteger(resposta["access_token"]),
             "renovar": ia.proteger(resposta.get("refresh_token", ""))})
    return resposta["access_token"]


def _desligar():
    global _canal, _voz
    with _trava:
        if _canal:
            try:
                _canal.close()
            except OSError:
                pass
        _canal, _voz = None, None


def _entrar(pode_perguntar):
    """Abre o canal e autentica. Só `pode_perguntar` mostra a janela de autorização no Discord."""
    global _canal
    c = _config()
    _canal = _abrir(c["id"])
    token = ia.revelar(c.get("token", ""))
    if token:
        try:
            _pedir("AUTHENTICATE", {"access_token": token})
            return
        except ValueError:  # venceu
            renovar = ia.revelar(c.get("renovar", ""))
            if renovar:
                try:
                    token = _trocar({"grant_type": "refresh_token", "refresh_token": renovar})
                    _pedir("AUTHENTICATE", {"access_token": token})
                    return
                except ValueError:
                    pass
    if not pode_perguntar:
        raise ValueError("autorize de novo em Ajustes > Discord")
    codigo = _pedir("AUTHORIZE", {"client_id": c["id"], "scopes": ESCOPOS}, espera=120)["code"]
    token = _trocar({"grant_type": "authorization_code", "code": codigo, "redirect_uri": VOLTA})
    _pedir("AUTHENTICATE", {"access_token": token})


def _atualizar_voz():
    global _voz
    dados = _pedir("GET_VOICE_SETTINGS", {})
    _voz = {"mute": bool(dados.get("mute")), "deaf": bool(dados.get("deaf"))}


def autorizar():
    """Chamado pelo botão dos ajustes; o Discord abre uma janela pedindo permissão."""
    global _ligando, _erro
    if not configurado():
        raise ValueError("salve o Application ID e o Client Secret antes")
    if _ligando:
        return
    _ligando, _erro = True, ""

    def rodar():
        global _ligando, _erro
        try:
            with _trava:
                _desligar()
                _entrar(True)
                _atualizar_voz()
            vigiar()
        except (OSError, ValueError, KeyError) as erro:
            _desligar()
            _erro = str(erro)
        _ligando = False

    threading.Thread(target=rodar, daemon=True).start()


def _acompanhar():
    global _erro
    while True:
        if autorizado() and not _ligando:
            try:
                with _trava:
                    if not _canal:
                        _entrar(False)
                    _atualizar_voz()
                    _erro = ""
            except (OSError, ValueError, KeyError) as erro:
                _desligar()
                _erro = str(erro)
                time.sleep(5)
        time.sleep(1)


def vigiar():
    """Mantém a ligação e o estado em segundo plano (liga uma vez só)."""
    if autorizado() and _vigia.acquire(blocking=False):
        threading.Thread(target=_acompanhar, daemon=True).start()


# ---------- ações e teclas ----------

def agir(tipo):
    """Executa a ação pelo Discord. Levanta ValueError com o motivo se não der."""
    if not _trava.acquire(timeout=3):
        raise ValueError("aceite o pedido de autorização no Discord primeiro")
    try:
        try:
            if not _canal:
                _entrar(False)
            _atualizar_voz()
            if tipo == "dc.mute":
                # quem está ensurdecido e pede para falar volta a ouvir também
                _pedir("SET_VOICE_SETTINGS", {"deaf": False, "mute": False} if _voz["deaf"]
                       else {"mute": not _voz["mute"]})
            elif tipo == "dc.deafen":
                _pedir("SET_VOICE_SETTINGS", {"deaf": not _voz["deaf"]})
            else:
                _pedir("SELECT_VOICE_CHANNEL", {"channel_id": None})
            _atualizar_voz()
        except (OSError, KeyError) as erro:
            _desligar()
            raise ValueError(str(erro)) from None
    finally:
        _trava.release()
    vigiar()


def valor(tipo):
    """(texto, legenda) das teclas de mudo e ensurdecer quando há ligação; senão None."""
    vigiar()
    if _voz is None or tipo not in ("dc.mute", "dc.deafen"):
        return None
    if tipo == "dc.mute":
        return ("MUDO" if _voz["mute"] or _voz["deaf"] else "ABERTO"), "Discord"
    return ("SURDO" if _voz["deaf"] else "OUVINDO"), "Discord"
