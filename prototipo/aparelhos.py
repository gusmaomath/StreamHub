"""Modelos de aparelhos de teclas suportados e a conversa com cada um.

Só o fifine D6 foi testado em um aparelho de verdade. Os outros seguem o que
os projetos abertos publicam (python-elgato-streamdeck para Elgato; mirajazz,
opendeck-akp153 e opendeck-akp03 para a família Mirabox/Ajazz).
Nenhum comando de firmware é enviado.
"""
import ctypes as C
import io
import re
from ctypes import wintypes as W
from dataclasses import dataclass

from PIL import Image

import d6


@dataclass(frozen=True)
class Modelo:
    nome: str
    vid: int
    pid: int
    familia: str          # "crt" (Mirabox e parentes) ou "elgato1" / "elgato2"
    colunas: int
    linhas: int
    imagem: int = 100     # lado da imagem de uma tecla
    giro: int = 180       # graus no sentido anti-horário, antes de enviar
    espelho: bool = False  # espelha de cima para baixo depois do giro
    pacote: int = 512     # crt: tamanho do pacote
    ids_imagem: tuple = ()  # id de envio de cada tecla (None = tecla sem tela)
    ids_tecla: tuple = ()   # id que o aparelho manda ao apertar
    solta: bool = True      # informa quando a tecla é solta
    menores: tuple = ()     # (posições, lado) com tela menor
    testado: bool = False

    @property
    def teclas(self):
        return self.colunas * self.linhas

    @property
    def usage_page(self):
        return 0x0C if self.familia.startswith("elgato") else 0xFFA0

    def lado(self, i):
        return self.menores[1] if self.menores and i in self.menores[0] else self.imagem


# ---------- tabela ----------

_D6 = tuple(d6.id_imagem(t) for t in range(1, 16))
_AKP153 = tuple(n + 1 for n in (12, 9, 6, 3, 0, 15, 13, 10, 7, 4, 1, 16, 14, 11, 8, 5, 2, 17))
_AKP03_IMG = (1, 2, 3, 4, 5, 6, None, None, None)
_AKP03_TEC = (1, 2, 3, 4, 5, 6, 0x25, 0x30, 0x31)

MODELOS = [Modelo("fifine D6", 0x3142, 0x0007, "crt", 5, 3, ids_imagem=_D6, ids_tecla=tuple(range(1, 16)),
                  testado=True)]


def _akp153(nome, vid, pid, versao):
    novo = versao >= 3
    MODELOS.append(Modelo(nome, vid, pid, "crt", 6, 3, imagem=95 if novo else 85, giro=90,
                          pacote=1024 if novo else 512, ids_imagem=_AKP153, ids_tecla=_AKP153, solta=novo,
                          menores=((5, 11, 17), 82) if novo else ()))


def _akp03(nome, vid, pid, versao):
    novo = versao >= 3
    MODELOS.append(Modelo(nome, vid, pid, "crt", 3, 3, imagem=64 if novo else 60, giro=-90 if novo else 0,
                          pacote=1024, ids_imagem=_AKP03_IMG, ids_tecla=_AKP03_TEC, solta=novo))


for dados in (("Mirabox HSV293S", 0x5548, 0x6670, 1), ("Mirabox HSV293S V3", 0x6603, 0x1014, 3),
              ("Mirabox HSV293S V3", 0x6603, 0x1005, 3), ("Ajazz AKP153", 0x5548, 0x6674, 1),
              ("Ajazz AKP153E", 0x0300, 0x1010, 1), ("Ajazz AKP153R", 0x0300, 0x1020, 1),
              ("Ajazz AKP153E rev. 2", 0x0300, 0x3010, 3), ("Ajazz AKP153R rev. 2", 0x0300, 0x3011, 3),
              ("Mars Gaming MSD-ONE", 0x0B00, 0x1000, 1), ("Mars Gaming MSD-ONE", 0x0B00, 0x1005, 3),
              ("Mad Dog GK150K", 0x0C00, 0x1000, 1), ("Mad Dog GK150K V3", 0x1200, 0x2014, 3),
              ("Mad Dog GK150KN Neo", 0x1200, 0x2026, 3), ("Risemode Vision 01", 0x0A00, 0x1001, 1),
              ("Soomfon Stream Controller", 0x1500, 0x3003, 3), ("Exibel XF-A3503A", 0x1500, 0x3004, 3),
              ("Streonor S15", 0x1500, 0x3005, 3), ("TMICE Stream Controller", 0x0500, 0x1001, 1),
              ("Womier D15", 0x0600, 0x1000, 1), ("Monstargear TS115", 0x0400, 0x1000, 1),
              ("Kmart Anko Shortcut Dock", 0x0100, 0x1008, 3)):
    _akp153(*dados)

