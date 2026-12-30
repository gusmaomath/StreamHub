"""Executa as ações das teclas e lê os valores que aparecem nelas.

Com D6_SIMULAR=1 só registra o que faria.
"""
import ctypes
import json
import os
import re
import shutil
import subprocess
import time
from ctypes import wintypes as W
from pathlib import Path

import claude_tecla
import audio
import biblioteca
import macro
import microfone
import discord_rpc
import extras
import ia
import metricas
import mic
import som

SIMULAR = os.environ.get("D6_SIMULAR") == "1"
SEM_JANELA = 0x08000000

VK = {"ctrl": 0x11, "shift": 0x10, "alt": 0x12, "win": 0x5B, "enter": 0x0D, "esc": 0x1B,
      "tab": 0x09, "espaco": 0x20, "espaço": 0x20, "space": 0x20, "backspace": 0x08,
      "delete": 0x2E, "del": 0x2E, "insert": 0x2D, "home": 0x24, "end": 0x23,
      "pageup": 0x21, "pagedown": 0x22, "esquerda": 0x25, "cima": 0x26, "direita": 0x27,
      "baixo": 0x28, "printscreen": 0x2C, "ponto": 0xBE, "virgula": 0xBC}

# tipos que são só uma tecla ou um atalho do Windows
TECLAS_PRONTAS = {
    "sp.play": [0xB3], "sp.next": [0xB0], "sp.prev": [0xB1],
    "vol.up": [0xAF], "vol.down": [0xAE], "vol.mute": [0xAD],
    "win.print": [0x5B, 0x10, 0x53], "win.desktop": [0x5B, 0x44], "win.explorer": [0x5B, 0x45],
    "win.clipboard": [0x5B, 0x56], "win.emoji": [0x5B, 0xBE], "win.tasks": [0x11, 0x10, 0x1B],
}


def codigo(nome):
    n = nome.strip().lower()
    if n in VK:
        return VK[n]
    if len(n) == 1 and n.isascii() and n.isalnum():
        return ord(n.upper())
    if n[:1] == "f" and n[1:].isdigit() and 1 <= int(n[1:]) <= 24:
        return 0x6F + int(n[1:])
    if n[:2] == "vk" and n[2:].isdigit() and 0 < int(n[2:]) < 255:
        return int(n[2:])
    raise ValueError(f"tecla desconhecida: {nome}")


def combinacoes(texto):
    """'Ctrl+Shift+1, F5' -> [[0x11, 0x10, 0x31], [0x74]]"""
    lista = [[codigo(p) for p in parte.split("+")] for parte in texto.split(",") if parte.strip()]
    if not lista:
        raise ValueError("atalho vazio")
    return lista


def teclar(codigos):
    if SIMULAR:
        return
    u = ctypes.windll.user32
    def enviar(c, soltar):
        extra = 1 if c in (0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E, 0x5B) else 0
        u.keybd_event(c, u.MapVirtualKeyW(c, 0), extra | (2 if soltar else 0), 0)
    for c in codigos:
        enviar(c, False)
    time.sleep(0.06)  # jogos e o Discord não percebem um toque instantâneo
    for c in reversed(codigos):
        enviar(c, True)


def digitar(texto):
    if SIMULAR:
        return
    u = ctypes.windll.user32
    unidades = memoryview(texto.replace("\r", "").encode("utf-16-le")).cast("H")
    for un in unidades:
        if un == 10:
            teclar([0x0D])
            continue
        u.keybd_event(0, un, 4, 0)
        u.keybd_event(0, un, 6, 0)
        time.sleep(0.004)


def liberar_primeiro_plano():
    """Sem isto o Windows pode abrir o programa atrás das outras janelas."""
    u = ctypes.windll.user32
    u.keybd_event(0xE8, 0, 0, 0)  # tecla sem função: conta como entrada deste processo
    u.keybd_event(0xE8, 0, 2, 0)
    u.AllowSetForegroundWindow(-1)


def iniciar(alvo):
    if not SIMULAR:
        liberar_primeiro_plano()
        os.startfile(alvo)


def abrir_programa(valor):
    alvo = valor.strip().strip('"')
    if not (alvo.lower().startswith("shell:appsfolder\\") or Path(alvo).is_file()):
        raise ValueError("escolha um programa da lista ou um arquivo que exista")
    if "fifine control deck.exe" in alvo.lower():
        raise ValueError("o programa antigo tomaria o aparelho; troque a ação desta tecla")
    if alvo.lower().startswith("shell:appsfolder\\") and hasattr(programas, "cache"):
        if alvo.lower() not in {a["valor"].lower() for a in programas.cache}:
            raise ValueError("esse programa não está instalado")
    iniciar(alvo)


