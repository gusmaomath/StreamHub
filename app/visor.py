"""Desenha as teclas de hora, data, bateria e desempenho.

O mesmo desenho vai para o aparelho e para a tela do programa. Tudo é feito no dobro
do tamanho e reduzido no fim, para os arcos e as letras saírem lisos. A tela do programa
pede uma escala maior, para as teclas ampliadas continuarem nítidas.
"""
import re
import time

from PIL import Image, ImageDraw, ImageFont

import idioma

VERDE, AMARELO, VERMELHO, AZUL = "#2fd07a", "#ffb23e", "#ff3b4e", "#4c8dff"
SEMANA = ("seg", "ter", "qua", "qui", "sex", "sáb", "dom")
MESES = ("JAN", "FEV", "MAR", "ABR", "MAI", "JUN", "JUL", "AGO", "SET", "OUT", "NOV", "DEZ")
_fontes = {}


def cuida(tipo):
    return tipo in ("clock", "date", "logi.bat", "clima", "ping", "pomodoro") or tipo.startswith(("mon.", "mkt.", "audio."))


def _fonte(tamanho, grossa=True):
    chave = tamanho, grossa
    if chave not in _fontes:
        try:
            _fontes[chave] = ImageFont.truetype(
                rf"C:\Windows\Fonts\segoeui{'b' if grossa else ''}.ttf", tamanho * 2)
        except OSError:
            _fontes[chave] = ImageFont.load_default(size=tamanho * 2)
    return _fontes[chave]


def _vezes(valor, k):
    """Multiplica coordenadas, soltas ou em listas de pontos."""
    return type(valor)(_vezes(v, k) for v in valor) if isinstance(valor, (list, tuple)) else valor * k


class _Ampliado:
    """Um ImageDraw que desenha k vezes maior; quem chama continua pensando em 200x200."""

    def __init__(self, desenho, k):
        self.d, self.k = desenho, k

    def _fonte(self, fonte):
        chave = fonte.path, fonte.size * self.k
        if chave not in _fontes:
            _fontes[chave] = fonte.font_variant(size=fonte.size * self.k)
        return _fontes[chave]

    def textlength(self, texto, font):
        return self.d.textlength(texto, font=self._fonte(font)) / self.k

    def text(self, xy, texto, font, **como):
        self.d.text(_vezes(xy, self.k), texto, font=self._fonte(font), **como)

    def rounded_rectangle(self, xy, raio, **como):
        if "width" in como:
            como["width"] *= self.k
        self.d.rounded_rectangle(_vezes(xy, self.k), raio * self.k, **como)

    def __getattr__(self, nome):  # arc, chord, ellipse, line, polygon e rectangle
        def desenhar(xy, *resto, **como):
            if "width" in como:
                como["width"] *= self.k
            getattr(self.d, nome)(_vezes(xy, self.k), *resto, **como)
        return desenhar


class _Tela:
    """Coordenadas de 0 a 100, como a tecla do aparelho."""

    def __init__(self, base, escala=1):
        self.lado = 100 * escala
        self.img = base.resize((2 * self.lado, 2 * self.lado))
        desenho = ImageDraw.Draw(self.img, "RGBA")
        self.d = desenho if escala == 1 else _Ampliado(desenho, escala)

    def texto(self, x, y, texto, tamanho, cor="white", largura=92, grossa=True):
        texto = idioma.t(texto)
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

    def linhas(self, pontos, cor, grossura=4):
        self.d.line([(x * 2, y * 2) for x, y in pontos], fill=cor, width=grossura * 2, joint="curve")

    def circulo(self, x, y, raio, **como):
        self.d.ellipse([(x - raio) * 2, (y - raio) * 2, (x + raio) * 2, (y + raio) * 2], **como)

    def simbolo(self, nome, x, y, cor):
        """Desenhos de som e de tempo, centrados em (x, y), com uns 40 de largura."""
        if nome == "fone":
            self.d.arc([(x - 18) * 2, (y - 17) * 2, (x + 18) * 2, (y + 19) * 2], 180, 360, fill=cor, width=9)
            self.caixa(x - 20, y - 1, x - 10, y + 17, 4, fill=cor)
            self.caixa(x + 10, y - 1, x + 20, y + 17, 4, fill=cor)
        elif nome == "caixa":
            self.d.polygon([(p * 2, q * 2) for p, q in ((x - 18, y - 7), (x - 9, y - 7), (x + 2, y - 18),
                                                        (x + 2, y + 18), (x - 9, y + 7), (x - 18, y + 7))], fill=cor)
            for raio in (10, 17):
                self.d.arc([(x + 2 - raio) * 2, (y - raio) * 2, (x + 2 + raio) * 2, (y + raio) * 2], -50, 50,
                           fill=cor, width=7)
        elif nome == "mic":
            self.caixa(x - 8, y - 20, x + 8, y + 5, 8, fill=cor)
            self.d.arc([(x - 15) * 2, (y - 14) * 2, (x + 15) * 2, (y + 13) * 2], 0, 180, fill=cor, width=7)
            self.linhas([(x, y + 13), (x, y + 20)], cor, 3)
        elif nome in ("sol", "parcial"):
            cx, cy, r = (x, y, 9) if nome == "sol" else (x + 7, y - 8, 7)
            self.circulo(cx, cy, r, fill=AMARELO)
            for dx, dy in ((0, -1), (.7, -.7), (1, 0), (.7, .7), (0, 1), (-.7, .7), (-1, 0), (-.7, -.7)):
                self.linhas([(cx + dx * (r + 3), cy + dy * (r + 3)), (cx + dx * (r + 8), cy + dy * (r + 8))],
                            AMARELO, 3)
            if nome == "parcial":
                self._nuvem(x - 3, y + 6, cor)
        elif nome == "lua":
            self.d.chord([(x - 17) * 2, (y - 17) * 2, (x + 17) * 2, (y + 17) * 2], 40, 270, fill="#dfe6f5")
        else:
            self._nuvem(x, y - (5 if nome != "nuvem" else 0), cor)
            if nome == "chuva":
                for dx in (-10, 0, 10):
                    self.linhas([(x + dx + 2, y + 11), (x + dx - 2, y + 19)], AZUL, 3)
            elif nome == "neve":
                for dx in (-10, 0, 10):
                    self.circulo(x + dx, y + 15, 3, fill="white")
            elif nome == "raio":
                self.d.polygon([(p * 2, q * 2) for p, q in ((x + 3, y + 3), (x - 7, y + 15), (x, y + 15),
                                                            (x - 4, y + 23), (x + 8, y + 10), (x + 1, y + 10))],
                               fill=AMARELO)

    def _nuvem(self, x, y, cor):
        self.circulo(x - 8, y + 2, 9, fill=cor)
        self.circulo(x + 3, y - 4, 12, fill=cor)
        self.circulo(x + 13, y + 3, 8, fill=cor)
        self.caixa(x - 17, y + 1, x + 21, y + 11, 5, fill=cor)

    def pronta(self):
        return self.img.resize((self.lado, self.lado), Image.LANCZOS)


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
        linhas = hora, f"{idioma.t(SEMANA[agora.tm_wday])} {time.strftime('%d/%m', agora)}"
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
    dia, semana, mes = str(agora.tm_mday), idioma.t(SEMANA[agora.tm_wday]), idioma.t(MESES[agora.tm_mon - 1])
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


