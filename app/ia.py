"""Assistente com qualquer IA: configuração, chave protegida, perguntas e voz.

Dois formatos de API cobrem quase tudo: o da Anthropic (Claude) e o compatível
com a OpenAI (OpenAI, Gemini, Groq, OpenRouter, Ollama e outros). A chave é do
usuário, fica criptografada pelo Windows e só vai para o endereço escolhido.
"""
import base64
import ctypes
import io
import json
import idioma
import os
import time
import urllib.error
import urllib.request
import uuid
import wave
from ctypes import wintypes as W
from pathlib import Path
from urllib.parse import urlsplit

SERVICOS = {  # nome -> (título, endereço, formato, modelo sugerido)
    "anthropic": ("Claude (Anthropic)", "https://api.anthropic.com/v1", "anthropic", "claude-opus-5-6"),
    "openai": ("OpenAI", "https://api.openai.com/v1", "openai", ""),
    "gemini": ("Google Gemini", "https://generativelanguage.googleapis.com/v1beta/openai", "openai", ""),
    "groq": ("Groq", "https://api.groq.com/openai/v1", "openai", ""),
    "openrouter": ("OpenRouter", "https://openrouter.ai/api/v1", "openai", ""),
    "ollama": ("Ollama (no seu PC)", "http://127.0.0.1:11434/v1", "openai", ""),
    "outro": ("Outro (compatível com OpenAI)", "", "openai", ""),
}
PADRAO = {"servico": "anthropic", "base": "", "modelo": "claude-opus-5-6", "chave": "",
          "instrucao": "Responda em português, de forma curta e direta.",
          "voz": "windows", "voz_base": "https://api.openai.com/v1", "voz_modelo": "whisper-1",
          "voz_chave": "", "microfone": -1}

pasta = Path(".")  # o servidor define
mostrar = lambda: None  # o app define: traz a janelinha para a frente
evento = {"n": 0, "acao": "", "texto": ""}


def chamar(acao, texto=""):
    """Avisa a janelinha do que fazer: abrir, voz ou perguntar."""
    evento.update(n=evento["n"] + 1, acao=acao, texto=texto)
    mostrar()


# ---------- chave criptografada (DPAPI: só este usuário neste PC abre) ----------

class _Bloco(ctypes.Structure):
    _fields_ = [("n", W.DWORD), ("p", ctypes.POINTER(ctypes.c_char))]


def _dpapi(funcao, dados):
    buffer = ctypes.create_string_buffer(dados, len(dados))
    entrada, saida = _Bloco(len(dados), buffer), _Bloco()
    if not getattr(ctypes.windll.crypt32, funcao)(ctypes.byref(entrada), None, None, None, None, 0,
                                                  ctypes.byref(saida)):
        raise OSError("não consegui proteger a chave")
    resultado = ctypes.string_at(saida.p, saida.n)
    ctypes.windll.kernel32.LocalFree(saida.p)
    return resultado


def proteger(texto):
    return base64.b64encode(_dpapi("CryptProtectData", texto.encode())).decode()


def revelar(guardado):
    try:
        return _dpapi("CryptUnprotectData", base64.b64decode(guardado)).decode() if guardado else ""
    except (OSError, ValueError):
        return ""


# ---------- configuração ----------

