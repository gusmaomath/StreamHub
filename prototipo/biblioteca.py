"""Ícones e sons que a pessoa adiciona. Ficam em dados/, com o nome tirado do conteúdo."""
import base64
import hashlib
import io
import json
import re
import threading
from pathlib import Path

from PIL import Image

PASTAS = {"icone": "meus-icones", "som": "sons"}
NOME = {"icone": re.compile(r"[0-9a-f]{32}\.png"), "som": re.compile(r"[0-9a-f]{32}\.(mp3|wav|wma)")}
TAMANHO = 3_500_000
_trava = threading.RLock()
dados = Path("dados")


def iniciar(pasta):
    global dados
    dados = Path(pasta)


def _indice(tipo):
    try:
        lido = json.loads((dados / PASTAS[tipo] / "indice.json").read_text(encoding="utf-8"))
        return {a: str(n) for a, n in lido.items() if NOME[tipo].fullmatch(a)}
    except (OSError, ValueError, AttributeError):
        return {}


def _gravar(tipo, indice):
    (dados / PASTAS[tipo] / "indice.json").write_text(json.dumps(indice, ensure_ascii=False), encoding="utf-8")


def lista(tipo):
    """[(arquivo, nome)] em ordem de nome."""
    with _trava:
        return sorted(((a, n) for a, n in _indice(tipo).items() if caminho(tipo, a)),
                      key=lambda x: x[1].lower())


def caminho(tipo, arquivo):
    """O arquivo guardado, ou None. Só aceita os nomes que a própria biblioteca cria."""
    alvo = dados / PASTAS[tipo] / str(arquivo)
    return alvo if NOME[tipo].fullmatch(str(arquivo)) and alvo.is_file() else None


def guardar(tipo, arquivo, conteudo, nome):
    with _trava:
        (dados / PASTAS[tipo]).mkdir(parents=True, exist_ok=True)
        (dados / PASTAS[tipo] / arquivo).write_bytes(conteudo)
        _gravar(tipo, {**_indice(tipo), arquivo: nome[:60]})


def adicionar(tipo, nome_original, base):
    bruto = base64.b64decode(base, validate=True)
    if not 0 < len(bruto) <= TAMANHO:
        raise ValueError("arquivo grande demais (máximo de 3,5 MB)")
    nome = Path(str(nome_original)).stem.strip() or "sem nome"
    if tipo == "icone":
        try:
            imagem = Image.open(io.BytesIO(bruto))
            if imagem.format != "PNG" or max(imagem.size) > 512:
                raise ValueError("imagem não reconhecida")
            saida = io.BytesIO()
            imagem.convert("RGBA").save(saida, "PNG")
        except OSError:
            raise ValueError("imagem não reconhecida") from None
        bruto, extensao = saida.getvalue(), ".png"
    else:
        extensao = Path(str(nome_original)).suffix.lower()
    arquivo = hashlib.sha256(bruto).hexdigest()[:32] + extensao
    if not NOME[tipo].fullmatch(arquivo):
        raise ValueError("use um arquivo .mp3, .wav ou .wma")
    guardar(tipo, arquivo, bruto, nome)
    return arquivo


def remover(tipo, arquivo):
    with _trava:
        alvo = caminho(tipo, arquivo)
        if alvo:
            alvo.unlink()
        _gravar(tipo, {a: n for a, n in _indice(tipo).items() if a != arquivo})


def restaurar(z):
    """Traz os ícones e sons guardados numa cópia de segurança, sem apagar os atuais."""
    for tipo, pasta in PASTAS.items():
        try:
            nomes = json.loads(z.read(f"{pasta}/indice.json"))
        except (KeyError, ValueError):
            continue
        for arquivo, nome in nomes.items():
            if NOME[tipo].fullmatch(arquivo) and f"{pasta}/{arquivo}" in z.namelist():
                guardar(tipo, arquivo, z.read(f"{pasta}/{arquivo}"), str(nome))


# ---------- os ícones entram na busca como mais um pacote, "meu" ----------

def info():
    return {"titulo": "Meus ícones", "total": len(lista("icone")), "colorido": True, "licenca": "sua"}


def buscar(texto):
    texto = texto.strip().lower()
    return [f"meu:{a[:-4]}" for a, n in lista("icone") if texto in n.lower()]


def svg(ident):
    alvo = caminho("icone", f"{ident}.png")
    if not alvo:
        return None
    imagem = base64.b64encode(alvo.read_bytes()).decode()
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 96 96" width="96" height="96">'
            f'<image width="96" height="96" href="data:image/png;base64,{imagem}"/></svg>')
