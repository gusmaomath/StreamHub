"""Jogos instalados, som, janela em uso, iniciar com o Windows e cópia de segurança."""
import ctypes
import json
import os
import queue
import re
import sys
import threading
import time
import uuid
import zipfile
from ctypes import wintypes as W
from pathlib import Path

import biblioteca

from PIL import Image

CHAVE_INICIO = r"Software\Microsoft\Windows\CurrentVersion\Run"
NOME_APP = "Stream Hub"


# ---------- jogos ----------

def _capa(pasta_imagens, origem):
    """Recorta a arte do jogo num quadrado 200x200; devolve o nome do arquivo."""
    nome = uuid.uuid5(uuid.NAMESPACE_URL, str(origem)).hex + ".png"
    destino = pasta_imagens / nome
    if not destino.exists():
        img = Image.open(origem).convert("RGB")
        lado = min(img.size)
        x = (img.width - lado) // 2
        y = 0 if img.height > img.width else (img.height - lado) // 2
        pasta_imagens.mkdir(parents=True, exist_ok=True)
        img.crop((x, y, x + lado, y + lado)).resize((200, 200), Image.LANCZOS).save(destino)
    return nome


def _steam(pasta_imagens):
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
            raiz = Path(winreg.QueryValueEx(k, "SteamPath")[0])
        texto = (raiz / "steamapps" / "libraryfolders.vdf").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    bibliotecas = {raiz, *(Path(p.replace("\\\\", "\\")) for p in re.findall(r'"path"\s+"([^"]+)"', texto))}
    jogos = {}
    for biblioteca in bibliotecas:
        for ficha in (biblioteca / "steamapps").glob("appmanifest_*.acf"):
            t = ficha.read_text(encoding="utf-8", errors="replace")
            numero, nome = re.search(r'"appid"\s+"(\d+)"', t), re.search(r'"name"\s+"([^"]+)"', t)
            if not numero or not nome or "redistributable" in nome[1].lower():
                continue
            jogo = {"nome": nome[1], "valor": f"steam://rungameid/{numero[1]}", "imagem": "", "loja": "Steam"}
            cache = raiz / "appcache" / "librarycache"
            for padrao in ("library_600x900.jpg", "library_capsule.jpg", "header.jpg", "library_header.jpg"):
                artes = [cache / f"{numero[1]}_{padrao}", *(cache / numero[1]).rglob(padrao)]
                arte = next((a for a in artes if a.is_file()), None)
                if arte:
                    try:
                        jogo["imagem"] = _capa(pasta_imagens, arte)
                    except OSError:
                        pass
                    break
            jogos[numero[1]] = jogo
    return list(jogos.values())


def _epic():
    jogos = []
    pasta = Path(os.environ.get("ProgramData", r"C:\ProgramData")) / "Epic/EpicGamesLauncher/Data/Manifests"
    for ficha in pasta.glob("*.item"):
        try:
            d = json.loads(ficha.read_text(encoding="utf-8"))
            if "games" not in d.get("AppCategories", []):
                continue
            alvo = "%3A".join((d["CatalogNamespace"], d["CatalogItemId"], d["AppName"]))
            jogos.append({"nome": d["DisplayName"], "imagem": "", "loja": "Epic",
                          "valor": f"com.epicgames.launcher://apps/{alvo}?action=launch&silent=true"})
        except (OSError, ValueError, KeyError):
            continue
    return jogos


def jogos(pasta_imagens, programas):
    """Jogos da Steam, da Epic e os da Riot que aparecem no menu Iniciar."""
    riot = [{"nome": p["nome"], "valor": p["valor"], "imagem": "", "loja": "Riot"} for p in programas
            if re.search(r"valorant|league of legends|teamfight|2xko", p["nome"], re.I)]
    todos = sorted(_steam(pasta_imagens) + _epic() + riot, key=lambda j: j["nome"].lower())
    for j in todos:  # sem arte: usa o logotipo estilizado
        marca = next((m for trecho, m in (("valorant", "valorant"), ("league", "leagueoflegends"), ("teamfight", "leagueoflegends"))
                      if trecho in j["nome"].lower()), {"Steam": "steam", "Epic": "epicgames"}.get(j["loja"], "riotgames"))
        j["icone"] = f"jogos:{marca}-cor"
    return todos