def config():
    try:
        salvo = json.loads((pasta / "ia.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        salvo = {}
    return {**PADRAO, **{k: v for k, v in salvo.items() if k in PADRAO}}


def publica():
    """A configuração sem as chaves, para a tela."""
    c = config()
    return {**{k: v for k, v in c.items() if "chave" not in k}, "tem_chave": bool(c["chave"]),
            "tem_voz_chave": bool(c["voz_chave"]), "pronta": pronta(c),
            "servicos": {k: {"titulo": v[0], "base": v[1], "modelo": v[3]} for k, v in SERVICOS.items()}}


def endereco(c):
    return (c["base"] if c["servico"] == "outro" else SERVICOS[c["servico"]][1]).rstrip("/")


def pronta(c=None):
    c = c or config()
    return bool(c["modelo"] and endereco(c) and (c["chave"] or c["servico"] in ("ollama", "outro")))


def _endereco_seguro(url):
    partes = urlsplit(url)
    local = partes.hostname in ("127.0.0.1", "localhost", "::1")
    if not (partes.scheme == "https" or (partes.scheme == "http" and local)) or not partes.hostname:
        raise ValueError("o endereço precisa ser https:// (ou http:// só para este computador)")


def gravar(novo):
    atual = config()
    if novo.get("servico") not in SERVICOS:
        raise ValueError("serviço desconhecido")
    c = dict(atual)
    for campo in ("servico", "base", "modelo", "instrucao", "voz", "voz_base", "voz_modelo"):
        c[campo] = str(novo.get(campo, c[campo])).strip()[:2000]
    c["microfone"] = int(novo.get("microfone", c["microfone"]))
    for url in (endereco(c), c["voz_base"] if c["voz"] == "api" else ""):
        if url:
            _endereco_seguro(url)
    # uma chave guardada nunca segue para um endereço diferente daquele para o qual foi dada
    if endereco(c) != endereco(atual):
        c["chave"] = ""
    if c["voz_base"].rstrip("/") != atual["voz_base"].rstrip("/"):
        c["voz_chave"] = ""
    for campo in ("chave", "voz_chave"):
        if novo.get(campo):
            c[campo] = proteger(str(novo[campo]).strip())
        if novo.get("apagar_" + campo):
            c[campo] = ""
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / "ia.json").write_text(json.dumps(c), encoding="utf-8")


# ---------- chamadas ----------

class _SemDesvio(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_):  # um desvio levaria a chave para outro endereço
        return None


_abridor = urllib.request.build_opener(_SemDesvio)


def _http(url, cabecalhos, corpo=None, prazo=180):
    pedido = urllib.request.Request(url, data=corpo, headers={"User-Agent": "StreamHub/1.0", **cabecalhos})
    try:
        with _abridor.open(pedido, timeout=prazo) as r:
            return json.loads(r.read(8_000_000))
    except urllib.error.HTTPError as erro:
        try:
            detalhe = json.loads(erro.read(20_000))["error"]["message"]
        except (ValueError, KeyError, TypeError, OSError):
            detalhe = erro.reason
        motivo = {401: "chave recusada", 403: "sem permissão", 404: "modelo ou endereço não encontrado",
                  429: "limite de uso atingido"}.get(erro.code, f"erro {erro.code}")
        raise ValueError(f"{motivo}: {str(detalhe)[:300]}") from None
    except (urllib.error.URLError, TimeoutError):
        raise ValueError("não consegui falar com o serviço; confira a internet e o endereço") from None


def _cabecalhos(c):
    chave = revelar(c["chave"])
    if SERVICOS[c["servico"]][2] == "anthropic":
        return {"x-api-key": chave, "anthropic-version": "2023-06-01", "content-type": "application/json"}
    return {"content-type": "application/json", **({"Authorization": f"Bearer {chave}"} if chave else {})}


def modelos():
    c = config()
    dados = _http(endereco(c) + "/models" + ("?limit=100" if c["servico"] == "anthropic" else ""),
                  _cabecalhos(c), prazo=30)
    return sorted(str(m["id"]).removeprefix("models/") for m in dados.get("data", []))


def perguntar(mensagens):
    """mensagens = [{"role": "user"|"assistant", "content": str}, …] -> texto da resposta."""
    c = config()
    if not pronta(c):
        raise ValueError("falta configurar: escolha o serviço, o modelo e cole a sua chave em ⚙")
    conversa = [{"role": m["role"], "content": str(m["content"])[:60_000]} for m in mensagens[-20:]
                if m.get("role") in ("user", "assistant") and m.get("content")]
    if not conversa:
        raise ValueError("escreva ou fale a pergunta")
    cabecalhos = _cabecalhos(c)
    if SERVICOS[c["servico"]][2] == "anthropic":
        corpo = {"model": c["modelo"], "max_tokens": 16000, "messages": conversa}
        if c["instrucao"]:
            corpo["system"] = idioma.t(c["instrucao"])
        if c["modelo"].startswith(("claude-opus-5", "claude-sonnet-5-5", "claude-sonnet-5-6", "claude-fable-5-")):
            corpo["fallbacks"] = "default"  # se o modelo recusar por engano, outro responde
            cabecalhos["anthropic-beta"] = "server-side-fallback-2026-07-01"
        r = _http(endereco(c) + "/messages", cabecalhos, json.dumps(corpo).encode())
        if r.get("stop_reason") == "refusal":
            raise ValueError("o modelo não quis responder a esse pedido")
        texto = "".join(b.get("text", "") for b in r.get("content", []) if b.get("type") == "text")
    else:
        if c["instrucao"]:
            conversa = [{"role": "system", "content": idioma.t(c["instrucao"])}, *conversa]
        r = _http(endereco(c) + "/chat/completions", cabecalhos,
                  json.dumps({"model": c["modelo"], "messages": conversa}).encode())
        try:
            texto = r["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            raise ValueError("o serviço respondeu em um formato que não entendi") from None
    return (texto or "").strip() or "(sem resposta)"


# ---------- microfone ----------

class _Formato(ctypes.Structure):
    _pack_ = 1
    _fields_ = [("tipo", W.WORD), ("canais", W.WORD), ("taxa", W.DWORD), ("bytes_s", W.DWORD),
                ("bloco", W.WORD), ("bits", W.WORD), ("extra", W.WORD)]


class _Cabecalho(ctypes.Structure):
    _fields_ = [("dados", ctypes.c_void_p), ("tamanho", W.DWORD), ("gravado", W.DWORD),
                ("usuario", ctypes.c_size_t), ("flags", W.DWORD), ("voltas", W.DWORD),
                ("prox", ctypes.c_void_p), ("reservado", ctypes.c_size_t)]


class _Caps(ctypes.Structure):
    _fields_ = [("a", W.WORD), ("b", W.WORD), ("versao", W.DWORD), ("nome", ctypes.c_wchar * 32),
                ("formatos", W.DWORD), ("canais", W.WORD), ("c", W.WORD)]


def microfones():
    mm, nomes = ctypes.windll.winmm, []
    for i in range(mm.waveInGetNumDevs()):
        caps = _Caps()
        if not mm.waveInGetDevCapsW(i, ctypes.byref(caps), ctypes.sizeof(caps)):
            nomes.append({"id": i, "nome": caps.nome})
    return nomes


_gravacao = None


class Gravacao:
    TAXA, SEGUNDOS = 16000, 60

    def __init__(self, aparelho):
        mm = ctypes.windll.winmm
        formato = _Formato(1, 1, self.TAXA, self.TAXA * 2, 2, 16, 0)
        self.h = W.HANDLE()
        if mm.waveInOpen(ctypes.byref(self.h), W.UINT(aparelho & 0xFFFFFFFF), ctypes.byref(formato), None, None, 0):
            raise ValueError("não consegui abrir esse microfone")
        self.buffer = ctypes.create_string_buffer(self.TAXA * 2 * self.SEGUNDOS)
        self.cab = _Cabecalho(ctypes.addressof(self.buffer), len(self.buffer))
        tamanho = ctypes.sizeof(self.cab)
        mm.waveInPrepareHeader(self.h, ctypes.byref(self.cab), tamanho)
        mm.waveInAddBuffer(self.h, ctypes.byref(self.cab), tamanho)
        mm.waveInStart(self.h)

    def parar(self):
        """WAV do que foi gravado."""
        mm = ctypes.windll.winmm
        mm.waveInReset(self.h)
        mm.waveInUnprepareHeader(self.h, ctypes.byref(self.cab), ctypes.sizeof(self.cab))
        mm.waveInClose(self.h)
        saida = io.BytesIO()
        with wave.open(saida, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(self.TAXA)
            w.writeframes(self.buffer.raw[:self.cab.gravado])
        return saida.getvalue()


def gravar_voz(ligar):
    """Liga o microfone, ou desliga e devolve o texto falado."""
    global _gravacao
    c = config()
    if ligar:
        if not c["voz_chave"] and urlsplit(c["voz_base"]).hostname not in ("127.0.0.1", "localhost"):
            raise ValueError("falta a chave da transcrição de voz em ⚙")
        if not _gravacao:
            _gravacao = Gravacao(c["microfone"])
        return ""
    if not _gravacao:
        return ""
    audio, _gravacao = _gravacao.parar(), None
    if len(audio) < 16_000:  # menos de meio segundo
        return ""
    divisa = uuid.uuid4().hex
    corpo = b""
    for nome, valor in (("model", c["voz_modelo"]), ("language", "pt")):
        corpo += f'--{divisa}\r\nContent-Disposition: form-data; name="{nome}"\r\n\r\n{valor}\r\n'.encode()
    corpo += (f'--{divisa}\r\nContent-Disposition: form-data; name="file"; filename="voz.wav"\r\n'
              "Content-Type: audio/wav\r\n\r\n").encode() + audio + f"\r\n--{divisa}--\r\n".encode()
    chave = revelar(c["voz_chave"])
    r = _http(c["voz_base"].rstrip("/") + "/audio/transcriptions",
              {"Content-Type": f"multipart/form-data; boundary={divisa}",
               **({"Authorization": f"Bearer {chave}"} if chave else {})}, corpo, prazo=90)
    return str(r.get("text", "")).strip()