for dados in (("Ajazz AKP03", 0x0300, 0x1001, 2), ("Ajazz AKP03E", 0x0300, 0x1002, 2),
              ("Ajazz AKP03R", 0x0300, 0x1003, 2), ("Ajazz AKP03E rev. 2", 0x0300, 0x3002, 3),
              ("Ajazz AKP03R rev. 2", 0x0300, 0x3003, 3), ("Mirabox N3", 0x6602, 0x1000, 2),
              ("Mirabox N3", 0x6602, 0x1002, 2), ("Mirabox N3", 0x6603, 0x1002, 3),
              ("Mirabox N3", 0x6603, 0x1003, 3), ("Soomfon Stream Controller SE", 0x1500, 0x3001, 3),
              ("Mars Gaming MSD-TWO", 0x0B00, 0x1001, 2), ("TreasLin N3", 0x5548, 0x1001, 3),
              ("Redragon Skyrider SS-551", 0x0200, 0x2000, 3)):
    _akp03(*dados)


def _elgato(nome, pid, familia, colunas, linhas, lado, giro=180, espelho=False):
    MODELOS.append(Modelo(nome, 0x0FD9, pid, familia, colunas, linhas, imagem=lado, giro=giro, espelho=espelho))


_elgato("Elgato Stream Deck (1ª geração)", 0x0060, "elgato1", 5, 3, 72)
_elgato("Elgato Stream Deck V2", 0x006D, "elgato2", 5, 3, 72)
_elgato("Elgato Stream Deck MK.2", 0x0080, "elgato2", 5, 3, 72)
_elgato("Elgato Stream Deck Mini", 0x0063, "elgato1", 3, 2, 80, giro=90, espelho=True)
_elgato("Elgato Stream Deck Mini MK.2", 0x0090, "elgato1", 3, 2, 80, giro=90, espelho=True)
_elgato("Elgato Stream Deck XL", 0x006C, "elgato2", 8, 4, 96)
_elgato("Elgato Stream Deck XL V2", 0x008F, "elgato2", 8, 4, 96)
_elgato("Elgato Stream Deck Neo", 0x009A, "elgato2", 4, 2, 96)
_elgato("Elgato Stream Deck +", 0x0084, "elgato2", 4, 2, 120, giro=0)

POR_USB = {(m.vid, m.pid): m for m in MODELOS}


def converter(modelo, i, img):
    """Imagem 100x100 -> bytes no formato que a tecla `i` do modelo espera."""
    lado = modelo.lado(i)
    if img.size != (lado, lado):
        img = img.resize((lado, lado), Image.LANCZOS)
    if modelo.giro:
        img = img.rotate(modelo.giro)
    if modelo.espelho:
        img = img.transpose(Image.FLIP_TOP_BOTTOM)
    saida = io.BytesIO()
    if modelo.familia == "elgato1":
        img.convert("RGB").save(saida, "BMP")
    else:
        img.save(saida, "JPEG", quality=90)
    return saida.getvalue()


# ---------- HID ----------

class _Caps(C.Structure):
    _fields_ = [("usage", W.USHORT), ("usage_page", W.USHORT), ("entrada", W.USHORT), ("saida", W.USHORT),
                ("funcao", W.USHORT), ("resto", W.USHORT * 27)]


def _caps(caminho):
    """Tamanhos dos relatórios, sem pedir leitura nem escrita."""
    k, _, h = d6._funcoes()
    aparelho = k.CreateFileW(caminho, 0, 3, None, 3, 0, None)
    if aparelho == W.HANDLE(-1).value:
        return None
    preparado, caps = C.c_void_p(), _Caps()
    h.HidD_GetPreparsedData.argtypes = [W.HANDLE, C.POINTER(C.c_void_p)]
    h.HidP_GetCaps.argtypes = [C.c_void_p, C.POINTER(_Caps)]
    h.HidD_FreePreparsedData.argtypes = [C.c_void_p]
    try:
        if not h.HidD_GetPreparsedData(aparelho, C.byref(preparado)):
            return None
        h.HidP_GetCaps(preparado, C.byref(caps))
        h.HidD_FreePreparsedData(preparado)
        return caps
    finally:
        k.CloseHandle(aparelho)


