"""Roda os plugins já instalados no PC (protocolo do Stream Deck, por WebSocket).

Os plugins são lidos da pasta do programa antigo e não são copiados nem alterados
por aqui. Tudo escuta só em 127.0.0.1; cada conexão precisa de um código secreto.
"""
import base64
import ctypes
import hashlib
import io
import json
import mimetypes
import os
import secrets
import shutil
import struct
import subprocess
import threading
import time
from ctypes import wintypes as W
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from PIL import Image

ORIGEM = Path(os.environ.get("APPDATA", "")) / "HotSpot" / "StreamDock" / "plugins"
NODE_ANTIGO = Path(r"C:\Program Files (x86)\fifine Control Deck\node\node20.exe")
DISPOSITIVO = "e06ae0fa0b466d7a0d9696a11fc3246a"
PERMITIDOS = {".html", ".js", ".css", ".png", ".jpg", ".svg", ".gif", ".json", ".ttf", ".woff", ".woff2"}


def catalogo():
    """uuid da ação -> dados do plugin que a implementa."""
    acoes = {}
    for manifesto in ORIGEM.glob("*.sdPlugin/manifest.json"):
        try:
            m = json.loads(manifesto.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            continue
        codigo = m.get("CodePathWin") or m.get("CodePath") or ""
        textos = {}
        for idioma in ("pt.json", "en.json"):  # os nomes do manifesto às vezes são em chinês
            try:
                textos = json.loads((manifesto.parent / idioma).read_text(encoding="utf-8-sig"))
                break
            except (OSError, ValueError):
                pass
        for a in m.get("Actions", []):
            traducao = textos.get(a.get("UUID"))
            acoes[a.get("UUID")] = {
                "plugin": manifesto.parent.name, "codigo": codigo, "versao": m.get("Version", "1.0"),
                "nome": (isinstance(traducao, dict) and traducao.get("Name")) or a.get("Name", ""), "tela": a.get("PropertyInspectorPath") or m.get("PropertyInspectorPath") or "",
                "estados": [s.get("Image", "") for s in a.get("States", [])]}
    return acoes


# ---------- WebSocket (o mínimo do RFC 6455) ----------

GRADE = {"columns": 5, "rows": 3}  # o servidor atualiza com o aparelho conectado

class Ligacao:
    def __init__(self, leitura, escrita):
        self.r, self.w, self.trava = leitura, escrita, threading.Lock()

    def _ler(self, n):
        dados = self.r.read(n)
        if len(dados) != n:
            raise OSError("fim")
        return dados

    def receber(self):
        """Próxima mensagem de texto, ou None quando fecha."""
        mensagem = b""
        while True:
            a, b = self._ler(2)
            tamanho = b & 0x7F
            if tamanho == 126:
                tamanho = struct.unpack(">H", self._ler(2))[0]
            elif tamanho == 127:
                tamanho = struct.unpack(">Q", self._ler(8))[0]
            if tamanho + len(mensagem) > 8_000_000:
                return None
            mascara = self._ler(4) if b & 0x80 else b""
            dados = self._ler(tamanho)
            if mascara:
                chave = (mascara * (tamanho // 4 + 1))[:tamanho]
                dados = (int.from_bytes(dados, "big") ^ int.from_bytes(chave, "big")).to_bytes(tamanho, "big")
            opcode = a & 0x0F
            if opcode == 8:
                return None
            if opcode == 9:
                self._escrever(0x8A, dados)
            elif opcode in (0, 1, 2):
                mensagem += dados
                if a & 0x80:
                    return mensagem.decode("utf-8", "replace")

    def _escrever(self, primeiro, dados):
        n = len(dados)
        cabecalho = (bytes([primeiro, n]) if n < 126 else
                     bytes([primeiro, 126]) + struct.pack(">H", n) if n < 65536 else
                     bytes([primeiro, 127]) + struct.pack(">Q", n))
        with self.trava:
            self.w.write(cabecalho + dados)
            self.w.flush()

    def enviar(self, objeto):
        try:
            self._escrever(0x81, json.dumps(objeto).encode())
        except (OSError, ValueError):
            pass


# ---------- processos ----------

def criar_grupo():
    """Grupo do Windows que encerra os plugins (e filhos) quando o app sai."""
    class Basico(ctypes.Structure):
        _fields_ = [("a", ctypes.c_longlong), ("b", ctypes.c_longlong), ("LimitFlags", W.DWORD),
                    ("c", ctypes.c_size_t), ("d", ctypes.c_size_t), ("e", W.DWORD),
                    ("f", ctypes.c_size_t), ("g", W.DWORD), ("h", W.DWORD)]

    class Estendido(ctypes.Structure):
        _fields_ = [("basico", Basico), ("io", ctypes.c_ulonglong * 6), ("mem", ctypes.c_size_t * 4)]

    k = ctypes.WinDLL("kernel32")
    k.CreateJobObjectW.restype = W.HANDLE
    k.CreateJobObjectW.argtypes = [ctypes.c_void_p, W.LPCWSTR]
    k.SetInformationJobObject.argtypes = [W.HANDLE, ctypes.c_int, ctypes.c_void_p, W.DWORD]
    k.AssignProcessToJobObject.argtypes = [W.HANDLE, W.HANDLE]
    grupo = k.CreateJobObjectW(None, None)
    info = Estendido()
    info.basico.LimitFlags = 0x2000  # encerrar ao fechar
    k.SetInformationJobObject(grupo, 9, ctypes.byref(info), ctypes.sizeof(info))
    return lambda processo: k.AssignProcessToJobObject(grupo, int(processo._handle))


class Host:
    def __init__(self, porta, dados, ao_mudar, ao_ajustar, ao_avisar):
        """ao_mudar(ctx), ao_ajustar(ctx, ajustes), ao_avisar(ctx, ok)."""
        self.porta, self.dados = porta, Path(dados)
        self.ao_mudar, self.ao_ajustar, self.ao_avisar = ao_mudar, ao_ajustar, ao_avisar
        self.acoes = catalogo()
        self.trava = threading.RLock()
        self.plugins = {}   # pasta -> {"segredo", "ligacao", "fila"}
        self.telas = {}     # ctx -> (segredo, Ligacao)
        self.visiveis = {}  # ctx -> tecla
        self.vivo = {}      # ctx -> {"imagem", "titulo", "estado", "n"}
        self.segredos_tela = {}  # segredo -> ctx
        self.arquivo_global = self.dados / "plugins_global.json"
        try:
            self.globais = json.loads(self.arquivo_global.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.globais = {}
        self.agrupar = criar_grupo()

    # ----- início -----
    def ligar(self):
        host = self

        class Pedido(_Pedido):
            pass
        Pedido.host = host

        class Servidor(ThreadingHTTPServer):
            daemon_threads = True
            allow_reuse_address = False

        servidor = Servidor(("127.0.0.1", self.porta), Pedido)
        threading.Thread(target=servidor.serve_forever, daemon=True).start()

    def info(self, pasta, versao):
        return json.dumps({
            "application": {"font": "Segoe UI", "language": "pt", "platform": "windows",
                            "platformVersion": "10.0", "version": "3.10.194"},
            "colors": {"highlightColor": "#0078FFFF"}, "devicePixelRatio": 1,
            "devices": [{"id": DISPOSITIVO, "name": "D6", "size": GRADE, "type": 0}],
            "plugin": {"uuid": pasta.removesuffix(".sdPlugin"), "version": versao}})

    def iniciar_plugin(self, acao):
        pasta = acao["plugin"]
        with self.trava:
            if pasta in self.plugins:
                return
            self.plugins[pasta] = p = {"segredo": secrets.token_hex(16).upper(), "ligacao": None, "fila": []}
        alvo = (ORIGEM / pasta / acao["codigo"]).resolve()
        argumentos = ["-port", str(self.porta), "-pluginUUID", p["segredo"],
                      "-registerEvent", "registerPlugin", "-info", self.info(pasta, acao["versao"])]
        if alvo.suffix.lower() == ".exe":
            comando = [str(alvo)] + argumentos
        elif alvo.suffix.lower() == ".js":
            node = str(NODE_ANTIGO) if NODE_ANTIGO.exists() else shutil.which("node")
            comando = [node, str(alvo)] + argumentos if node else None
        else:
            comando = None
        if not comando or not alvo.is_file():
            print(f"plugin {pasta}: formato ainda não suportado", flush=True)
            return
        try:
            processo = subprocess.Popen(comando, cwd=alvo.parent, stdin=subprocess.DEVNULL,
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                        creationflags=0x08000000)
            self.agrupar(processo)
            print(f"plugin {pasta}: iniciado", flush=True)
        except OSError as erro:
            print(f"plugin {pasta}: {erro}", flush=True)

    # ----- mensagens para os plugins -----
    def para_plugin(self, pasta, mensagem):
        with self.trava:
            p = self.plugins.get(pasta)
            if not p:
                return
            if not p["ligacao"]:
                p["fila"].append(mensagem)
                del p["fila"][:-100]
                return
            ligacao = p["ligacao"]
        ligacao.enviar(mensagem)

    def evento(self, nome, tecla, posicao, extra=None):
        acao = self.acoes.get(tecla.get("uuid"))
        if not acao:
            return
        carga = {"settings": tecla.get("settings") or {}, "isInMultiAction": False, "controller": "Keypad",
                 "coordinates": {"column": posicao % GRADE["columns"], "row": posicao // GRADE["columns"]},
                 "state": self.vivo.get(tecla["ctx"], {}).get("estado", 0), **(extra or {})}
        self.para_plugin(acao["plugin"], {"event": nome, "action": tecla["uuid"], "context": tecla["ctx"],
                                          "device": DISPOSITIVO, "payload": carga})

    def mostrar(self, teclas):
        """Informa quais teclas de plugin estão na tela agora."""
        agora = {t["ctx"]: (dict(t), i) for i, t in enumerate(teclas) if t and t.get("type") == "plugin"}
        with self.trava:
            antes, self.visiveis = self.visiveis, agora
        for ctx, (tecla, i) in antes.items():
            if ctx not in agora:
                self.evento("willDisappear", tecla, i)
        for ctx, (tecla, i) in agora.items():
            if ctx not in antes:
                acao = self.acoes.get(tecla["uuid"])
                if acao:
                    self.iniciar_plugin(acao)
                    self.evento("willAppear", tecla, i)

    def apertar(self, tecla, posicao):
        acao = self.acoes.get(tecla.get("uuid"))
        p = acao and self.plugins.get(acao["plugin"])
        if not p or not p["ligacao"]:
            return False
        self.evento("keyDown", tecla, posicao)
        threading.Timer(0.08, self.evento, ("keyUp", tecla, posicao)).start()
        return True

    def desenho(self, tecla):
        """(imagem PIL ou None, título ou None) que o plugin definiu."""
        v = self.vivo.get(tecla.get("ctx"), {})
        imagem = v.get("imagem")
        if imagem is None and (v.get("estado") or not tecla.get("image")):
            acao = self.acoes.get(tecla.get("uuid"))
            estados, estado = (acao["estados"] if acao else []), v.get("estado", 0)
            if estado < len(estados) and estados[estado]:
                base = ORIGEM / acao["plugin"] / estados[estado]
                for arquivo in (base, base.with_name(base.name + ".png")):
                    if arquivo.is_file() and arquivo.suffix.lower() in (".png", ".jpg"):
                        imagem = Image.open(arquivo).convert("RGBA").resize((100, 100))
                        break
        return imagem, v.get("titulo")

    # ----- mensagens dos plugins e das telas de ajuste -----
    def salvar_globais(self):
        self.dados.mkdir(parents=True, exist_ok=True)
        self.arquivo_global.write_text(json.dumps(self.globais), encoding="utf-8")

    def tratar_plugin(self, pasta, m):
        evento, ctx, carga = m.get("event"), m.get("context"), m.get("payload") or {}
        if evento in ("setImage", "setTitle", "setState"):
            v = self.vivo.setdefault(ctx, {"n": 0})
            if evento == "setTitle":
                v["titulo"] = str(carga.get("title", ""))[:40]
            elif evento == "setState":
                v["estado"], v["imagem"] = int(carga.get("state", 0)), None
            else:
                v["imagem"] = ler_imagem(carga.get("image"))
            v["n"] += 1
            self.ao_mudar(ctx)
        elif evento == "setSettings":
            self.ao_ajustar(ctx, carga)
            if ctx in self.telas:
                self.telas[ctx][1].enviar({"event": "didReceiveSettings", "context": ctx,
                                           "payload": {"settings": carga}})
        elif evento == "getSettings" and ctx in self.visiveis:
            tecla, i = self.visiveis[ctx]
            self.evento("didReceiveSettings", tecla, i)
        elif evento in ("setGlobalSettings", "getGlobalSettings"):
            if evento == "setGlobalSettings":
                self.globais[pasta] = carga
                self.salvar_globais()
            resposta = {"event": "didReceiveGlobalSettings", "payload": {"settings": self.globais.get(pasta, {})}}
            if evento == "getGlobalSettings":
                self.para_plugin(pasta, resposta)
            for c, (_, ligacao) in list(self.telas.items()):
                if self.pasta_de(c) == pasta:
                    ligacao.enviar(resposta)
        elif evento == "sendToPropertyInspector" and ctx in self.telas:
            self.telas[ctx][1].enviar(m)
        elif evento in ("showOk", "showAlert"):
            self.ao_avisar(ctx, evento == "showOk")
        elif evento == "openUrl":
            abrir_link(carga.get("url", ""))

    def pasta_de(self, ctx):
        item = self.visiveis.get(ctx)
        acao = item and self.acoes.get(item[0]["uuid"])
        return acao["plugin"] if acao else None

    def tratar_tela(self, ctx, ligacao, m):
        evento, carga = m.get("event"), m.get("payload") or {}
        pasta, item = self.pasta_de(ctx), self.visiveis.get(ctx)
        if not item:
            return
        tecla, i = item
        if evento == "setSettings":
            tecla["settings"] = carga
            self.ao_ajustar(ctx, carga)
            self.evento("didReceiveSettings", tecla, i)
        elif evento == "getSettings":
            ligacao.enviar({"event": "didReceiveSettings", "context": ctx, "action": tecla["uuid"],
                            "payload": {"settings": tecla.get("settings") or {}}})
        elif evento == "sendToPlugin":
            self.para_plugin(pasta, {"event": "sendToPlugin", "action": tecla["uuid"], "context": ctx,
                                     "payload": carga})
        elif evento in ("setGlobalSettings", "getGlobalSettings"):
            resposta = {"event": "didReceiveGlobalSettings"}
            if evento == "setGlobalSettings":
                self.globais[pasta] = carga
                self.salvar_globais()
                self.para_plugin(pasta, {**resposta, "payload": {"settings": carga}})
            else:
                ligacao.enviar({**resposta, "payload": {"settings": self.globais.get(pasta, {})}})
        elif evento == "openUrl":
            abrir_link(carga.get("url", ""))

    def endereco_da_tela(self, tecla):
        """URL da tela de ajustes do plugin para uma tecla, ou ''."""
        acao = self.acoes.get(tecla.get("uuid"))
        if not acao or not acao["tela"]:
            return ""
        segredo = secrets.token_hex(16)
        self.segredos_tela[segredo] = tecla["ctx"]
        return f"http://127.0.0.1:{self.porta}/pi/{acao['plugin']}/{acao['tela']}?s={segredo}"


def abrir_link(url):
    if isinstance(url, str) and url.lower().startswith(("http://", "https://")):
        os.startfile(url)


def ler_imagem(data_url):
    """data:image/png|jpeg;base64 -> imagem 100x100; outros formatos são ignorados."""
    if not isinstance(data_url, str) or not data_url.startswith("data:image/"):
        return None
    cabecalho, _, corpo = data_url.partition(",")
    if not cabecalho.endswith(";base64") or "svg" in cabecalho:
        return None
    try:
        return Image.open(io.BytesIO(base64.b64decode(corpo)), formats=["PNG", "JPEG", "GIF"]).convert("RGBA").resize((100, 100))
    except (OSError, ValueError):
        return None


class _Pedido(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    host: Host

    def log_message(self, *_):
        pass

    def do_GET(self):
        locais = {f"127.0.0.1:{self.host.porta}", f"localhost:{self.host.porta}"}
        if self.headers.get("Host") not in locais:
            return self.negar(403)
        if self.headers.get("Upgrade", "").lower() == "websocket":
            return self.websocket()
        self.arquivo()

    def negar(self, codigo):
        self.send_response(codigo)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def websocket(self):
        chave = self.headers.get("Sec-WebSocket-Key", "")
        aceite = base64.b64encode(hashlib.sha1((chave + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest())
        self.send_response(101)
        self.send_header("Upgrade", "websocket")
        self.send_header("Connection", "Upgrade")
        self.send_header("Sec-WebSocket-Accept", aceite.decode())
        self.end_headers()
        self.close_connection = True
        host, ligacao = self.host, Ligacao(self.rfile, self.wfile)
        try:
            primeiro = json.loads(ligacao.receber() or "{}")
            segredo = primeiro.get("uuid")
            if primeiro.get("event") == "registerPlugin":
                pasta = next((n for n, p in host.plugins.items() if p["segredo"] == segredo), None)
                if not pasta:
                    return
                with host.trava:
                    p = host.plugins[pasta]
                    p["ligacao"], fila, p["fila"] = ligacao, p["fila"], []
                print(f"plugin {pasta}: conectado", flush=True)
                ligacao.enviar({"event": "deviceDidConnect", "device": DISPOSITIVO,
                                "deviceInfo": {"name": "D6", "size": GRADE, "type": 0}})
                for mensagem in fila:
                    ligacao.enviar(mensagem)
                while (texto := ligacao.receber()) is not None:
                    host.tratar_plugin(pasta, json.loads(texto))
            elif primeiro.get("event") == "registerPropertyInspector" and segredo in host.segredos_tela:
                ctx = host.segredos_tela[segredo]
                host.telas[ctx] = (segredo, ligacao)
                item = host.visiveis.get(ctx)
                if item:
                    host.para_plugin(host.pasta_de(ctx), {"event": "propertyInspectorDidAppear", "context": ctx,
                                                          "action": item[0]["uuid"], "device": DISPOSITIVO})
                while (texto := ligacao.receber()) is not None:
                    host.tratar_tela(ctx, ligacao, json.loads(texto))
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as erro:
            if str(erro) != "fim":
                print(f"plugin: ligação encerrada ({type(erro).__name__})", flush=True)

    def arquivo(self):
        url = urlsplit(self.path)
        partes = unquote(url.path).split("/")
        if len(partes) < 4 or partes[1] != "pi" or not partes[2].endswith(".sdPlugin"):
            return self.negar(404)
        raiz = (ORIGEM / partes[2]).resolve()
        alvo = (raiz / "/".join(partes[3:])).resolve()
        # nunca entrega o código, os dados nem os registros do plugin (há senhas neles)
        privado = {"plugin", "log", "logs", "data", "node_modules"}
        if (not alvo.is_relative_to(raiz) or raiz.parent != ORIGEM.resolve() or not alvo.is_file()
                or alvo.suffix.lower() not in PERMITIDOS
                or privado & {p.lower() for p in alvo.relative_to(raiz).parts[:-1]}):
            return self.negar(404)
        corpo = alvo.read_bytes()
        segredo = parse_qs(url.query).get("s", [""])[0]
        ctx = self.host.segredos_tela.get(segredo)
        item = self.host.visiveis.get(ctx)
        if alvo.suffix.lower() == ".html" and item:
            acao = self.host.acoes[item[0]["uuid"]]
            dados = {"action": item[0]["uuid"], "context": ctx, "device": DISPOSITIVO,
                     "payload": {"settings": item[0].get("settings") or {}, "controller": "Keypad",
                                 "coordinates": {"column": item[1] % GRADE["columns"], "row": item[1] // GRADE["columns"]}}}
            args = [self.host.porta, segredo, "registerPropertyInspector",
                    self.host.info(acao["plugin"], acao["versao"]), json.dumps(dados)]
            corpo += ("<script>addEventListener('load',()=>setTimeout(()=>{const f=window.connectElgatoStreamDeckSocket"
                      f"||window.connectSocket; if(f) f(...{json.dumps(args).replace('<', chr(92) + 'u003c')})}},50))</script>").encode()
        self.send_response(200)
        self.send_header("Content-Type", mimetypes.guess_type(alvo.name)[0] or "application/octet-stream")
        self.send_header("Content-Length", str(len(corpo)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(corpo)