def abrir_caminho(valor):
    alvo = valor.strip().strip('"')
    if not Path(alvo).exists():
        raise ValueError("esse caminho não existe")
    iniciar(alvo)


def abrir_site(valor):
    if not valor.strip().lower().startswith(("http://", "https://")):
        raise ValueError("o endereço precisa começar com https://")
    iniciar(valor.strip())


def atalho(valor):
    for combo in combinacoes(valor):
        teclar(combo)
        time.sleep(0.02)


PASSOS = {"atalho": atalho, "texto": digitar, "abrir": abrir_programa,
          "pasta": abrir_caminho, "site": abrir_site}


def sequencia(valor):
    """Uma instrução por linha: 'atalho Ctrl+C', 'esperar 500', 'texto olá'…"""
    passos = []
    for linha in valor.splitlines():
        if not linha.strip():
            continue
        verbo, _, resto = linha.strip().partition(" ")
        verbo = verbo.lower()
        if verbo == "esperar" and resto.isdigit():
            passos.append((lambda ms: time.sleep(min(int(ms), 10000) / 1000), resto))
        elif verbo in PASSOS and resto:
            passos.append((PASSOS[verbo], resto))
        else:
            raise ValueError(f"linha não entendida: {linha.strip()[:30]}")
    if not 0 < len(passos) <= 30:
        raise ValueError("use de 1 a 30 passos")
    for passo, argumento in passos:  # só começa depois de entender todas
        passo(argumento)


def executar(tecla):
    """Devolve a frase que a interface mostra."""
    tipo, valor = tecla["type"], tecla.get("value", "")
    nome = tecla.get("title") or tecla.get("name") or tipo
    try:
        if tipo == "open":
            abrir_programa(valor)
        elif tipo == "path":
            abrir_caminho(valor)
        elif tipo.startswith(("som.", "spvol.")):
            if not SIMULAR:
                alvo = "spotify.exe" if tipo.startswith("spvol.") else valor
                som.mudar(alvo, {"mais": 6, "menos": -6}.get(tipo.split(".")[1], 0), tipo.endswith(".mudo"))
        elif tipo.startswith("audio."):
            if not SIMULAR:
                return f"Agora: {audio.alternar(tipo, valor)}"
        elif tipo == "clipe":
            atalho(valor or "Alt+F10")
        elif tipo == "dc.abrir":
            iniciar("discord://")
        elif tipo == "dc.canal":
            achado = re.fullmatch(r"https://(?:(?:ptb|canary)\.)?discord\.com/channels/(@me|\d+)/(\d+)(?:/\d+)?/?",
                                  valor.strip())
            if not achado:
                raise ValueError("cole o link de um canal do Discord")
            iniciar(f"discord://-/channels/{achado[1]}/{achado[2]}")
        elif tipo in ("dc.mute", "dc.deafen", "dc.disconnect") and discord_rpc.autorizado():
            if not SIMULAR:
                discord_rpc.agir(tipo)
        elif tipo.startswith("dc."):
            atalho(valor)
        elif tipo == "sp.agora":
            teclar(TECLAS_PRONTAS["sp.play"])
        elif tipo == "sp.link":
            alvo = re.sub(r"^https://open\.spotify\.com/(?:intl-\w+/)?(playlist|album|artist|track|episode|show)/(\w+).*$",
                          r"spotify:\1:\2", valor.strip())
            if not re.fullmatch(r"spotify:[a-z]+:\w+", alvo):
                raise ValueError("cole o link de uma playlist, álbum ou música do Spotify")
            iniciar(alvo)
        elif tipo in ("ia.janela", "ia.voz"):
            if not SIMULAR:
                liberar_primeiro_plano()
                ia.chamar("voz" if tipo == "ia.voz" else "abrir")
        elif tipo == "claude.abrir":
            iniciar("https://claude.ai/new")
        elif tipo.startswith("claude."):
            if not SIMULAR and ia.pronta():  # IA configurada: responde na janelinha
                pedido = claude_tecla.PEDIDOS.get(tipo, valor).strip()
                selecionado = claude_tecla.selecao(teclar)
                liberar_primeiro_plano()
                ia.chamar("perguntar", f"{pedido}\n\n{selecionado}".strip())
            elif not SIMULAR:
                recado = claude_tecla.perguntar(claude_tecla.PEDIDOS.get(tipo, valor), teclar, iniciar)
                if recado:
                    return recado
        elif tipo == "jogo":
            if not extras.endereco_de_jogo(valor):
                raise ValueError("escolha um jogo da lista")
            iniciar(valor)
        elif tipo == "som":
            if not SIMULAR:
                if valor.startswith("lib:"):
                    guardado = biblioteca.caminho("som", valor[4:])
                    if not guardado:
                        raise ValueError("esse som não está mais na biblioteca")
                    extras.tocar(guardado, tecla.get("volume", 100))
                    microfone.tocar(guardado, tecla.get("volume", 100))
                else:
                    extras.tocar(valor, tecla.get("volume", 100))
                    microfone.tocar(valor, tecla.get("volume", 100))
        elif tipo == "sb.parar":
            if not SIMULAR:
                extras.parar_sons()
                microfone.parar_sons()
        elif tipo == "macro":
            macro.ler(valor)
            if not SIMULAR:
                return macro.alternar(valor)
        elif tipo == "url":
            abrir_site(valor)
        elif tipo == "hotkey":
            atalho(valor)
        elif tipo == "text":
            digitar(valor[:2000])
        elif tipo == "multi":
            sequencia(valor)
        elif tipo in TECLAS_PRONTAS:
            teclar(TECLAS_PRONTAS[tipo])
        elif tipo == "mic.toggle":
            if not SIMULAR:
                mic.alternar()
        elif tipo == "win.lock":
            if not SIMULAR:
                ctypes.windll.user32.LockWorkStation()
        elif tipo == "win.calc":
            iniciar("calc.exe")
        else:
            return f"{nome}: ainda não disponível"
    except (OSError, ValueError) as erro:
        return f"Não funcionou: {erro}"
    return f"{'Simulação' if SIMULAR else 'Feito'}: {nome}"


