"""O StreamHub: guarda o perfil, controla o aparelho e executa as ações.

  python servidor.py   ->  http://127.0.0.1:8737  (a página é só o editor)

Só aceita conexões deste computador.
"""
import base64
import io
import json
import os
import queue
import re
import subprocess
import sys
import threading
import time
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from PIL import Image, ImageChops, ImageDraw, ImageFont

import acoes
import ambiente
import atualizacao
import audio
import cabo
import biblioteca
import discord_rpc
import extras
import ia
import icones
import idioma
import logi
import mercado
import metricas
import microfone
import pacote
import plugins
import sensor
import som
import visor

AQUI = Path(__file__).parent
# no executável os arquivos da interface ficam na raiz; rodando do código, na pasta interface
INTERFACE = AQUI if getattr(sys, "frozen", False) else AQUI / "interface"
import d6  # noqa: E402
import aparelhos  # noqa: E402  (usa o d6)

DADOS = Path(os.environ.get("D6_DADOS") or icones.BASE / "dados")
biblioteca.iniciar(DADOS)
ARQUIVO = DADOS / "perfil.json"
PORTA = int(os.environ.get("D6_PORTA") or 8737)
SEM_APARELHO = os.environ.get("D6_SEM_APARELHO") == "1"
HOSTS = {f"127.0.0.1:{PORTA}", f"localhost:{PORTA}"}
NOME_IMAGEM = re.compile(r"[0-9a-f]{32}\.(png|jpg|jpeg)")

trava = threading.RLock()
clientes = set()
situacao = {"aparelho": False, "motivo": "procurando o aparelho", "modelo": "fifine D6", "colunas": 5, "linhas": 3}


# ---------- perfil ----------

def validar_teclas(teclas, nivel=0):
    if nivel > 8 or not isinstance(teclas, list) or not 6 <= len(teclas) <= 36:
        raise ValueError("teclas")
    for t in teclas:
        if t is None:
            continue
        for campo in ("type", "title", "icon", "color", "value"):
            if not isinstance(t[campo], str):
                raise ValueError(campo)
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", t.get("iconColor", "#ffffff")):
            raise ValueError("cor do ícone")
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", t["color"]):
            raise ValueError("cor")
        if not re.fullmatch(r"[a-z0-9]{0,10}", str(t.get("formato", ""))):
            raise ValueError("formato")
        for campo in ("cor2", "borda", "titCor"):
            if t.get(campo) and not re.fullmatch(r"#[0-9a-fA-F]{6}", t[campo]):
                raise ValueError(campo)
        if t.get("titPos", "") not in ("", "cima", "meio", "oculto"):
            raise ValueError("posição do título")
        for campo, menor, maior in (("titTam", 10, 26), ("icoTam", 40, 140), ("volume", 0, 100)):
            if campo in t and not (isinstance(t[campo], int) and menor <= t[campo] <= maior):
                raise ValueError(campo)
        if t.get("image") and not NOME_IMAGEM.fullmatch(t["image"]):
            raise ValueError("imagem")
        if t["type"] == "plugin":
            if not (re.fullmatch(r"[0-9A-F]{32}", t["ctx"]) and isinstance(t["uuid"], str)
                    and isinstance(t.get("settings", {}), dict)):
                raise ValueError("plugin")
        if "keys" in t:
            validar_teclas(t["keys"], nivel + 1)


def validar(estado):
    if not 1 <= len(estado["perfis"]) <= 20 or not all(re.fullmatch(r"[a-z0-9]{1,12}", i) for i in estado["perfis"]):
        raise ValueError("perfis")
    for p in estado["perfis"].values():
        if not isinstance(p["nome"], str):
            raise ValueError("nome")
        validar_teclas(p["keys"])
    for p in estado["perfis"].values():
        if not isinstance(p.get("app", ""), str):
            raise ValueError("programa do perfil")
    estado["brilho"] = max(20, min(100, int(estado["brilho"])))
    if not re.fullmatch(r"(#[0-9a-fA-F]{6})?", estado.get("tema", "")):
        raise ValueError("tema")
    estado["escurecer"] = max(0, min(120, int(estado.get("escurecer", 0))))
    estado["autoatualizar"] = bool(estado.get("autoatualizar", True))
    estado["destaque"] = bool(estado.get("destaque", False))
    if "padrao" in estado:  # aparência das teclas novas: valida como se fosse uma tecla
        padrao = estado["padrao"]
        campos = {"color", "cor2", "borda", "titPos", "titCor", "titTam", "icoTam", "iconColor"}
        if not isinstance(padrao, dict) or not set(padrao) <= campos:
            raise ValueError("padrão")
        validar_teclas([{"type": "", "title": "", "icon": "", "value": "", "color": "#000000", **padrao}] + [None] * 5)
    return estado


def exportar_parte(corpo):
    """O perfil inteiro, ou a pasta que está na tecla `tecla` da pasta aberta."""
    perfil = app["estado"]["perfis"][app["perfil"]]
    if corpo.get("tecla") is None:
        tipo, nome, teclas, dona = "perfil", perfil["nome"], perfil["keys"], None
    else:
        dona = teclas_atuais()[int(corpo["tecla"])]
        if not dona or "keys" not in dona:
            raise ValueError("essa tecla não é uma pasta")
        tipo, nome, teclas = "pasta", dona.get("title") or dona.get("name") or "Pasta", dona["keys"]
    return {"arquivo": pacote.exportar(extras.pasta_de_copias(), DADOS, tipo, nome, teclas, dona)}