def _audio(t, tecla, cor, vivo):
    rotulo = "" if tecla.get("titPos") == "oculto" else (tecla.get("title") or "").strip() or vivo[0]
    t.simbolo(vivo[1], 50, 38 if rotulo else 50, cor)
    if rotulo:
        t.texto(50, 81, rotulo, 15, tecla.get("titCor") or "white")


def _clima(t, tecla, cor, vivo):
    nome, desenho, chuva = (vivo[1].split("\n") + ["", ""])[:3]
    if tecla.get("titPos") != "oculto":
        nome = (tecla.get("title") or "").strip() or nome
    else:
        nome = ""
    t.simbolo(desenho or "nuvem", 28, 28, "#d5dbe6")
    t.texto(73, 28, vivo[0], 27, cor, 46)
    t.texto(50, 62 if chuva else 70, nome, 15, tecla.get("titCor") or "#c4cad4")
    if chuva:
        t.d.polygon([(64, 158), (73, 174), (55, 174)], fill=AZUL)
        t.circulo(32, 87.5, 4.5, fill=AZUL)
        t.texto(58, 85, chuva, 15, "white", 44)


def _ping(t, tecla, cor, rotulo, vivo):
    numero, unidade = _separar(vivo[0])
    if unidade == "ms":
        n = int(numero)
        t.medida(42 if rotulo else 50, numero, unidade, 36, VERDE if n < 60 else AMARELO if n < 120 else VERMELHO)
    else:
        t.texto(50, 42 if rotulo else 50, vivo[0], 24, VERMELHO if vivo[0] == "sem rede" else cor)
    if rotulo:
        t.texto(50, 76, rotulo, 14, tecla.get("titCor") or "#c4cad4")


def _pomodoro(t, tecla, cor, vivo):
    fase, fracao, alerta = (vivo[1].split("\n") + ["0", ""])[:3]
    nivel = VERDE if fase == "pausa" else AMARELO if fase == "pausado" else VERMELHO
    if alerta and int(time.time() * 2) % 2:
        t.d.rectangle([0, 0, 200, 200], fill=VERDE)
    t.anel(float(fracao or 0), nivel)
    t.texto(50, 47, vivo[0], 25, cor, 58)
    if tecla.get("titPos") != "oculto":
        t.texto(50, 85, (tecla.get("title") or "").strip() or fase, 13, tecla.get("titCor") or "white", 50)


def desenhar(tecla, vivo, base, fracao=None, escala=1):
    """`base` é o fundo já pintado; `fracao` (0 a 1) enche a barra ou o anel."""
    t = _Tela(base, escala)
    cor = tecla.get("iconColor") or "#ffffff"
    proprio = (tecla.get("title") or "").strip()
    rotulo = "" if tecla.get("titPos") == "oculto" else proprio or vivo[1]
    if tecla["type"] == "clock":
        _relogio(t, tecla, cor, proprio)
    elif tecla["type"] == "date":
        _data(t, tecla, cor, proprio)
    elif tecla["type"].startswith("mkt."):
        _mercado(t, tecla, cor, vivo)
    elif tecla["type"].startswith("audio."):
        _audio(t, tecla, cor, vivo)
    elif tecla["type"] == "clima":
        _clima(t, tecla, cor, vivo)
    elif tecla["type"] == "ping":
        _ping(t, tecla, cor, rotulo, vivo)
    elif tecla["type"] == "pomodoro":
        _pomodoro(t, tecla, cor, vivo)
    elif tecla["type"] == "logi.bat":
        _bateria(t, tecla, cor, rotulo, vivo)
    else:
        _desempenho(t, tecla, cor, rotulo, vivo, fracao)
    return t.pronta()