def endereco_de_jogo(valor):
    return valor.startswith(("steam://rungameid/", "com.epicgames.launcher://apps/", "shell:AppsFolder\\"))


# ---------- som ----------

_sons = queue.Queue()
_tocador = None


def _tocar_na_fila():
    # o MCI fecha o som quando a thread que o abriu termina: por isso uma thread fixa
    mci = ctypes.windll.winmm.mciSendStringW
    abertos, proximo = [], 0
    modo = ctypes.create_unicode_buffer(32)
    while True:
        pedido = _sons.get()
        for nome in list(abertos):  # fecha os que já terminaram
            mci(f"status {nome} mode", modo, 32, None)
            if pedido is None or modo.value != "playing":
                mci(f"close {nome}", None, 0, None)
                abertos.remove(nome)
        if pedido is None:
            continue
        arquivo, volume = pedido
        if len(abertos) >= 8:
            mci(f"close {abertos.pop(0)}", None, 0, None)
        proximo += 1
        nome = f"streamhub{proximo}"
        if not mci(f'open "{arquivo}" type mpegvideo alias {nome}', None, 0, None):
            mci(f"setaudio {nome} volume to {volume * 10}", None, 0, None)
            mci(f"play {nome}", None, 0, None)
            abertos.append(nome)


def _fila():
    global _tocador
    if not _tocador:
        _tocador = threading.Thread(target=_tocar_na_fila, daemon=True)
        _tocador.start()
    return _sons


def tocar(arquivo, volume=100):
    alvo = Path(str(arquivo).strip().strip('"'))
    if alvo.suffix.lower() not in (".mp3", ".wav", ".wma") or not alvo.is_file() or '"' in str(alvo):
        raise ValueError("escolha um arquivo .mp3 ou .wav que exista")
    _fila().put((str(alvo), max(0, min(100, int(volume)))))


def parar_sons():
    _fila().put(None)


# ---------- janela em uso ----------

def _processo(janela):
    u, k = ctypes.windll.user32, ctypes.windll.kernel32
    pid = W.DWORD()
    u.GetWindowThreadProcessId(W.HWND(janela), ctypes.byref(pid))
    k.OpenProcess.restype = W.HANDLE
    h = k.OpenProcess(0x1000, False, pid.value)
    if not h:
        return ""
    texto, tamanho = ctypes.create_unicode_buffer(1024), W.DWORD(1024)
    ok = k.QueryFullProcessImageNameW(W.HANDLE(h), 0, texto, ctypes.byref(tamanho))
    k.CloseHandle(W.HANDLE(h))
    return Path(texto.value).name.lower() if ok else ""


def em_uso():
    """Nome do executável da janela da frente."""
    ctypes.windll.user32.GetForegroundWindow.restype = W.HWND
    janela = ctypes.windll.user32.GetForegroundWindow()
    return _processo(janela) if janela else ""


def janelas_abertas():
    u = ctypes.windll.user32
    achados = set()

    @ctypes.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
    def olhar(janela, _):
        if u.IsWindowVisible(W.HWND(janela)) and u.GetWindowTextLengthW(W.HWND(janela)):
            nome = _processo(janela)
            if nome and nome not in ("streamhub.exe", "explorer.exe", "applicationframehost.exe"):
                achados.add(nome)
        return True

    u.EnumWindows(olhar, 0)
    return sorted(achados)


def parado_ha():
    """Segundos sem mexer no mouse ou teclado."""
    class Ultima(ctypes.Structure):
        _fields_ = [("tamanho", W.UINT), ("quando", W.DWORD)]
    u = Ultima(tamanho=ctypes.sizeof(Ultima))
    ctypes.windll.user32.GetLastInputInfo(ctypes.byref(u))
    ctypes.windll.kernel32.GetTickCount.restype = W.DWORD
    return ((ctypes.windll.kernel32.GetTickCount() - u.quando) & 0xFFFFFFFF) / 1000


