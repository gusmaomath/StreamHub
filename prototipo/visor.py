"""Desenha as teclas de hora, data, bateria e desempenho.

O mesmo desenho vai para o aparelho e para a tela do programa. Tudo é feito no dobro
do tamanho e reduzido no fim, para os arcos e as letras saírem lisos.
"""
import re
import time

from PIL import Image, ImageDraw, ImageFont

VERDE, AMARELO, VERMELHO, AZUL = "#2fd07a", "#ffb23e", "#ff3b4e", "#4c8dff"
SEMANA = ("seg", "ter", "qua", "qui", "sex", "sáb", "dom")
MESES = ("JAN", "FEV", "MAR", "ABR", "MAI", "JUN", "JUL", "AGO", "SET", "OUT", "NOV", "DEZ")
_fontes = {}


def cuida(tipo):
    return tipo in ("clock", "date", "logi.bat") or tipo.startswith(("mon.", "mkt."))


def _fonte(tamanho, grossa=True):
    chave = tamanho, grossa
    if chave not in _fontes:
        try:
            _fontes[chave] = ImageFont.truetype(
                rf"C:\Windows\Fonts\segoeui{'b' if grossa else ''}.ttf", tamanho * 2)
        except OSError:
            _fontes[chave] = ImageFont.load_default(size=tamanho * 2)
    return _fontes[chave]


