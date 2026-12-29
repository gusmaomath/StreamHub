"""Busca e entrega os ícones guardados em icones/<pacote>.zip."""
import json
import re
import sys
import threading
import zipfile
from pathlib import Path

# no .exe os ícones ficam ao lado do programa, não dentro dele
BASE = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).parent
PASTA = BASE / "icones"
ID = re.compile(r"([a-z0-9-]+):([a-z0-9_-]+)")

# termos em português -> como os ícones são nomeados
PT = {
    "casa": "home house", "pasta": "folder", "arquivo": "file document", "jogo": "game gamepad controller",
    "musica": "music", "som": "volume speaker sound", "mudo": "mute off", "microfone": "mic",
    "fone": "headphone headset", "camera": "camera video", "tela": "screen monitor desktop",
    "foto": "image photo camera", "computador": "computer monitor laptop", "teclado": "keyboard",
    "relogio": "clock watch", "calendario": "calendar", "email": "mail envelope", "mensagem": "message chat",
    "conversa": "chat message", "telefone": "phone", "internet": "globe world web", "rede": "network wifi",
    "bateria": "battery", "energia": "power bolt", "desligar": "power", "bloquear": "lock",
    "cadeado": "lock", "chave": "key", "estrela": "star", "coracao": "heart", "fogo": "fire flame",
    "raio": "bolt lightning flash", "luz": "light bulb lamp", "sol": "sun", "lua": "moon",
    "nuvem": "cloud", "lixo": "trash delete", "salvar": "save disk", "copiar": "copy", "colar": "paste clipboard",
    "recortar": "cut scissors", "buscar": "search", "configurar": "settings cog gear", "ajustes": "settings cog gear",
    "mais": "plus add", "menos": "minus remove", "tocar": "play", "pausar": "pause", "parar": "stop",
    "gravar": "record", "proximo": "next forward skip", "anterior": "previous back", "voltar": "back arrow-left",
    "seta": "arrow", "usuario": "user person account", "pessoas": "users people group",
    "carrinho": "cart shopping", "dinheiro": "money cash dollar coin", "grafico": "chart graph",
    "navegador": "browser globe", "codigo": "code terminal", "terminal": "terminal console",
    "foguete": "rocket", "alvo": "target crosshair", "escudo": "shield", "gato": "cat", "cachorro": "dog",
    "carro": "car", "aviao": "airplane plane", "arvore": "tree", "flor": "flower", "comida": "food",
    "cafe": "coffee", "presente": "gift", "espada": "sword", "coroa": "crown", "caveira": "skull",
    "lol": "leagueoflegends", "league": "leagueoflegends", "epic": "epicgames", "cs": "counterstrike",
    "gog": "gogdotcom", "ps": "playstation", "obs": "obsstudio", "rocket": "rocket",
    "bandeira": "flag", "brasil": "br brazil", "rosto": "face", "sorriso": "smile", "robo": "robot",
}

_trava = threading.Lock()
_zips, _indice = {}, None


def indice():
    global _indice
    if _indice is None:
        arquivo = PASTA / "indice.json"
        _indice = (json.loads(arquivo.read_text(encoding="utf-8")) if arquivo.exists()
                   else {"info": {}, "icones": {}})
    return _indice


def buscar(texto, pacote="", inicio=0, limite=120):
    texto = texto.strip().lower().translate(str.maketrans("áàâãéêíóôõúç", "aaaaeeiooouc"))
    termos = [t for palavra in texto.split() for t in PT.get(palavra, palavra).split()]
    por_pacote = {}
    for nome_pacote, nomes in indice()["icones"].items():
        if pacote and nome_pacote != pacote:
            continue
        for nome in nomes:
            nota = 2
            if termos:
                nota = min(0 if nome == t else 1 if nome.startswith(t) else 2 if t in nome else 9 for t in termos)
            if nota < 9:
                if nome_pacote == "jogos":
                    nota = -1  # os estilizados vêm primeiro
                por_pacote.setdefault(nome_pacote, []).append((nota, len(nome), nome))
    achados = []
    for nome_pacote, lista in por_pacote.items():
        lista.sort()
        # intercala os pacotes, para a primeira página ter estilos variados
        achados += [(nota, posicao, tamanho, nome_pacote, nome)
                    for posicao, (nota, tamanho, nome) in enumerate(lista)]
    # sem busca e sem pacote escolhido, também começa pelos de jogos
    achados.sort()
    return {"total": len(achados), "icones": [f"{a[3]}:{a[4]}" for a in achados[inicio:inicio + limite]]}


def svg(identificador, cor="ffffff"):
    """SVG na cor pedida (os coloridos ficam como são), ou None se não existir."""
    m = ID.fullmatch(identificador)
    if not m or not re.fullmatch(r"[0-9a-fA-F]{6}", cor) or m[1] not in indice()["info"]:
        return None
    try:
        with _trava:
            if m[1] not in _zips:
                _zips[m[1]] = zipfile.ZipFile(PASTA / f"{m[1]}.zip")
            texto = _zips[m[1]].read(f"{m[2]}.svg").decode("utf-8")
    except (KeyError, OSError):
        return None
    inicio = texto.find("<svg")
    fim = texto.find(">", inicio)
    raiz, resto = texto[inicio:fim], texto[fim:]
    raiz = re.sub(r'\s(width|height)="[^"]*"', "", raiz) + ' width="96" height="96"'
    if indice()["info"][m[1]]["colorido"]:
        return (raiz + resto).replace("currentColor", f"#{cor}")
    if not re.search(r"\sfill=", raiz):
        raiz += f' fill="#{cor}"'
    resto = re.sub(r'fill="#(212121|000|000000)"', f'fill="#{cor}"', resto)
    return (raiz + resto).replace("currentColor", f"#{cor}")