def _caminhos():
    """Todos os aparelhos HID presentes."""
    k, s, h = d6._funcoes()
    guid = d6.GUID()
    h.HidD_GetHidGuid(C.byref(guid))
    lista = s.SetupDiGetClassDevsW(C.byref(guid), None, None, 0x12)
    try:
        i = 0
        while True:
            iface = d6.IFACE(cbSize=C.sizeof(d6.IFACE))
            if not s.SetupDiEnumDeviceInterfaces(lista, None, C.byref(guid), i, C.byref(iface)):
                return
            i += 1
            precisa = W.DWORD()
            s.SetupDiGetDeviceInterfaceDetailW(lista, C.byref(iface), None, 0, C.byref(precisa), None)
            buf = C.create_string_buffer(precisa.value)
            C.cast(buf, C.POINTER(W.DWORD))[0] = 8 if C.sizeof(C.c_void_p) == 8 else 6
            if s.SetupDiGetDeviceInterfaceDetailW(lista, C.byref(iface), buf, precisa, None, None):
                yield C.wstring_at(C.addressof(buf) + 4)
    finally:
        s.SetupDiDestroyDeviceInfoList(lista)


def identificar(caminho):
    achado = re.search(r"vid_([0-9a-f]{4})&pid_([0-9a-f]{4})", caminho.lower())
    return achado and POR_USB.get((int(achado[1], 16), int(achado[2], 16)))


def procurar():
    """(modelo, caminho, caps) do primeiro aparelho conhecido, ou None."""
    for caminho in _caminhos():
        modelo = identificar(caminho)
        if modelo:
            caps = _caps(caminho)
            if caps and caps.usage_page == modelo.usage_page:
                return modelo, caminho, caps
    return None


class Canal:
    """Leitura e escrita cruas, com o tamanho de relatório que o aparelho declara."""

    def __init__(self, caminho, caps):
        self.k, _, self.hid = d6._funcoes()
        self.h = self.k.CreateFileW(caminho, 0xC0000000, 3, None, 3, 0x40000000, None)
        if self.h == W.HANDLE(-1).value:
            raise OSError(f"não abriu o aparelho (erro {C.get_last_error()})")
        self.saida, self.funcao = caps.saida, caps.funcao
        self.ev_le = self.k.CreateEventW(None, True, False, None)
        self.ev_esc = self.k.CreateEventW(None, True, False, None)
        self.ov_le = None
        self.buf = C.create_string_buffer(max(caps.entrada, 64))

    def escrever(self, relatorio):
        """`relatorio` começa pelo ID; é completado com zeros."""
        pacote = relatorio.ljust(max(self.saida, len(relatorio)), b"\0")
        self.k.ResetEvent(self.ev_esc)
        ov = d6.OVERLAPPED(hEvent=self.ev_esc)
        if not self.k.WriteFile(self.h, pacote, len(pacote), None, C.byref(ov)) and C.get_last_error() != 997:
            raise OSError(f"falha ao enviar (erro {C.get_last_error()})")
        if self.k.WaitForSingleObject(self.ev_esc, 2000) != 0:
            self.k.CancelIoEx(self.h, C.byref(ov))
            self.k.GetOverlappedResult(self.h, C.byref(ov), C.byref(W.DWORD()), True)
            raise OSError("o aparelho não respondeu ao envio")
        if not self.k.GetOverlappedResult(self.h, C.byref(ov), C.byref(W.DWORD()), False):
            raise OSError(f"falha ao enviar (erro {C.get_last_error()})")

    def recurso(self, relatorio):
        """Relatório de função (brilho dos Elgato)."""
        pacote = relatorio.ljust(max(self.funcao, len(relatorio)), b"\0")
        self.hid.HidD_SetFeature.argtypes = [W.HANDLE, C.c_void_p, W.ULONG]
        self.hid.HidD_SetFeature.restype = W.BOOLEAN
        if not self.hid.HidD_SetFeature(self.h, pacote, len(pacote)):
            raise OSError("o aparelho recusou o ajuste")

    def ler(self, espera_ms):
        """Relatório de entrada sem o byte de ID, ou None."""
        if self.ov_le is None:
            self.k.ResetEvent(self.ev_le)
            self.ov_le = d6.OVERLAPPED(hEvent=self.ev_le)
            ok = self.k.ReadFile(self.h, self.buf, len(self.buf), None, C.byref(self.ov_le))
            if not ok and C.get_last_error() != 997:
                raise OSError(f"falha ao ler (erro {C.get_last_error()})")
        if self.k.WaitForSingleObject(self.ev_le, espera_ms) != 0:
            return None
        n = W.DWORD()
        ok = self.k.GetOverlappedResult(self.h, C.byref(self.ov_le), C.byref(n), False)
        self.ov_le = None
        if not ok:
            raise OSError(f"falha ao ler (erro {C.get_last_error()})")
        return self.buf.raw[1:n.value]

    def fechar(self):
        if self.ov_le is not None:
            self.k.CancelIoEx(self.h, C.byref(self.ov_le))
            self.k.GetOverlappedResult(self.h, C.byref(self.ov_le), C.byref(W.DWORD()), True)
        for x in (self.ev_le, self.ev_esc, self.h):
            self.k.CloseHandle(x)