class _Tela:
    """Coordenadas de 0 a 100, como a tecla do aparelho."""

    def __init__(self, base):
        self.img = base.resize((200, 200))
        self.d = ImageDraw.Draw(self.img, "RGBA")

    def texto(self, x, y, texto, tamanho, cor="white", largura=92, grossa=True):
        while tamanho > 8 and self.d.textlength(texto, font=_fonte(tamanho, grossa)) > largura * 2:
            tamanho -= 1
        self.d.text((x * 2, y * 2), texto, font=_fonte(tamanho, grossa), fill=cor, anchor="mm")

    def medida(self, y, numero, unidade, tamanho, cor, largura=90, antes=""):
        """Número grande com a unidade menor ao lado (antes, como R$, ou depois, como GB)."""
        while True:
            grande, pequena = _fonte(tamanho), _fonte(max(9, tamanho * 11 // 24))
            a = self.d.textlength(numero, font=grande)
            b = self.d.textlength(unidade, font=pequena) + (3 if unidade else 0)
            c = self.d.textlength(antes, font=pequena) + (4 if antes else 0)
            if a + b + c <= largura * 2 or tamanho <= 14:
                break
            tamanho -= 1
        x, base = 100 - (a + b + c) / 2, y * 2 + tamanho * .72
        self.d.text((x, base), antes, font=pequena, fill=cor, anchor="ls")
        self.d.text((x + c, base), numero, font=grande, fill=cor, anchor="ls")
        self.d.text((x + c + a + 3, base), unidade, font=pequena, fill=cor, anchor="ls")

    def variacao(self, y, texto, cor):
        """'▲0,7%' com cor só na seta."""
        sobe, resto = texto[0] == "▲", texto[1:]
        fonte = _fonte(14)
        x = 100 - (self.d.textlength(resto, font=fonte) + 24) / 2
        topo, base = (y * 2 - 9, y * 2 + 9) if sobe else (y * 2 + 9, y * 2 - 9)
        self.d.polygon([(x, base), (x + 9, topo), (x + 18, base)], fill=VERDE if sobe else VERMELHO)
        self.d.text((x + 24, y * 2), resto, font=fonte, fill=cor, anchor="lm")

    def caixa(self, x0, y0, x1, y1, raio, **como):
        self.d.rounded_rectangle([x0 * 2, y0 * 2, x1 * 2, y1 * 2], raio * 2, **como)

    def barra(self, fracao, cor, y=87):
        self.caixa(12, y, 88, y + 6, 3, fill=(255, 255, 255, 40))
        if fracao > 0:
            self.caixa(12, y, 12 + max(6, 76 * fracao), y + 6, 3, fill=cor)

    def anel(self, fracao, cor):
        caixa = [12, 12, 188, 188]
        self.d.arc(caixa, 135, 405, fill=(255, 255, 255, 40), width=15)
        if fracao > 0:
            self.d.arc(caixa, 135, 135 + 270 * fracao, fill=cor, width=15)

    def bateria(self, x0, y0, x1, y1, fracao, cor, carregando):
        meio = (y0 + y1) / 2
        self.caixa(x1, meio - (y1 - y0) / 5, x1 + 5, meio + (y1 - y0) / 5, 2, fill="white")
        self.caixa(x0, y0, x1, y1, 5, outline="white", width=6)
        if fracao > 0:
            self.caixa(x0 + 5, y0 + 5, x0 + 5 + max(4, (x1 - x0 - 10) * fracao), y1 - 5, 2, fill=cor)
        if carregando:
            cx, h = (x0 + x1) / 2, (y1 - y0) / 2 - 1
            pontos = [(cx + 3, meio - h), (cx - 7, meio + 2), (cx - 1, meio + 2),
                      (cx - 3, meio + h), (cx + 7, meio - 2), (cx + 1, meio - 2)]
            self.d.polygon([(x * 2, y * 2) for x, y in pontos], fill="white", outline="black", width=2)

    def pronta(self):
        return self.img.resize((100, 100), Image.LANCZOS)


def _separar(texto):
    """'4,9GHz' -> ('4,9', 'GHz'). Sem número na frente, volta o texto inteiro."""
    achado = re.fullmatch(r"(\d+(?:[.,]\d+)?)\s*([^\d\s]\D*)?", texto)
    return (achado[1], achado[2] or "") if achado else (texto, "")


def cor_da_bateria(carga):
    return VERDE if carga > 50 else AMARELO if carga > 20 else VERMELHO


def _cor_do_uso(tipo, n):
    if tipo.endswith("temp"):
        return VERDE if n < 60 else AMARELO if n < 80 else VERMELHO
    if tipo.endswith("fan"):
        return AZUL
    return AZUL if n < 60 else AMARELO if n < 85 else VERMELHO


def _relogio(t, tecla, cor, titulo):
    agora, formato = time.localtime(), tecla.get("formato", "")
    hora = time.strftime("%H:%M", agora)
    if formato == "seg":
        linhas = hora, time.strftime("%S", agora)
    elif formato == "12":
        linhas = f"{agora.tm_hour % 12 or 12}:{agora.tm_min:02}", "AM" if agora.tm_hour < 12 else "PM"
    elif formato == "dia":
        linhas = hora, f"{SEMANA[agora.tm_wday]} {time.strftime('%d/%m', agora)}"
    else:
        linhas = hora, ""
    baixo = titulo or linhas[1]
    t.texto(50, 40 if baixo else 50, linhas[0], 34, cor)
    if titulo and linhas[1]:
        t.texto(50, 66, linhas[1], 17, cor, grossa=False)
        t.texto(50, 86, titulo, 13, tecla.get("titCor") or "white")
    elif baixo:
        t.texto(50, 73, baixo, 18, cor, grossa=False)


def _data(t, tecla, cor, titulo):
    agora, formato = time.localtime(), tecla.get("formato", "")
    dia, semana, mes = str(agora.tm_mday), SEMANA[agora.tm_wday], MESES[agora.tm_mon - 1]
    if formato == "folha":
        t.d.rectangle([0, 0, 200, 56], fill="#d83a45")
        t.texto(50, 14, mes, 18)
        t.texto(50, 55, dia, 42, cor)
        t.texto(50, 86, titulo or semana, 14, cor, grossa=False)
        return
    if formato == "mes":
        t.texto(50, 40, dia, 46, cor)
        t.texto(50, 76, titulo or mes, 19, cor)
        return
    t.texto(50, 40, time.strftime("%d/%m/%y" if formato == "ano" else "%d/%m", agora), 32, cor)
    t.texto(50, 73, titulo or semana, 18, cor, grossa=False)


def _bateria(t, tecla, cor, rotulo, vivo):
    numero, _ = _separar(vivo[0])
    estilo = tecla.get("formato", "")
    if not vivo[0].endswith("%"):  # desligado ou sem G HUB
        t.bateria(28, 20, 68, 42, 0, VERMELHO, False)
        t.texto(50, 62, vivo[0], 22, cor)
        t.texto(50, 85, vivo[1], 13, cor, grossa=False)
        return
    carga, carregando = int(numero), vivo[1] == "carregando"
    nivel = cor_da_bateria(carga)
    if estilo == "anel":
        t.anel(carga / 100, nivel)
        t.medida(46, numero, "%", 30, cor, 56)
        if rotulo:
            t.texto(50, 85, rotulo, 13, tecla.get("titCor") or "white", 50)
    elif estilo == "simbolo":
        t.bateria(12, 28 if rotulo else 32, 82, 64 if rotulo else 68, carga / 100, nivel, carregando)
        if rotulo:
            t.texto(50, 83, rotulo, 14, tecla.get("titCor") or "white")
    elif estilo == "numero":
        t.medida(42 if rotulo else 50, numero, "%", 40, nivel)
        if rotulo:
            t.texto(50, 76, rotulo, 15, tecla.get("titCor") or "white")
    else:
        t.bateria(22, 11, 72, 37, carga / 100, nivel, carregando)
        t.medida(60 if rotulo else 66, numero, "%", 30, cor)
        if rotulo:
            t.texto(50, 86, rotulo, 14, tecla.get("titCor") or "white")


def _desempenho(t, tecla, cor, rotulo, vivo, fracao):
    numero, unidade = _separar(vivo[0])
    estilo, tipo = tecla.get("formato", ""), tecla["type"]
    medido = fracao is not None and estilo != "numero"
    nivel = _cor_do_uso(tipo, fracao * 100) if fracao is not None else AZUL
    cor_rotulo = tecla.get("titCor") or "#c4cad4"
    if medido and estilo == "anel":
        t.anel(fracao, nivel)
        t.medida(47, numero, unidade, 28, cor, 58)
        if rotulo:
            t.texto(50, 85, rotulo, 13, cor_rotulo, 50)
        return
    topo = 38 if medido else 43
    t.medida(topo if rotulo else 50, numero, unidade, 34, cor)
    if rotulo:
        t.texto(50, topo + 30, rotulo, 14, cor_rotulo)
    if medido:
        t.barra(fracao, nivel)


def _mercado(t, tecla, cor, vivo):
    nome, _, variou = vivo[1].partition("\n")
    nome = (tecla.get("title") or "").strip() or nome
    achado = re.fullmatch(r"(R\$|US\$|€|£)?\s*([\d.,]+k?)\s*(%|pts)?", vivo[0])
    t.texto(50, 18, nome, 15, tecla.get("titCor") or "#c4cad4")
    y = 46 if variou else 54
    if achado:
        t.medida(y, achado[2], achado[3] or "", 31, cor, 92, achado[1] or "")
    else:
        t.texto(50, y, vivo[0], 30, cor)
    if variou[:1] in ("▲", "▼"):
        t.variacao(80, variou, cor)


def desenhar(tecla, vivo, base, fracao=None):
    """`base` é o fundo já pintado; `fracao` (0 a 1) enche a barra ou o anel."""
    t = _Tela(base)
    cor = tecla.get("iconColor") or "#ffffff"
    proprio = (tecla.get("title") or "").strip()
    rotulo = "" if tecla.get("titPos") == "oculto" else proprio or vivo[1]
    if tecla["type"] == "clock":
        _relogio(t, tecla, cor, proprio)
    elif tecla["type"] == "date":
        _data(t, tecla, cor, proprio)
    elif tecla["type"].startswith("mkt."):
        _mercado(t, tecla, cor, vivo)
    elif tecla["type"] == "logi.bat":
        _bateria(t, tecla, cor, rotulo, vivo)
    else:
        _desempenho(t, tecla, cor, rotulo, vivo, fracao)
    return t.pronta()
