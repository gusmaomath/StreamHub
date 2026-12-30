"""Teste do fifine D6 (USB 3142:0007): brilho, imagens e leitura das teclas.

  python d6.py teste       roda o teste completo no aparelho
  python d6.py simular     confere os pacotes sem tocar no aparelho

Só envia DIS, LIG, CLE, BAT, STP e CONNECT. Nenhum comando de firmware.
"""
import ctypes as C
import io
import subprocess
import sys
import time
from ctypes import wintypes as W
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

PASTA = Path(__file__).parent
TAM_PACOTE = 512
# Conferido no aparelho: 100 px é o certo (105 e 112 ficam errados).
TAMANHOS = (100, 100, 100)


# ---------- protocolo (dados sem o byte de ID do relatório) ----------

def cmd(nome, resto=b""):
    return b"CRT\0\0" + nome + resto


DIS = cmd(b"DIS")
STP = cmd(b"STP")
CONNECT = cmd(b"CONNECT")
CLE_TUDO = cmd(b"CLE", b"\0\0\0\xff")


def lig(pct):
    return cmd(b"LIG", b"\0\0" + bytes([max(0, min(100, pct))]))


def id_imagem(tecla):
    """Tecla 1..15 (esquerda->direita, cima->baixo) para o id usado no envio."""
    linha, col = divmod(tecla - 1, 5)
    return (2 - linha) * 5 + col + 1


def bat(tecla, tamanho_jpeg):
    return cmd(b"BAT", b"\0\0" + tamanho_jpeg.to_bytes(2, "big") + bytes([id_imagem(tecla)]))


def blocos(dados):
    return [dados[i:i + TAM_PACOTE] for i in range(0, len(dados), TAM_PACOTE)]


def relatorio(dados):
    assert len(dados) <= TAM_PACOTE
    return b"\0" + dados.ljust(TAM_PACOTE, b"\0")


def tecla_do_relatorio(dados):
    """(tecla, apertada) ou None. `dados` já sem o byte de ID."""
    if len(dados) < 11 or dados[:3] != b"ACK" or not 1 <= dados[9] <= 15:
        return None
    return dados[9], dados[10] != 0


# ---------- imagens ----------

def desenhar(tecla, lado):
    cor = ((200, 60, 60), (40, 140, 90), (50, 100, 200))[(tecla - 1) // 5]
    img = Image.new("RGB", (lado, lado), cor)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, lado - 1, lado - 1], outline="white", width=2)  # mostra corte
    fonte = ImageFont.load_default(size=lado * 0.42)
    pequena = ImageFont.load_default(size=lado * 0.16)
    d.text((lado / 2, lado * 0.45), str(tecla), font=fonte, fill="white", anchor="mm")
    d.text((lado / 2, lado * 0.15), "TOPO", font=pequena, fill="white", anchor="mm")
    d.text((lado / 2, lado * 0.82), f"{lado}px", font=pequena, fill="white", anchor="mm")
    return img