def _completar(teclas):
    """Garante os campos obrigatórios e o tamanho do aparelho atual."""
    for t in teclas:
        if t:
            for campo, padrao in (("type", ""), ("title", ""), ("icon", "star"), ("color", "#181b22"), ("value", "")):
                t.setdefault(campo, padrao)
            if isinstance(t.get("keys"), list):
                _completar(t["keys"])
    teclas.extend([None] * (total_de_teclas() - len(teclas)))


def importar_parte(corpo):
    """Sem `confirmar`, só conta o que o arquivo faz; nada é gravado."""
    conteudo, imagens = pacote.abrir(base64.b64decode(corpo["dados"], validate=True), NOME_IMAGEM)
    _completar(conteudo["keys"])
    validar_teclas(conteudo["keys"])
    feitas = pacote.acoes(conteudo["keys"])
    if not corpo.get("confirmar"):
        return {"tipo": conteudo["tipo"], "nome": conteudo["nome"], "acoes": feitas,
                "teclas": sum(1 for t in conteudo["keys"] if t)}
    atuais = teclas_atuais()
    livre = next((i for i, t in enumerate(atuais[:total_de_teclas()]) if not t), None)
    estado = json.loads(json.dumps(app["estado"]))  # só troca se o resultado for válido
    if conteudo["tipo"] == "pasta" and livre is not None:
        destino = estado["perfis"][app["perfil"]]["keys"]
        for i in app["caminho"]:
            destino = destino[i]["keys"]
        dona = {**(conteudo.get("tecla") or {}), "keys": conteudo["keys"]}
        for campo, padrao in (("type", "folder"), ("title", conteudo["nome"]), ("icon", "folder"),
                              ("color", "#181b22"), ("value", "")):
            dona.setdefault(campo, padrao)
        destino[livre] = dona
        onde = f"Pasta colocada na tecla {livre + 1}"
    else:
        ident = pacote.novo_id(estado["perfis"])
        estado["perfis"][ident] = {"nome": conteudo["nome"] or "Importado", "keys": conteudo["keys"]}
        onde = f"Perfil \"{estado['perfis'][ident]['nome']}\" criado"
    novo = validar(estado)
    (DADOS / "imagens").mkdir(parents=True, exist_ok=True)
    for nome, bruto in imagens.items():
        (DADOS / "imagens" / nome).write_bytes(bruto)
    pacote.trazer_biblioteca(base64.b64decode(corpo["dados"]))
    app["estado"] = novo
    app["versao"] += 1
    salvar()
    avisar({"versao": app["versao"]})
    return {"feito": onde}


def total_de_teclas():
    return situacao["colunas"] * situacao["linhas"]


def ampliar(teclas, total):
    """Completa as listas para um aparelho maior. Nunca encurta: nada se perde ao trocar de modelo."""
    mudou = len(teclas) < total
    teclas.extend([None] * (total - len(teclas)))
    for t in teclas:
        if t and "keys" in t:
            mudou |= ampliar(t["keys"], total)
    return mudou


def usar_modelo(modelo):
    """Adota o formato do aparelho conectado e o guarda para quando ele estiver desligado."""
    situacao.update(modelo=modelo.nome, colunas=modelo.colunas, linhas=modelo.linhas)
    plugins.GRADE.update(columns=modelo.colunas, rows=modelo.linhas)
    mudou = False
    for p in app["estado"]["perfis"].values():
        mudou |= ampliar(p["keys"], modelo.teclas)
    if mudou:
        app["versao"] += 1
        salvar()
    DADOS.mkdir(parents=True, exist_ok=True)
    (DADOS / "aparelho.json").write_text(json.dumps({"modelo": modelo.nome}), encoding="utf-8")


def ultimo_modelo():
    """O último aparelho usado (D6_MODELO força um, para testar a tela)."""
    nome = os.environ.get("D6_MODELO")
    if not nome:
        try:
            nome = json.loads((DADOS / "aparelho.json").read_text(encoding="utf-8"))["modelo"]
        except (OSError, ValueError, KeyError, TypeError):
            nome = ""
    return next((m for m in aparelhos.MODELOS if m.nome == nome), aparelhos.MODELOS[0])


def carregar():
    # um perfil estragado não impede o programa de abrir: tenta a versão anterior
    for arquivo in (ARQUIVO, ARQUIVO.with_suffix(".bak")):
        if not arquivo.exists():
            continue
        try:
            return validar(json.loads(arquivo.read_text(encoding="utf-8")))
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as erro:
            print(f"perfil ilegível ({arquivo.name}): {erro}", flush=True)
            if arquivo == ARQUIVO:  # guardado à parte, para não se perder
                os.replace(ARQUIVO, ARQUIVO.with_suffix(".quebrado"))
    vazio = {"nome": idioma.t("Meu perfil"), "keys": [None] * 15}
    return {"brilho": 100, "perfis": {"p": vazio, "s": {"nome": idioma.t("Novo perfil"), "keys": [None] * 15}}}


def salvar():
    DADOS.mkdir(parents=True, exist_ok=True)
    temporario = ARQUIVO.with_suffix(".tmp")
    temporario.write_text(json.dumps(app["estado"], ensure_ascii=False), encoding="utf-8")
    if ARQUIVO.exists():
        os.replace(ARQUIVO, ARQUIVO.with_suffix(".bak"))
    os.replace(temporario, ARQUIVO)


app = {"estado": None, "versao": 1, "perfil": "p", "caminho": []}


PORTA_PLUGINS = int(os.environ.get("D6_PORTA_PLUGINS") or PORTA + 1000)
host = None
APERTAVEIS = ("mic.toggle", "som.", "spvol.", "sp.agora", "dc.", "audio.")  # mostram valor e também agem
piscando = {}  # chave da tecla -> (cor, até quando)
antigo_aberto = threading.Event()
cronometros = {}  # (perfil, caminho, tecla) -> [fim ou None, segundos restantes]
pomodoros = {}  # (perfil, caminho, tecla) -> {desde, gasto, toque}