# ---------- valores mostrados nas teclas ----------

_cpu = [0, 0, 0.0, 0]  # ocioso, total, quando leu, último %


def uso_cpu():
    agora = time.time()
    if agora - _cpu[2] >= 1:
        ocioso, nucleo, usuario = W.FILETIME(), W.FILETIME(), W.FILETIME()
        ctypes.windll.kernel32.GetSystemTimes(*map(ctypes.byref, (ocioso, nucleo, usuario)))
        n = lambda f: (f.dwHighDateTime << 32) | f.dwLowDateTime
        o, t = n(ocioso), n(nucleo) + n(usuario)
        if t > _cpu[1]:
            _cpu[3] = round(100 * (1 - (o - _cpu[0]) / (t - _cpu[1])))
        _cpu[0], _cpu[1], _cpu[2] = o, t, agora
    return max(0, min(100, _cpu[3]))


class _Memoria(ctypes.Structure):
    _fields_ = [("tamanho", W.DWORD), ("uso", W.DWORD)] + [(f"x{i}", ctypes.c_ulonglong) for i in range(7)]


def uso_memoria():
    m = _Memoria(tamanho=ctypes.sizeof(_Memoria))
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    return m.uso


def valor_vivo(tipo):
    """(texto grande, legenda) das teclas que mudam sozinhas, ou None."""
    if tipo == "sp.agora":
        return "", som_curto(extras.spotify_agora()), ""
    if tipo == "mic.toggle":
        estado = mic.mudo()
        return ("?", "sem mic") if estado is None else ("MUDO" if estado else "ON", "microfone")
    if tipo == "clock":
        return time.strftime("%H:%M"), ""
    if tipo == "date":
        dia = ("seg", "ter", "qua", "qui", "sex", "sáb", "dom")[time.localtime().tm_wday]
        return time.strftime("%d/%m"), dia
    if tipo == "mon.cpu":
        return f"{uso_cpu()}%", "CPU"
    if tipo == "mon.ram":
        return f"{uso_memoria()}%", "RAM"
    if tipo == "mon.disk":
        d = shutil.disk_usage(os.environ.get("SystemDrive", "C:") + "\\")
        return f"{d.free // 2**30}GB", "Livre"
    return metricas.valor(tipo)


def som_curto(texto):
    return "\n".join(linha[:11] for linha in texto.split("\n")[:2])


def valor_de_som(tipo, valor):
    """Volume do programa escolhido, com o sinal do que a tecla faz."""
    numero, nome = som.valor("spotify.exe" if tipo.startswith("spvol.") else valor)
    sinal = {"mais": "+ ", "menos": "− "}.get(tipo.split(".")[1], "")
    return numero, sinal + nome


# ---------- lista de programas instalados ----------

def programas():
    try:
        return programas.cache
    except AttributeError:
        pass
    saida = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command",
         "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-StartApps | Select-Object Name,AppID | ConvertTo-Json -Compress"],
        capture_output=True, timeout=30, creationflags=SEM_JANELA).stdout
    lista = json.loads(saida.decode("utf-8-sig") or "[]")
    lista = [lista] if isinstance(lista, dict) else lista
    programas.cache = sorted(({"nome": a["Name"], "valor": "shell:AppsFolder\\" + a["AppID"]} for a in lista),
                             key=lambda a: a["nome"].lower())
    return programas.cache