def spotify_agora():
    """"Música\nArtista" tocando agora, pelo título da janela do Spotify."""
    u = ctypes.windll.user32
    achados = []

    @ctypes.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
    def olhar(janela, _):
        if u.IsWindowVisible(W.HWND(janela)):
            texto = ctypes.create_unicode_buffer(200)
            u.GetWindowTextW(W.HWND(janela), texto, 200)
            if texto.value and _processo(janela) == "spotify.exe":
                achados.append(texto.value)
        return True

    u.EnumWindows(olhar, 0)
    if not achados:
        return "Spotify\nfechado"
    tocando = next((t for t in achados if " - " in t), None)
    if not tocando:
        return "Spotify\npausado"
    artista, _, musica = tocando.partition(" - ")
    return f"{musica}\n{artista}"


# ---------- iniciar com o Windows ----------

# O Gerenciador de Tarefas desliga um item de inicialização sem apagá-lo, nesta chave.
CHAVE_APROVADO = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"
FIFINE = "fifine Control Deck"


def _valor(chave, nome):
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, chave) as k:
            return winreg.QueryValueEx(k, nome)[0]
    except OSError:
        return None


def _aprovado(nome):
    dado = _valor(CHAVE_APROVADO, nome)
    return not dado or not dado[0] & 1


def inicia_com_windows():
    return bool(_valor(CHAVE_INICIO, NOME_APP)) and _aprovado(NOME_APP)


def inicia_escondido():
    comando = _valor(CHAVE_INICIO, NOME_APP)
    return comando is None or "--bandeja" in comando


def definir_inicio(ligado, escondido=True):
    import winreg
    if ligado and not getattr(sys, "frozen", False):
        raise ValueError("só funciona no programa instalado")
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, CHAVE_INICIO, 0, winreg.KEY_SET_VALUE) as k:
        if ligado:
            winreg.SetValueEx(k, NOME_APP, 0, winreg.REG_SZ,
                              f'"{sys.executable}"' + (" --bandeja" if escondido else ""))
        elif _valor(CHAVE_INICIO, NOME_APP):
            winreg.DeleteValue(k, NOME_APP)
    if ligado and not _aprovado(NOME_APP):
        _aprovar(NOME_APP, True)


def _aprovar(nome, ligado):
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, CHAVE_APROVADO) as k:
        winreg.SetValueEx(k, nome, 0, winreg.REG_BINARY, bytes([2 if ligado else 3]) + bytes(11))


def fifine_no_inicio():
    """None se o programa da fifine não se registra para iniciar; senão, se está ligado."""
    return _aprovado(FIFINE) if _valor(CHAVE_INICIO, FIFINE) else None


def definir_fifine(ligado):
    """Liga ou desliga sem apagar nada: o mesmo que o Gerenciador de Tarefas faz."""
    if _valor(CHAVE_INICIO, FIFINE):
        _aprovar(FIFINE, ligado)


# ---------- cópia de segurança ----------

def pasta_de_copias():
    buffer = ctypes.create_unicode_buffer(260)
    ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buffer)  # Documentos
    return Path(buffer.value or Path.home()) / NOME_APP


def exportar(dados, estado):
    """Perfis e imagens. Logins dos plugins ficam de fora."""
    pasta = pasta_de_copias()
    pasta.mkdir(parents=True, exist_ok=True)
    arquivo = pasta / f"copia-{time.strftime('%Y%m%d-%H%M%S')}.streamhub"
    with zipfile.ZipFile(arquivo, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("perfil.json", json.dumps(estado, ensure_ascii=False))
        for pasta_de_dados in ("imagens", "meus-icones", "sons"):
            for item in (dados / pasta_de_dados).glob("*"):
                z.write(item, f"{pasta_de_dados}/{item.name}")
    return str(arquivo)


def copias():
    return sorted((a.name for a in pasta_de_copias().glob("*.streamhub")), reverse=True)


def importar(dados, nome, nome_de_imagem):
    """Devolve o estado guardado na cópia e grava as imagens que ele usa."""
    if nome not in copias():
        raise ValueError("cópia não encontrada")
    with zipfile.ZipFile(pasta_de_copias() / nome) as z:
        if sum(i.file_size for i in z.infolist()) > 200_000_000:
            raise ValueError("cópia grande demais")
        estado = json.loads(z.read("perfil.json"))
        (dados / "imagens").mkdir(parents=True, exist_ok=True)
        for item in z.namelist():
            curto = item.removeprefix("imagens/")
            if item.startswith("imagens/") and nome_de_imagem.fullmatch(curto):
                (dados / "imagens" / curto).write_bytes(z.read(item))
        biblioteca.restaurar(z)
    return estado