def chave(indice):
    return app["perfil"], tuple(app["caminho"]), indice


def restante(c):
    return max(0, c[0] - time.time()) if c[0] else c[1]


def valor_da_tecla(tecla, indice):
    """(texto, legenda[, imagem]) das teclas que mudam sozinhas, ou None."""
    if tecla["type"] == "plugin":
        v = host and host.vivo.get(tecla["ctx"])
        if not v:
            return None
        imagem = f"/plugin-imagem/{tecla['ctx']}?n={v['n']}" if host.desenho(tecla)[0] else ""
        titulo = v.get("titulo") or ""
        if not imagem and titulo.strip():  # só texto (sensores): mostra grande
            grande, _, resto = titulo.strip().partition("\n")
            return grande, resto, ""
        return "", titulo, imagem
    if tecla["type"].startswith("mkt."):
        return mercado.valor(tecla["type"], tecla.get("value", ""), tecla.get("formato", ""))
    if tecla["type"] == "logi.bat":
        return logi.valor(tecla.get("value", ""))
    if tecla["type"].startswith(("som.", "spvol.")):
        return acoes.valor_de_som(tecla["type"], tecla.get("value", ""))
    if tecla["type"].startswith("dc."):
        return discord_rpc.valor(tecla["type"])
    if tecla["type"].startswith("audio."):
        return audio.valor(tecla["type"])
    if tecla["type"] == "clima":
        return ambiente.clima(tecla.get("value", ""))
    if tecla["type"] == "ping":
        return ambiente.ping(tecla.get("value", ""))
    if tecla["type"] == "pomodoro":
        return pomodoro(tecla, chave(indice))
    if tecla["type"] != "timer":
        return acoes.valor_vivo(tecla["type"])
    c = cronometros.get(chave(indice))
    total = minutos(tecla) * 60
    s = int(restante(c) + 0.999) if c else total
    if c and not s:
        return "FIM", "toque"
    return f"{s // 60}:{s % 60:02}", "pausado" if c and not c[0] else ""


def minutos(tecla):
    v = tecla.get("value", "").strip()
    return min(int(v), 999) if v.isdigit() and int(v) else 5


def cronometrar(tecla, indice):
    k = chave(indice)
    c = cronometros.get(k)
    if c is None:
        cronometros[k] = [time.time() + minutos(tecla) * 60, 0]
    elif not restante(c):
        del cronometros[k]
    elif c[0]:
        cronometros[k] = [None, restante(c)]
    else:
        cronometros[k] = [time.time() + c[1], 0]


def tempos_do_pomodoro(tecla):
    """"25/5" -> segundos de foco e de pausa."""
    achado = re.fullmatch(r"\s*(\d{1,3})\s*/\s*(\d{1,3})\s*", tecla.get("value", ""))
    foco, pausa = (int(achado[1]), int(achado[2])) if achado else (25, 5)
    return (foco or 25) * 60, (pausa or 5) * 60


def pomodoro(tecla, k, agora=None):
    """(tempo, "fase\nfração\nalerta"). Foco, depois pausa, depois volta ao começo."""
    agora = time.time() if agora is None else agora
    foco, pausa = tempos_do_pomodoro(tecla)
    c = pomodoros.get(k)
    gasto = 0 if not c else c["gasto"] + (agora - c["desde"] if c["desde"] else 0)
    if gasto >= foco + pausa:
        del pomodoros[k]
        c, gasto = None, 0
    if not c:
        return f"{foco // 60}:00", "foco\n0\n"
    fase, total, passado = ("foco", foco, gasto) if gasto < foco else ("pausa", pausa, gasto - foco)
    falta = int(total - passado + 0.999)
    alerta = "alerta" if fase == "pausa" and passado < 6 else ""
    nome = fase if c["desde"] else "pausado"
    return f"{falta // 60}:{falta % 60:02}", f"{nome}\n{passado / total:.3f}\n{alerta}"


def tocar_pomodoro(k, agora=None):
    """Toque inicia, pausa e continua; dois toques seguidos zeram."""
    agora = time.time() if agora is None else agora
    c = pomodoros.get(k)
    if c is None:
        pomodoros[k] = {"desde": agora, "gasto": 0, "toque": agora}
    elif agora - c["toque"] < 0.7:
        del pomodoros[k]
    elif c["desde"]:
        pomodoros[k] = {"desde": None, "gasto": c["gasto"] + agora - c["desde"], "toque": agora}
    else:
        pomodoros[k] = {"desde": agora, "gasto": c["gasto"], "toque": agora}


ESCALA_DA_TELA = 4  # as teclas da tela do programa podem ser ampliadas; o aparelho usa 100x100


def vivos():
    """Valores das teclas da pasta aberta que mudam sozinhas."""
    achados = {}
    for i, t in enumerate(teclas_atuais()):
        v = t and valor_da_tecla(t, i)
        if v and (visor.cuida(t["type"]) or t["type"] in COM_ESTADO):  # a tela mostra o mesmo desenho do aparelho
            png = io.BytesIO()
            imagem_final(t, v, escala=ESCALA_DA_TELA).save(png, "PNG", compress_level=3)
            v = (v[0], v[1], "data:image/png;base64," + base64.b64encode(png.getvalue()).decode())
        if v:
            achados[i] = v
    return achados


def recado_de_valores(valores):
    """Os valores dizem de que pasta são, para a tela não pintar os de uma na outra."""
    return {"valores": valores, "onde": [app["perfil"], list(app["caminho"])]}