# ---------- comandos por família ----------

class Aparelho:
    def __init__(self, modelo, canal):
        self.modelo, self.canal = modelo, canal
        self.antes = [False] * modelo.teclas

    def _crt(self, dados):
        self.canal.escrever(b"\0" + dados.ljust(self.modelo.pacote, b"\0"))

    def iniciar(self):
        if self.modelo.familia == "crt":
            for dados in (d6.DIS, d6.CLE_TUDO, d6.STP):
                self._crt(dados)

    def brilho(self, pct):
        pct = max(0, min(100, pct))
        if self.modelo.familia == "crt":
            self._crt(d6.lig(pct))
        elif self.modelo.familia == "elgato1":
            self.canal.recurso(bytes([0x05, 0x55, 0xAA, 0xD1, 0x01, pct]).ljust(17, b"\0"))
        else:
            self.canal.recurso(bytes([0x03, 0x08, pct]).ljust(32, b"\0"))

    def imagem(self, i, dados):
        m = self.modelo
        if m.familia == "crt":
            alvo = m.ids_imagem[i]
            if alvo is None:
                return
            self._crt(d6.cmd(b"BAT", b"\0\0" + len(dados).to_bytes(2, "big") + bytes([alvo])))
            for n in range(0, len(dados), m.pacote):
                self._crt(dados[n:n + m.pacote])
        elif m.familia == "elgato1":
            primeira = m.pid == 0x0060
            if primeira:  # a primeira geração numera cada linha da direita para a esquerda
                i = i - i % m.colunas + (m.colunas - 1 - i % m.colunas)
            parte, tamanho = (len(dados) // 2, 8191) if primeira else (1008, 1024)
            total = -(-len(dados) // parte)
            for n in range(total):
                cabeca = bytes([0x02, 0x01, n + 1 if primeira else n, 0, n == total - 1, i + 1]).ljust(16, b"\0")
                self.canal.escrever((cabeca + dados[n * parte:(n + 1) * parte]).ljust(tamanho, b"\0"))
        else:
            total = -(-len(dados) // 1016)
            for n in range(total):
                pedaco = dados[n * 1016:(n + 1) * 1016]
                cabeca = (bytes([0x02, 0x07, i, n == total - 1]) + len(pedaco).to_bytes(2, "little")
                          + n.to_bytes(2, "little"))
                self.canal.escrever((cabeca + pedaco).ljust(1024, b"\0"))

    def confirmar(self):
        if self.modelo.familia == "crt":
            self._crt(d6.STP)

    def manter(self):
        if self.modelo.familia == "crt":
            self._crt(d6.CONNECT)

    def ler(self, espera_ms=50):
        """Posições das teclas que acabaram de ser apertadas."""
        dados = self.canal.ler(espera_ms)
        if not dados:
            return []
        m = self.modelo
        if m.familia == "crt":
            if len(dados) < 11 or dados[:3] != b"ACK" or dados[9] not in m.ids_tecla:
                return []
            return [m.ids_tecla.index(dados[9])] if dados[10] or not m.solta else []
        if m.familia == "elgato1":
            estado = dados[:m.teclas]
            if m.pid == 0x0060:
                estado = bytes(b for n in range(0, m.teclas, m.colunas) for b in estado[n:n + m.colunas][::-1])
        else:
            if m.pid == 0x0084 and dados[0] != 0:  # botões giratórios e faixa de toque: ainda sem uso
                return []
            estado = dados[3:3 + m.teclas]
        agora = [bool(b) for b in estado] + [False] * (m.teclas - len(estado))
        novas = [i for i, apertada in enumerate(agora) if apertada and not self.antes[i]]
        self.antes = agora
        return novas

    def fechar(self):
        self.canal.fechar()


def abrir():
    achado = procurar()
    if not achado:
        return None
    modelo, caminho, caps = achado
    return Aparelho(modelo, Canal(caminho, caps))
