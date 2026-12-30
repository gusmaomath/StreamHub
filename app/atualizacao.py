"""Aviso de atualização pelos releases do GitHub.

O arquivo versao.json diz a versão e o repositório; quem preenche é a montagem
do release (.github/workflows/release.yml). Sem repositório, nada é consultado.
"""
import hashlib
import json
import os
import re
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

PASTA = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))
INSTALADOR = "StreamHub-Instalar.exe"
_cache = {"quando": 0.0, "release": None}


def versao():
    try:
        dados = json.loads((PASTA / "versao.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        dados = {}
    return str(dados.get("versao", "1.0.0")), str(dados.get("repo", ""))


def numeros(texto):
    try:
        return tuple(int(p) for p in texto.lstrip("vV").split("."))
    except ValueError:
        return ()


def _pedir(url, prazo=15, metodo="GET"):
    pedido = urllib.request.Request(url, headers={"User-Agent": "StreamHub"}, method=metodo)
    return urllib.request.urlopen(pedido, timeout=prazo)


def ultimo_release(repo, agora=False):
    """Etiqueta do release mais novo, como "v1.2.3", ou None se não deu para consultar.

    Lê para onde a página /releases/latest leva. A API do GitHub só aceita 60
    consultas por hora de cada internet, e quando esgotava o app não achava versão nova.
    """
    if agora or time.time() - _cache["quando"] > 3600:  # sozinho, no máximo uma consulta por hora
        _cache["quando"] = time.time()
        try:
            with _pedir(f"https://github.com/{repo}/releases/latest", metodo="HEAD") as r:
                antes, marca, etiqueta = r.geturl().partition("/releases/tag/")
                _cache["release"] = etiqueta if marca and numeros(etiqueta) else None
        except (urllib.error.URLError, TimeoutError, ValueError, OSError):
            _cache["release"] = None
    return _cache["release"]


def situacao(agora=False):
    """`agora` ignora a resposta guardada (botão "Procurar atualizações")."""
    atual, repo = versao()
    release = ultimo_release(repo, agora) if repo else None
    nova = release or ""
    return {"consultou": release is not None, "atual": atual, "nova": nova.lstrip("vV") if numeros(nova) > numeros(atual) else "",
            "pagina": f"https://github.com/{repo}/releases/latest" if repo else ""}


def baixar():
    """Baixa o instalador do release novo e confere o SHA-256 publicado junto dele."""
    nova = situacao()["nova"]
    if not nova:
        raise ValueError("não há versão nova")
    repo = versao()[1]
    url = f"https://github.com/{repo}/releases/download/{ultimo_release(repo)}/{INSTALADOR}"
    try:
        with _pedir(url + ".sha256") as r:
            digest = (r.read(200).decode("ascii").split() or [""])[0].lower()
    except (urllib.error.URLError, UnicodeDecodeError, TimeoutError, OSError):
        digest = ""
    if not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError("não consegui conferir o arquivo; baixe pela página do release")
    destino = Path(tempfile.mkdtemp(prefix="streamhub-")) / INSTALADOR
    soma, total = hashlib.sha256(), 0
    with _pedir(url, 60) as r, destino.open("wb") as f:
        while bloco := r.read(1 << 20):
            total += len(bloco)
            if total > 500_000_000:
                raise ValueError("arquivo grande demais")
            soma.update(bloco)
            f.write(bloco)
    if soma.hexdigest() != digest:
        os.remove(destino)
        raise ValueError("o arquivo baixado não confere; tente de novo")
    return destino