def teclas_atuais():
    """Teclas da pasta aberta; encurta o caminho se a pasta deixou de existir."""
    if app["perfil"] not in app["estado"]["perfis"]:
        app["perfil"], app["caminho"] = next(iter(app["estado"]["perfis"])), []
    teclas, validos = app["estado"]["perfis"][app["perfil"]]["keys"], []
    for i in app["caminho"]:
        if not (teclas[i] and "keys" in teclas[i]):
            break
        validos.append(i)
        teclas = teclas[i]["keys"]
    app["caminho"] = validos
    return teclas


def avisar(msg):
    with trava:
        for fila in clientes:
            fila.put(msg)


def navegacao():
    return {"nav": {"perfil": app["perfil"], "caminho": app["caminho"]}}


def vigiar_programa_antigo():
    """Fora da thread do aparelho, para não atrasar a leitura das teclas."""
    while True:
        (antigo_aberto.set if d6.programa_antigo_aberto() else antigo_aberto.clear)()
        time.sleep(3)


def piscar(k, cor, segundos):
    piscando[k] = (cor, time.time() + segundos)


def apertar(indice):
    with trava:
        atuais = teclas_atuais()
        tecla = atuais[indice] if indice < len(atuais) else None
        if not tecla:
            return
        if "keys" in tecla:
            app["caminho"].append(indice)
            return avisar(navegacao())
        if tecla["type"] == "back":
            del app["caminho"][-1:]
            return avisar(navegacao())
        if tecla["type"] == "timer":
            cronometrar(tecla, indice)
            return avisar(recado_de_valores(vivos()))
        if tecla["type"] == "pomodoro":
            tocar_pomodoro(chave(indice))
            return avisar(recado_de_valores(vivos()))
        if not tecla["type"].startswith(APERTAVEIS) and valor_da_tecla(tecla, indice):
            return
        if tecla["type"] in ("deck.mais", "deck.menos"):
            passo = 10 if tecla["type"] == "deck.mais" else -10
            app["estado"]["brilho"] = max(20, min(100, app["estado"]["brilho"] + passo))
            app["versao"] += 1
            salvar()
            return avisar({"versao": app["versao"]})
        tecla = dict(tecla)
        k = chave(indice)
        # toque repetido enquanto o programa ainda está abrindo
        if tecla["type"] == "open" and piscando.get(k, ("", 0))[1] > time.time():
            return
        borda = "#ffffff" if app["estado"].get("destaque") else ""  # sem borda, ainda segura o toque repetido
        piscar(k, borda, 1.5 if tecla["type"] == "open" else 0.25)
        if tecla["type"] == "plugin":
            if not (host and host.apertar(tecla, indice)):
                piscar(k, "#ff3b4e", 1.2)
                avisar({"aviso": f"{tecla.get('name')}: o plugin ainda não respondeu"})
            return

    def rodar():
        frase = acoes.executar(tecla)
        if frase.startswith("Não funcionou") or frase.endswith("não disponível"):
            piscar(k, "#ff3b4e", 1.2)
        print(f"ação {tecla['type']}: {frase}", flush=True)
        if tecla["type"].startswith(APERTAVEIS):
            with trava:
                avisar(recado_de_valores(vivos()))
        if frase:
            avisar({"aviso": frase})

    threading.Thread(target=rodar, daemon=True).start()


# ---------- desenho das teclas ----------

def fonte(tamanho):
    try:
        return ImageFont.truetype("segoeui.ttf", tamanho)
    except OSError:
        return ImageFont.load_default(size=tamanho)


def escrever(d, titulo, base, tecla=None):
    """Título curto embaixo; com várias linhas (sensores), no meio."""
    tecla = tecla or {}
    posicao, tamanho = tecla.get("titPos", ""), tecla.get("titTam", 16)
    if posicao == "oculto":
        return
    linhas = [linha[:11] for linha in titulo.strip().split("\n")[:3]]
    y = {"cima": 14, "meio": 50}.get(posicao, base if len(linhas) == 1 else 72 if base > 80 else 58)
    d.multiline_text((50, y), "\n".join(linhas), font=fonte(tamanho), fill=tecla.get("titCor") or "white",
                     anchor="mm", align="center", stroke_width=2, stroke_fill="black")


def fundo(tecla):
    """Cor lisa, ou degradê de cima para baixo quando há uma segunda cor."""
    base = Image.new("RGB", (100, 100), tecla["color"])
    if tecla.get("cor2"):
        mascara = Image.linear_gradient("L").resize((100, 100))
        base.paste(Image.new("RGB", (100, 100), tecla["cor2"]), (0, 0), mascara)
    return base


# teclas de liga/desliga: ficam com o ícone; desativado, o desenho fica vermelho
COM_ESTADO = ("mic.toggle", "dc.mute", "dc.deafen")


def avermelhar(img, tecla):
    """Pinta de vermelho o que não é fundo (ícone e título)."""
    mascara = ImageChops.difference(img, fundo(tecla)).convert("L").point(lambda v: min(255, v * 2))
    return Image.composite(Image.new("RGB", img.size, visor.VERMELHO), img, mascara)


