"""Indicadores e cotações nas teclas, de fontes públicas sem chave.

Banco Central (Selic, IPCA, CDI), AwesomeAPI (moedas) e Yahoo Finance (bolsa,
interface não oficial). Só saem do PC o código da série, da moeda ou da ação.
Os valores podem chegar com atraso: servem para acompanhar, não para operar.
"""
import json
import re
import threading
import time
import urllib.parse
import urllib.request

BC = "https://api.bcb.gov.br/dados/serie/bcdata.sgs.{}/dados/ultimos/1?formato=json"
SERIES = {"mkt.selic": (432, "SELIC a.a."), "mkt.cdi": (4389, "CDI a.a."),
          "mkt.ipca": (433, "IPCA mês"), "mkt.ipca12": (13522, "IPCA 12m"),
          "mkt.igpm": (189, "IGP-M mês"), "mkt.poupanca": (195, "Poupança")}
# em reais pela AwesomeAPI
MOEDAS = {"mkt.dolar": ("USD-BRL", "Dólar"), "mkt.euro": ("EUR-BRL", "Euro"), "mkt.libra": ("GBP-BRL", "Libra"),
          "mkt.peso": ("ARS-BRL", "Peso arg."), "mkt.btc": ("BTC-BRL", "Bitcoin"), "mkt.eth": ("ETH-BRL", "Ethereum"),
          "mkt.sol": ("SOL-BRL", "Solana"), "mkt.xrp": ("XRP-BRL", "XRP"), "mkt.bnb": ("BNB-BRL", "BNB"),
          "mkt.doge": ("DOGE-BRL", "Dogecoin")}
EM_DOLAR = {"mkt.btc": "BTC-USD", "mkt.eth": "ETH-USD", "mkt.sol": "SOL-USD", "mkt.xrp": "XRP-USD",
            "mkt.bnb": "BNB-USD", "mkt.doge": "DOGE-USD"}
# (código no Yahoo, nome, unidade antes, unidade depois)
FIXOS = {"mkt.ibov": ("^BVSP", "Ibovespa", "", "pts"), "mkt.ifix": ("IFIX.SA", "IFIX", "", "pts"),
         "mkt.sp500": ("^GSPC", "S&P 500", "", "pts"), "mkt.nasdaq": ("^IXIC", "Nasdaq", "", "pts"),
         "mkt.dow": ("^DJI", "Dow Jones", "", "pts"), "mkt.vix": ("^VIX", "VIX", "", "pts"),
         "mkt.ouro": ("GC=F", "Ouro (onça)", "US$", ""), "mkt.prata": ("SI=F", "Prata (onça)", "US$", ""),
         "mkt.petroleo": ("BZ=F", "Brent (barril)", "US$", "")}
CIFRAS = {"BRL": "R$", "USD": "US$", "EUR": "€", "GBP": "£"}
CODIGO = re.compile(r"\^?[A-Z0-9.=-]{1,14}")

_guardado = {}  # pedido -> {"quando", "valor", "buscando"}
_trava = threading.Lock()
_banco = threading.Lock()  # o Banco Central falha com pedidos simultâneos


def numero(v, casas=2):
    return f"{v:,.{casas}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def compacto(v):
    if v >= 100_000:
        return f"{numero(v / 1000, 0)}k"
    if v >= 10_000:
        return f"{numero(v / 1000, 1)}k"
    if v < 1:  # peso argentino, Dogecoin: duas casas não dizem nada
        return numero(v, 4)
    return numero(v, 0 if v >= 1000 else 2)


def simbolo(escolha):
    """'petr4' -> 'PETR4.SA'; códigos de fora (AAPL) ficam como estão."""
    s = escolha.strip().upper()
    if re.fullmatch(r"[A-Z]{4}\d{1,2}", s):
        s += ".SA"
    return s if CODIGO.fullmatch(s) else ""


def _baixar(endereco):
    pedido = urllib.request.Request(endereco, headers={"User-Agent": "Mozilla/5.0 StreamHub",
                                                       "Accept": "application/json"})
    with urllib.request.urlopen(pedido, timeout=10) as r:
        return json.loads(r.read(2_000_000))


def _serie(n):
    with _banco:
        return float(_baixar(BC.format(n))[0]["valor"])


def _moeda(par):
    d = _baixar(f"https://economia.awesomeapi.com.br/json/last/{par}")[par.replace("-", "")]
    return float(d["bid"]), float(d["pctChange"])


def _acao(codigo):
    d = _baixar("https://query1.finance.yahoo.com/v8/finance/chart/"
                f"{urllib.parse.quote(codigo)}?range=1d&interval=1d")["chart"]["result"][0]["meta"]
    preco = float(d["regularMarketPrice"])
    anterior = float(d.get("chartPreviousClose") or d.get("previousClose") or preco)
    return preco, (preco / anterior - 1) * 100 if anterior else 0.0, str(d.get("currency", ""))


def _em_segundo_plano(pedido, buscar, validade):
    """Último valor conhecido; atualiza sem travar as teclas."""
    with _trava:
        item = _guardado.setdefault(pedido, {"quando": 0.0, "valor": None, "buscando": False})
        vencido = time.time() - item["quando"] >= validade and not item["buscando"]
        if vencido:
            item["buscando"] = True
    if vencido:
        def rodar():
            espera = validade
            try:
                item["valor"] = buscar()
            except (OSError, ValueError, KeyError, IndexError, TypeError):
                espera = 30  # falhou: tenta de novo logo
            item["quando"] = time.time() - validade + espera
            item["buscando"] = False

        threading.Thread(target=rodar, daemon=True).start()
    return item["valor"]


def variacao(p):
    return f"{'▲' if p >= 0 else '▼'}{numero(abs(p), 1)}%"


def valor(tipo, escolha="", formato=""):
    """(texto com unidade, "nome\nvariação") para a tecla. `formato` "usd" mostra a cripto em dólar."""
    if tipo in SERIES:
        serie, nome = SERIES[tipo]
        v = _em_segundo_plano(tipo, lambda: _serie(serie), 3600)
        return ("…" if v is None else f"{numero(v)}%"), nome
    if tipo in MOEDAS and not (formato == "usd" and tipo in EM_DOLAR):
        par, nome = MOEDAS[tipo]
        v = _em_segundo_plano(tipo, lambda: _moeda(par), 60)
        return ("…", nome) if v is None else (f"R$ {compacto(v[0])}", f"{nome}\n{variacao(v[1])}")
    antes = depois = ""
    if tipo in FIXOS:
        codigo, nome, antes, depois = FIXOS[tipo]
    elif tipo in MOEDAS:
        codigo, nome = EM_DOLAR[tipo], MOEDAS[tipo][1]
    else:
        codigo = simbolo(escolha)
        if not codigo:
            return "?", "escolha"
        nome = codigo.removesuffix(".SA")
    v = _em_segundo_plano(codigo, lambda: _acao(codigo), 60)
    if v is None:
        return "…", nome
    if tipo not in FIXOS:
        antes = CIFRAS.get(v[2], v[2])
    texto = f"{antes} {compacto(v[0])} {depois}".strip()
    return texto, f"{nome}\n{variacao(v[1])}"