def jpeg(tecla):
    img = desenhar(tecla, TAMANHOS[(tecla - 1) // 5]).rotate(180)
    saida = io.BytesIO()
    img.save(saida, "JPEG", quality=90)
    return saida.getvalue()


# ---------- HID no Windows ----------

class GUID(C.Structure):
    _fields_ = [("a", W.DWORD), ("b", W.WORD), ("c", W.WORD), ("d", C.c_ubyte * 8)]


class IFACE(C.Structure):
    _fields_ = [("cbSize", W.DWORD), ("guid", GUID), ("flags", W.DWORD), ("reserved", C.c_size_t)]


class OVERLAPPED(C.Structure):
    _fields_ = [("Internal", C.c_size_t), ("InternalHigh", C.c_size_t),
                ("Offset", W.DWORD), ("OffsetHigh", W.DWORD), ("hEvent", W.HANDLE)]


def _funcoes():
    k = C.WinDLL("kernel32", use_last_error=True)
    s = C.WinDLL("setupapi", use_last_error=True)
    h = C.WinDLL("hid")
    P = C.POINTER
    for f, res, args in (
        (k.CreateFileW, W.HANDLE, [W.LPCWSTR, W.DWORD, W.DWORD, C.c_void_p, W.DWORD, W.DWORD, W.HANDLE]),
        (k.CreateEventW, W.HANDLE, [C.c_void_p, W.BOOL, W.BOOL, W.LPCWSTR]),
        (k.ReadFile, W.BOOL, [W.HANDLE, C.c_void_p, W.DWORD, C.c_void_p, P(OVERLAPPED)]),
        (k.WriteFile, W.BOOL, [W.HANDLE, C.c_void_p, W.DWORD, C.c_void_p, P(OVERLAPPED)]),
        (k.WaitForSingleObject, W.DWORD, [W.HANDLE, W.DWORD]),
        (k.GetOverlappedResult, W.BOOL, [W.HANDLE, P(OVERLAPPED), P(W.DWORD), W.BOOL]),
        (k.CancelIoEx, W.BOOL, [W.HANDLE, P(OVERLAPPED)]),
        (k.ResetEvent, W.BOOL, [W.HANDLE]),
        (k.CloseHandle, W.BOOL, [W.HANDLE]),
        (s.SetupDiGetClassDevsW, W.HANDLE, [P(GUID), W.LPCWSTR, W.HWND, W.DWORD]),
        (s.SetupDiEnumDeviceInterfaces, W.BOOL, [W.HANDLE, C.c_void_p, P(GUID), W.DWORD, P(IFACE)]),
        (s.SetupDiGetDeviceInterfaceDetailW, W.BOOL,
         [W.HANDLE, P(IFACE), C.c_void_p, W.DWORD, P(W.DWORD), C.c_void_p]),
        (s.SetupDiDestroyDeviceInfoList, W.BOOL, [W.HANDLE]),
        (h.HidD_GetHidGuid, None, [P(GUID)]),
    ):
        f.restype, f.argtypes = res, args
    return k, s, h


def achar_d6():
    k, s, h = _funcoes()
    guid = GUID()
    h.HidD_GetHidGuid(C.byref(guid))
    lista = s.SetupDiGetClassDevsW(C.byref(guid), None, None, 0x12)  # presentes + interface
    try:
        i = 0
        while True:
            iface = IFACE(cbSize=C.sizeof(IFACE))
            if not s.SetupDiEnumDeviceInterfaces(lista, None, C.byref(guid), i, C.byref(iface)):
                return None
            i += 1
            precisa = W.DWORD()
            s.SetupDiGetDeviceInterfaceDetailW(lista, C.byref(iface), None, 0, C.byref(precisa), None)
            buf = C.create_string_buffer(precisa.value)
            C.cast(buf, C.POINTER(W.DWORD))[0] = 8 if C.sizeof(C.c_void_p) == 8 else 6
            if s.SetupDiGetDeviceInterfaceDetailW(lista, C.byref(iface), buf, precisa, None, None):
                caminho = C.wstring_at(C.addressof(buf) + 4)
                if "vid_3142&pid_0007" in caminho.lower():
                    return caminho
    finally:
        s.SetupDiDestroyDeviceInfoList(lista)


class D6:
    def __init__(self, caminho):
        self.k = _funcoes()[0]
        self.h = self.k.CreateFileW(caminho, 0xC0000000, 3, None, 3, 0x40000000, None)
        if self.h == W.HANDLE(-1).value:
            raise OSError(f"não abriu o aparelho (erro {C.get_last_error()})")
        self.ev_le = self.k.CreateEventW(None, True, False, None)
        self.ev_esc = self.k.CreateEventW(None, True, False, None)
        self.ov_le = None
        self.buf = C.create_string_buffer(TAM_PACOTE + 1)

    def enviar(self, dados):
        pacote = relatorio(dados)
        self.k.ResetEvent(self.ev_esc)
        ov = OVERLAPPED(hEvent=self.ev_esc)
        if not self.k.WriteFile(self.h, pacote, len(pacote), None, C.byref(ov)) and C.get_last_error() != 997:
            raise OSError(f"falha ao enviar (erro {C.get_last_error()})")
        if self.k.WaitForSingleObject(self.ev_esc, 2000) != 0:
            self.k.CancelIoEx(self.h, C.byref(ov))
            self.k.GetOverlappedResult(self.h, C.byref(ov), C.byref(W.DWORD()), True)
            raise OSError("o aparelho não respondeu ao envio")
        n = W.DWORD()
        if not self.k.GetOverlappedResult(self.h, C.byref(ov), C.byref(n), False):
            raise OSError(f"falha ao enviar (erro {C.get_last_error()})")

    def ler(self, espera_ms=200):
        """Um relatório (sem o byte de ID) ou None se nada chegou."""
        if self.ov_le is None:
            self.k.ResetEvent(self.ev_le)
            self.ov_le = OVERLAPPED(hEvent=self.ev_le)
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


# ---------- comandos ----------

def programa_antigo_aberto():
    saida = subprocess.run(["tasklist", "/FI", "IMAGENAME eq fifine Control Deck.exe", "/NH"],
                           capture_output=True, text=True, errors="replace", creationflags=0x08000000).stdout
    return "fifine" in saida.lower()


def teste():
    log = open(PASTA / "resultado.txt", "w", encoding="utf-8")

    def diz(texto):
        print(texto, flush=True)
        log.write(texto + "\n")
        log.flush()

    if programa_antigo_aberto():
        diz("Feche o fifine Control Deck (ícone perto do relógio > Sair) e rode de novo.")
        return 1
    caminho = achar_d6()
    if not caminho:
        diz("D6 não encontrado. Confira o cabo USB.")
        return 1
    d6 = D6(caminho)
    try:
        for dados in (DIS, lig(60), CLE_TUDO, STP):
            d6.enviar(dados)
        diz("1) Brilho: vai escurecer e voltar.")
        for tecla in range(1, 16):
            img = jpeg(tecla)
            d6.enviar(bat(tecla, len(img)))
            for bloco in blocos(img):
                d6.enviar(bloco)
        d6.enviar(STP)
        diz("2) Imagens enviadas às 15 teclas.")
        for pct in (10, 100, 60):
            time.sleep(1)
            d6.enviar(lig(pct))
        diz("3) Aperte as 15 teclas. Ctrl+C encerra (limite de 3 minutos).")
        vistas, inicio, ultimo, estranhos = set(), time.time(), time.time(), 0
        while len(vistas) < 15 and time.time() - inicio < 180:
            if time.time() - ultimo >= 8:
                d6.enviar(CONNECT)
                ultimo = time.time()
            dados = d6.ler()
            if dados is None:
                continue
            evento = tecla_do_relatorio(dados)
            if evento:
                tecla, apertada = evento
                diz(f"   tecla {tecla:2} {'apertada' if apertada else 'solta'}")
                if apertada:
                    vistas.add(tecla)
            elif estranhos < 10:
                estranhos += 1
                diz(f"   outro relatório: {dados[:16].hex(' ')}")
        faltam = sorted(set(range(1, 16)) - vistas)
        diz(f"Teclas lidas: {len(vistas)}/15" + (f". Faltaram: {faltam}" if faltam else ""))
    except KeyboardInterrupt:
        diz("Encerrado.")
    except OSError as erro:
        diz(f"ERRO: {erro}")
        return 1
    finally:
        d6.fechar()
    return 0


def simular():
    assert lig(60)[10] == 60 and len(lig(60)) == 11
    assert CLE_TUDO[11] == 0xFF
    p = bat(1, 0x1234)
    assert p[5:8] == b"BAT" and p[10:12] == b"\x12\x34" and p[12] == 11
    assert [id_imagem(t) for t in range(1, 16)] == [11, 12, 13, 14, 15, 6, 7, 8, 9, 10, 1, 2, 3, 4, 5]
    assert len(relatorio(STP)) == 513
    exemplo = bytes.fromhex("41434b00004f4b00000b01")  # captura publicada no Portfifine
    assert tecla_do_relatorio(exemplo) == (11, True)
    assert tecla_do_relatorio(bytes(11)) is None
    folha = Image.new("RGB", (5 * 120, 3 * 120), "black")
    for t in range(1, 16):
        dados = jpeg(t)
        assert len(dados) < 65536 and b"".join(blocos(dados)) == dados
        linha, col = divmod(t - 1, 5)
        folha.paste(Image.open(io.BytesIO(dados)).rotate(180), (col * 120, linha * 120))
    folha.save(PASTA / "previa.png")
    print("pacotes ok | aparelho:", "encontrado" if achar_d6() else "NÃO encontrado",
          "| programa antigo aberto:", "sim" if programa_antigo_aberto() else "não")
    return 0


if __name__ == "__main__":
    acao = sys.argv[1] if len(sys.argv) > 1 else ""
    if acao not in ("teste", "simular"):
        print(__doc__)
        sys.exit(2)
    sys.exit(teste() if acao == "teste" else simular())