def desenhar(tecla, vivo=None, escala=1):
    """Imagem 100x100 de uma tecla (maior, se `escala`, nos valores ao vivo). `face` é o desenho do editor."""
    if not tecla:
        return Image.new("RGB", (100, 100), "black")
    if vivo and tecla["type"] in COM_ESTADO:
        img = desenhar(tecla)
        return avermelhar(img, tecla) if vivo[0] in ("MUDO", "SURDO") else img
    imagem = tecla.get("image")
    do_plugin, titulo_plugin = host.desenho(tecla) if host and tecla["type"] == "plugin" else (None, None)
    if tecla["type"] == "plugin":
        vivo = None
    if tecla.get("face") and not imagem and not vivo:
        cabecalho, _, corpo = tecla["face"].partition(",")
        if cabecalho == "data:image/png;base64":
            img = Image.open(io.BytesIO(base64.b64decode(corpo)), formats=["PNG"])
            if img.size == (100, 100):
                return img.convert("RGB")
    img = fundo(tecla)
    if vivo and visor.cuida(tecla["type"]):
        return visor.desenhar(tecla, vivo, img, metricas.fracao(tecla["type"], vivo[0]), escala)
    d = ImageDraw.Draw(img)
    titulo = tecla["title"] or titulo_plugin or (vivo[1] if vivo else "")
    if tecla.get("titPos") == "oculto":
        titulo = ""  # sem título, a imagem e o valor usam a tecla toda
    meio = 42 if titulo else 50
    if vivo:
        if "\n" in titulo:
            meio = 34
        d.text((50, meio), vivo[0], font=fonte(30 if len(vivo[0]) <= 5 else 22), fill="white", anchor="mm")
    elif do_plugin is not None:
        img.paste(do_plugin, (0, 0), do_plugin)
        if titulo:
            escrever(d, titulo, 86, tecla)
        return img
    elif tecla["type"] == "plugin" and titulo and not imagem:
        escrever(d, titulo, 50, tecla)
        return img
    elif imagem and (DADOS / "imagens" / imagem).is_file():
        lado = 72 if titulo else 100
        figura = Image.open(DADOS / "imagens" / imagem).convert("RGBA")
        figura.thumbnail((lado, lado))
        img.paste(figura, (50 - figura.width // 2, (4 if titulo else 50 - figura.height // 2)), figura)
    else:
        d.text((50, meio), idioma.t(tecla.get("name") or tecla["type"])[:10], font=fonte(16), fill="white", anchor="mm")
    if titulo:
        escrever(d, titulo, 86, tecla)
    return img


def imagem_final(tecla, vivo=None, borda="", escala=1):
    """A tecla pronta: em 100x100 para o aparelho, ou ampliada para a tela do programa."""
    try:
        img = desenhar(tecla, vivo, escala)
        if tecla and tecla["type"] == "pendente":
            img = img.point(lambda v: v * 3 // 10)  # apagada: ainda não funciona
        borda = borda or (tecla or {}).get("borda", "")
        if borda:
            lado = img.width
            ImageDraw.Draw(img).rectangle([0, 0, lado - 1, lado - 1], outline=borda, width=7 * lado // 100)
    except (OSError, ValueError):
        img = Image.new("RGB", (100, 100), "black")
    return img


# ---------- aparelho ----------

def mudar_situacao(ok, motivo=""):
    if (ok, motivo) != (situacao["aparelho"], situacao["motivo"]) or ok:
        situacao.update(aparelho=ok, motivo=motivo)
        print(f"aparelho: {situacao['modelo'] + ' conectado' if ok else motivo}", flush=True)
        avisar(dict(situacao))


def cuidar_do_aparelho():
    """Única thread que fala com o aparelho."""
    dev, enviadas, brilho, marca = None, [], None, None
    pagina, repintar = None, 0.0
    ultimo_sinal = ultima_checagem = ultimo_toque = 0.0
    parado = 0.0
    while True:
        try:
            agora = time.time()
            if agora - ultima_checagem >= 1:
                ultima_checagem = agora
                if dev and antigo_aberto.is_set() and dev.modelo.vid == 0x3142:
                    dev.fechar()
                    dev = None
                if not dev:
                    achado = aparelhos.procurar()
                    if not achado:
                        mudar_situacao(False, "aparelho não encontrado")
                    elif antigo_aberto.is_set() and achado[0].vid == 0x3142:
                        mudar_situacao(False, "feche o fifine Control Deck")
                    else:
                        modelo, caminho, caps = achado
                        dev = aparelhos.Aparelho(modelo, aparelhos.Canal(caminho, caps))
                        dev.iniciar()
                        with trava:
                            usar_modelo(modelo)
                        enviadas, brilho, marca = [None] * modelo.teclas, None, None
                        mudar_situacao(True)
                        avisar({"versao": app["versao"]})
                parado = extras.parado_ha()
            if not dev:
                time.sleep(0.5)
                continue
            with trava:
                teclas = teclas_atuais()
                valores = vivos()
                # o aparelho não avisa quando perde uma imagem: ao trocar de pasta vão todas,
                # e mais uma vez logo depois, para não sobrar figura da pasta anterior
                aqui = (app["perfil"], tuple(app["caminho"]))
                if aqui != pagina or (repintar and agora >= repintar):
                    repintar = agora + 0.6 if aqui != pagina else 0.0
                    pagina, marca, enviadas = aqui, None, [None] * len(enviadas)
                bordas = {i: piscando[chave(i)][0] for i in range(len(enviadas))
                          if chave(i) in piscando and piscando[chave(i)][1] > agora}
                nova_marca = (app["versao"], app["perfil"], tuple(app["caminho"]), str(valores), str(bordas), getattr(plugin_mudou, "contador", 0))
                novo_brilho = app["estado"]["brilho"]
                limite = app["estado"].get("escurecer", 0) * 60
                if limite and parado >= limite and agora - ultimo_toque >= limite:
                    novo_brilho = 0
                copia = ([dict(t) if t else None for t in teclas] + [None] * len(enviadas))[:len(enviadas)] \
                    if nova_marca != marca else None
            if novo_brilho != brilho:
                brilho = novo_brilho
                dev.brilho(brilho)
            if copia is not None:
                marca = nova_marca
                mudou = 0
                for i, tecla in enumerate(copia):
                    jpeg = aparelhos.converter(dev.modelo, i, imagem_final(tecla, valores.get(i), bordas.get(i, "")))
                    if jpeg != enviadas[i]:
                        dev.imagem(i, jpeg)
                        enviadas[i] = jpeg
                        mudou += 1
                if mudou:
                    dev.confirmar()
                    print(f"telas enviadas: {mudou}", flush=True)
            if agora - ultimo_sinal >= 8:
                dev.manter()
                ultimo_sinal = agora
            for posicao in dev.ler(50):
                print(f"tecla {posicao + 1}", flush=True)
                ultimo_toque = time.time()
                apertar(posicao)
        except OSError as erro:
            print(f"erro: {erro}", flush=True)
            if dev:
                dev.fechar()
                dev = None
            mudar_situacao(False, "conexão com o aparelho perdida")


# ---------- página ----------

class Pagina(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def permitido(self, exige_origem=False):
        # Recusa outros sites abertos no navegador tentando usar o aparelho.
        origem = self.headers.get("Origin")
        if origem is None:
            return not exige_origem and self.headers.get("Host") in HOSTS
        return self.headers.get("Host") in HOSTS and origem.startswith("http://") and origem[7:] in HOSTS

    def responder(self, status, tipo="text/plain", corpo=b""):
        self.send_response(status)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(corpo)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if tipo == "image/svg+xml":
            self.send_header("Content-Security-Policy", "default-src 'none'; img-src data:; style-src 'unsafe-inline'")
        self.end_headers()
        self.wfile.write(corpo)

    def json(self, dados, status=200):
        self.responder(status, "application/json", json.dumps(dados).encode())

    def do_GET(self):
        if not self.permitido():
            return self.responder(403)
        if self.path == "/":
            return self.responder(200, "text/html; charset=utf-8", (INTERFACE / "index.html").read_bytes())
        if self.path == "/estado":
            with trava:
                teclas_atuais()
                return self.json({**app, **situacao, "valores": vivos(), "programa": atualizacao.versao()[0]})
        url = urlsplit(self.path)
        if url.path.startswith("/plugin-imagem/"):
            tecla = achar(url.path[15:])
            desenho = host and tecla and host.desenho(tecla)[0]
            if not desenho:
                return self.responder(404)
            saida = io.BytesIO()
            desenho.save(saida, "PNG")
            return self.responder(200, "image/png", saida.getvalue())
        if url.path.startswith("/plugin-tela/"):
            with trava:
                tecla = achar(url.path[13:])
                return self.json({"url": host.endereco_da_tela(tecla) if host and tecla else ""})
        consulta = {k: v[0] for k, v in parse_qs(url.query).items()}
        if url.path == "/pacotes":
            return self.json({"meu": biblioteca.info(), **icones.indice()["info"]})
        if url.path == "/buscar":
            texto, pacote_ = consulta.get("q", "")[:60], consulta.get("pacote", "")
            inicio = max(0, int(consulta.get("inicio", "0") or 0))
            meus = biblioteca.buscar(texto) if pacote_ in ("", "meu") else []
            pagina = meus[inicio:inicio + 120]
            if pacote_ == "meu":
                return self.json({"total": len(meus), "icones": pagina})
            resto = icones.buscar(texto, pacote_, max(0, inicio - len(meus)), 120 - len(pagina))
            return self.json({"total": len(meus) + resto["total"], "icones": pagina + resto["icones"]})
        if url.path == "/virtual":
            return self.json(microfone.situacao())
        if url.path == "/biblioteca":
            return self.json({t: [{"arquivo": a, "nome": n} for a, n in biblioteca.lista(t)]
                              for t in biblioteca.PASTAS})
        if url.path.startswith("/icone/"):
            ident = url.path[7:]
            desenho = (biblioteca.svg(ident[4:]) if ident.startswith("meu:")
                       else icones.svg(ident, consulta.get("cor", "ffffff")))
            if not desenho:
                return self.responder(404)
            return self.responder(200, "image/svg+xml", desenho.encode())
        if url.path == "/atualizacao":
            return self.json(atualizacao.situacao(url.query == "agora=1"))
        if url.path == "/assistente":
            return self.responder(200, "text/html; charset=utf-8", (INTERFACE / "assistente.html").read_bytes())
        if url.path == "/idioma.js":
            return self.responder(200, "text/javascript; charset=utf-8", idioma.script().encode())
        if url.path == "/tokens.css":
            return self.responder(200, "text/css; charset=utf-8", (INTERFACE / "tokens.css").read_bytes())
        if url.path in ("/letras/geist.woff2", "/letras/jetbrains-mono.woff2"):
            return self.responder(200, "font/woff2", (INTERFACE / url.path[1:]).read_bytes())
        if url.path == "/audio":
            saida, _ = audio.aparelhos(audio.SAIDA)
            entrada, _ = audio.aparelhos(audio.ENTRADA)
            return self.json({"saida": saida, "mic": entrada})
        if url.path == "/sensor":
            return self.json(sensor.situacao())
        if url.path == "/discord":
            return self.json(discord_rpc.situacao())
        if url.path == "/ia/config":
            return self.json(ia.publica())
        if url.path == "/ia/evento":
            return self.json(ia.evento)
        if url.path == "/ia/microfones":
            return self.json(ia.microfones())
        if url.path == "/som":
            return self.json(sorted(som.programas()))
        if url.path == "/janelas":
            return self.json(extras.janelas_abertas())
        if url.path == "/jogos":
            try:
                return self.json(extras.jogos(DADOS / "imagens", acoes.programas()))
            except (OSError, ValueError, subprocess.SubprocessError):
                return self.json([])
        if url.path == "/ajustes":
            return self.json({"inicio": extras.inicia_com_windows(), "escondido": extras.inicia_escondido(),
                              "fifine": extras.fifine_no_inicio(), "copias": extras.copias(),
                              "pasta": str(extras.pasta_de_copias())})
        if url.path == "/logitech":
            return self.json(logi.aparelhos())
        if url.path == "/programas":
            try:
                return self.json(acoes.programas())
            except (OSError, ValueError, subprocess.SubprocessError):
                return self.json([])
        if self.path.startswith("/imagem/"):
            nome = self.path[8:]
            arquivo = DADOS / "imagens" / nome
            if not NOME_IMAGEM.fullmatch(nome) or not arquivo.is_file():
                return self.responder(404)
            tipo = "image/png" if nome.endswith(".png") else "image/jpeg"
            return self.responder(200, tipo, arquivo.read_bytes())
        if self.path != "/eventos":
            return self.responder(404)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        fila = queue.Queue()
        fila.put(dict(situacao))
        with trava:
            clientes.add(fila)
        try:
            while True:
                try:
                    linha = f"data: {json.dumps(fila.get(timeout=10))}\n\n"
                except queue.Empty:
                    linha = ": vivo\n\n"
                self.wfile.write(linha.encode())
                self.wfile.flush()
        except OSError:
            pass
        finally:
            with trava:
                clientes.discard(fila)

    def assistente(self, corpo):
        try:
            if self.path == "/ia/config":
                ia.gravar(corpo)
                return self.json({})
            if self.path == "/ia/modelos":
                return self.json({"modelos": ia.modelos()})
            if self.path == "/ia/perguntar":
                return self.json({"texto": ia.perguntar(corpo["mensagens"])})
            if self.path == "/ia/gravar":
                return self.json({"texto": ia.gravar_voz(corpo["ligar"] is True)})
            if self.path == "/ia/ditado":
                if not acoes.SIMULAR:
                    acoes.teclar([0x5B, 0x48])  # Win+H
                return self.json({})
            if self.path == "/ia/abrir":
                ia.chamar("abrir")
                return self.json({})
            return self.responder(404)
        except (ValueError, OSError) as erro:
            return self.json({"erro": str(erro)})

    def do_POST(self):
        if not self.permitido(exige_origem=True) or self.headers.get("Content-Type") != "application/json":
            return self.responder(403)
        try:
            tamanho = int(self.headers.get("Content-Length", 0))
            if not 0 < tamanho <= 5_000_000:
                return self.responder(413)
            corpo = json.loads(self.rfile.read(tamanho))
            if self.path.startswith("/ia/"):
                return self.assistente(corpo)  # fora da trava: a resposta pode demorar
            if self.path in ("/sensor/ligar", "/sensor/desligar"):  # fora da trava: espera o Windows
                try:
                    (sensor.ativar if self.path == "/sensor/ligar" else sensor.desativar)()
                except (ValueError, OSError, KeyError, zipfile.BadZipFile) as erro:
                    return self.json({"erro": str(erro)})
                return self.json({})
            if self.path == "/idioma":
                idioma.escolher(corpo.get("idioma"))
                return self.json({})
            if self.path == "/tema":
                tema_mudou(corpo.get("escolha") if corpo.get("escolha") in ("claro", "escuro") else "")
                return self.json({})
            if self.path == "/virtual/instalar":  # fora da trava: espera o Windows
                try:
                    cabo.instalar()
                except (ValueError, OSError, zipfile.BadZipFile) as erro:
                    return self.json({"erro": str(erro)})
                microfone.recarregar()
                return self.json({})
            if self.path.startswith("/discord/"):
                try:
                    if self.path == "/discord/esquecer":
                        discord_rpc.esquecer()
                    elif self.path == "/discord/conectar":
                        if corpo.get("id") or corpo.get("segredo"):
                            discord_rpc.configurar(corpo)
                        discord_rpc.autorizar()
                    else:
                        return self.responder(404)
                except (ValueError, OSError) as erro:
                    return self.json({"erro": str(erro)})
                return self.json({})
            if self.path == "/atualizar":  # baixa fora da trava e entrega ao instalador
                try:
                    instalador = atualizacao.baixar()
                except (ValueError, OSError) as erro:
                    return self.json({"erro": str(erro)})
                self.json({})
                return atualizar(instalador)
            if self.path == "/virtual":
                try:
                    microfone.configurar(corpo)
                except (ValueError, TypeError, OSError) as erro:
                    return self.json({"erro": str(erro)})
                return self.json({})
            if self.path.startswith("/biblioteca/"):
                try:
                    if corpo.get("tipo") not in biblioteca.PASTAS:
                        raise ValueError("tipo")
                    if self.path == "/biblioteca/adicionar":
                        return self.json({"arquivo": biblioteca.adicionar(corpo["tipo"], corpo["nome"], corpo["dados"])})
                    if self.path == "/biblioteca/remover":
                        biblioteca.remover(corpo["tipo"], corpo["arquivo"])
                        return self.json({})
                    return self.responder(404)
                except (ValueError, KeyError, OSError) as erro:
                    return self.json({"erro": str(erro)})
            if self.path == "/inicio":
                if "ligado" in corpo:
                    extras.definir_inicio(corpo["ligado"] is True, corpo.get("escondido", True) is True)
                if "fifine" in corpo:
                    extras.definir_fifine(corpo["fifine"] is True)
                return self.responder(204)
            if self.path == "/mostrar":  # o programa foi aberto de novo
                mostrar()
                return self.responder(204)
            with trava:
                if self.path == "/parte/exportar":
                    return self.json(exportar_parte(corpo))
                if self.path == "/parte/importar":
                    try:
                        return self.json(importar_parte(corpo))
                    except (ValueError, OSError, KeyError, TypeError) as erro:
                        return self.json({"erro": str(erro)})
                if self.path == "/exportar":
                    return self.json({"arquivo": extras.exportar(DADOS, app["estado"])})
                if self.path == "/importar":
                    novo = validar(extras.importar(DADOS, corpo["nome"], NOME_IMAGEM))
                    salvar()  # o anterior fica em perfil.bak
                    app["estado"], app["perfil"], app["caminho"] = novo, next(iter(novo["perfis"])), []
                    app["versao"] += 1
                    salvar()
                    avisar({"versao": app["versao"]})
                    return self.responder(204)
                if self.path == "/estado":
                    if corpo["versao"] != app["versao"]:
                        return self.responder(409)
                    app["estado"] = validar(corpo["estado"])
                    app["versao"] += 1
                    salvar()
                    avisar({"versao": app["versao"]})
                    return self.json({"versao": app["versao"]})
                if self.path == "/navegar":
                    if corpo["perfil"] not in app["estado"]["perfis"]:
                        raise ValueError("perfil")
                    if corpo["perfil"] != app["perfil"]:
                        automatico["anterior"] = None  # escolha manual vale mais
                    app["perfil"] = corpo["perfil"]
                    app["caminho"] = [int(i) for i in corpo["caminho"] if 0 <= int(i) < 36][:8]
                    teclas_atuais()
                    avisar(navegacao())
                elif self.path == "/apertar":
                    indice = int(corpo["tecla"])
                    if not 0 <= indice < 36:
                        raise ValueError("tecla")
                    apertar(indice)
                else:
                    return self.responder(404)
        except (ValueError, KeyError, TypeError, AttributeError, OSError, zipfile.BadZipFile):
            return self.responder(400)
        self.responder(204)


def achar(ctx, teclas=None):
    """A tecla de plugin com esse código, em qualquer perfil."""
    if teclas is None:
        for p in app["estado"]["perfis"].values():
            t = achar(ctx, p["keys"])
            if t:
                return t
        return None
    for t in teclas:
        if t:
            if t.get("ctx") == ctx:
                return t
            dentro = achar(ctx, t.get("keys", []))
            if dentro:
                return dentro
    return None


def ajustes_do_plugin(ctx, ajustes):
    with trava:
        tecla = achar(ctx)
        if tecla and tecla.get("settings") != ajustes and isinstance(ajustes, dict):
            tecla["settings"] = ajustes
            app["versao"] += 1
            salvar()
            avisar({"versao": app["versao"]})


def plugin_mudou(ctx):
    with trava:
        plugin_mudou.contador = getattr(plugin_mudou, "contador", 0) + 1
        avisar(recado_de_valores(vivos()))


def plugin_avisou(ctx, ok):
    for i, t in enumerate(teclas_atuais()):
        if t and t.get("ctx") == ctx:
            piscar(chave(i), "#2fd07a" if ok else "#ff3b4e", 0.8)


def ligar_plugins():
    global host
    host = plugins.Host(PORTA_PLUGINS, DADOS, plugin_mudou, ajustes_do_plugin, plugin_avisou)
    host.ligar()

    def acompanhar():
        while True:
            with trava:
                teclas = [dict(t) if t else None for t in teclas_atuais()]
            host.mostrar(teclas)
            time.sleep(0.25)

    threading.Thread(target=acompanhar, daemon=True).start()


automatico = {"anterior": None}


def seguir_programa():
    """Abre o perfil ligado ao programa em uso e volta ao anterior quando sai dele."""
    ultimo = ""
    while True:
        time.sleep(1)
        exe = extras.em_uso()
        if not exe or exe == ultimo or exe in ("streamhub.exe", "explorer.exe"):
            continue
        ultimo = exe
        with trava:
            perfis = app["estado"]["perfis"]
            achado = next((i for i, p in perfis.items() if p.get("app", "").lower() == exe), None)
            destino = None
            if achado:
                if achado != app["perfil"]:
                    automatico["anterior"] = automatico["anterior"] or app["perfil"]
                    destino = achado
            elif automatico["anterior"] in perfis:
                destino, automatico["anterior"] = automatico["anterior"], None
            if destino:
                app["perfil"], app["caminho"] = destino, []
                avisar(navegacao())


def atualizar_pagina():
    anterior = None
    while True:
        time.sleep(1)
        with trava:  # junto, para a pasta não mudar entre ler e avisar
            atual = vivos()
            if (atual or anterior) and clientes:
                avisar(recado_de_valores(atual))
        anterior = atual


mostrar = lambda: None  # o app define: traz a janela principal para a frente


tema_mudou = lambda escolha: None  # o app define: pinta as barras de título
atualizar = os.startfile  # o app troca para: abrir o instalador e fechar


class Servidor(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False  # no Windows, impede dois servidores na mesma porta


def iniciar():
    idioma.configurar(DADOS)
    """Carrega o perfil, ocupa a porta e liga as threads. Falta só serve_forever()."""
    ia.pasta = DADOS
    discord_rpc.pasta = DADOS
    microfone.iniciar(DADOS, acoes.SIMULAR)
    app["estado"] = carregar()
    usar_modelo(ultimo_modelo())
    servidor = Servidor(("127.0.0.1", PORTA), Pagina)
    if os.environ.get("D6_SEM_PLUGINS") != "1":
        ligar_plugins()
    if not SEM_APARELHO:
        threading.Thread(target=vigiar_programa_antigo, daemon=True).start()
        threading.Thread(target=cuidar_do_aparelho, daemon=True).start()
    threading.Thread(target=acoes.programas, daemon=True).start()
    logi.aparelhos()  # começa a perguntar ao G HUB
    threading.Thread(target=atualizar_pagina, daemon=True).start()
    threading.Thread(target=seguir_programa, daemon=True).start()
    return servidor


if __name__ == "__main__":
    servidor = iniciar()
    print(f"abra http://127.0.0.1:{PORTA}  (Ctrl+C encerra)", flush=True)
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        pass
