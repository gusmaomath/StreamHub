"""Português, inglês e espanhol. O texto em português é a chave; idiomas.txt traz as traduções."""
import ctypes
import json
import re
import sys
from pathlib import Path

IDIOMAS = ("pt", "en", "es")
RECURSOS = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))
_pasta, _escolha, _tabelas = None, "", {}


def _tabela(idioma):
    if not _tabelas:
        _tabelas.update(en={}, es={})
        for linha in (RECURSOS / "idiomas.txt").read_text(encoding="utf-8").splitlines():
            if linha and not linha.startswith("#"):
                pt, en, es = (p.replace("\\n", "\n") for p in linha.split(" ~ "))
                _tabelas["en"][pt], _tabelas["es"][pt] = en, es
    return _tabelas.get(idioma, {})


def do_windows():
    principal = ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF
    return {0x16: "pt", 0x0A: "es"}.get(principal, "en")


def configurar(pasta):
    """Lê o que foi escolhido em Ajustes (guardado na pasta de dados)."""
    global _pasta, _escolha
    _pasta = Path(pasta)
    try:
        lido = (_pasta / "idioma.txt").read_text(encoding="utf-8").strip()
    except OSError:
        lido = ""
    _escolha = lido if lido in IDIOMAS else ""


def escolher(idioma):
    global _escolha
    _escolha = idioma if idioma in IDIOMAS else ""
    if _pasta:
        _pasta.mkdir(parents=True, exist_ok=True)
        (_pasta / "idioma.txt").write_text(_escolha, encoding="utf-8")


def atual():
    return _escolha or do_windows()


def t(texto):
    """Traduz uma frase; "{}" na chave vale por um trecho variável."""
    idioma = atual()
    if idioma == "pt" or not isinstance(texto, str):
        return texto
    tabela = _tabela(idioma)
    if texto in tabela:
        return tabela[texto]
    for pt, outro in tabela.items():
        if "{}" in pt:
            achou = re.fullmatch("(.*?)".join(map(re.escape, pt.split("{}"))), texto, re.S)
            if achou:
                return outro.format(*[tabela.get(g, g) for g in achou.groups()])
    return texto


def script():
    """O que a página carrega em /idioma.js: o idioma, a tabela dele e quem traduz a tela."""
    idioma = atual()
    dados = f"const IDIOMA={json.dumps(idioma)}, ESCOLHA_IDIOMA={json.dumps(_escolha)}, DIC={json.dumps(_tabela(idioma), ensure_ascii=False)};\n"
    return dados + (RECURSOS / ("idioma.js" if hasattr(sys, "_MEIPASS") else "interface/idioma.js")).read_text(encoding="utf-8")
