"""Repete uma sequência de teclas gravada na janela do app.

Formato: "vezes|+KeyA 80 -KeyA". "+" aperta, "-" solta e os números são esperas em milissegundos.
Os nomes das teclas são os `code` do navegador.
"""
import ctypes
import re
import threading

# código do navegador -> código virtual do Windows
VK = {**{f"Key{c}": ord(c) for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"}, **{f"Digit{n}": 0x30 + n for n in range(10)},
      **{f"F{n}": 0x6F + n for n in range(1, 25)}, **{f"Numpad{n}": 0x60 + n for n in range(10)},
      "ShiftLeft": 0xA0, "ShiftRight": 0xA1, "ControlLeft": 0xA2, "ControlRight": 0xA3, "AltLeft": 0xA4,
      "AltRight": 0xA5, "MetaLeft": 0x5B, "MetaRight": 0x5C, "Enter": 0x0D, "NumpadEnter": 0x0D, "Escape": 0x1B,
      "Tab": 0x09, "Space": 0x20, "Backspace": 0x08, "Delete": 0x2E, "Insert": 0x2D, "Home": 0x24, "End": 0x23,
      "PageUp": 0x21, "PageDown": 0x22, "ArrowLeft": 0x25, "ArrowUp": 0x26, "ArrowRight": 0x27, "ArrowDown": 0x28,
      "CapsLock": 0x14, "PrintScreen": 0x2C, "Semicolon": 0xBA, "Equal": 0xBB, "Comma": 0xBC, "Minus": 0xBD,
      "Period": 0xBE, "Slash": 0xBF, "Backquote": 0xC0, "BracketLeft": 0xDB, "Backslash": 0xDC,
      "BracketRight": 0xDD, "Quote": 0xDE, "IntlBackslash": 0xE2, "IntlRo": 0xC1, "NumpadMultiply": 0x6A,
      "NumpadAdd": 0x6B, "NumpadSubtract": 0x6D, "NumpadDecimal": 0x6E, "NumpadDivide": 0x6F,
      "NumpadComma": 0xC2, "ContextMenu": 0x5D}
ESTENDIDAS = {"ControlRight", "AltRight", "MetaLeft", "MetaRight", "NumpadEnter", "NumpadDivide", "Delete",
              "Insert", "Home", "End", "PageUp", "PageDown", "ArrowLeft", "ArrowUp", "ArrowRight", "ArrowDown",
              "PrintScreen", "ContextMenu"}
PASSOS, VEZES, DURACAO = 400, 20, 60_000

_parar = threading.Event()
_rodando = threading.Lock()


def ler(valor):
    """(vezes, [("+"|"-", código) ou espera em ms]). ValueError se não der para repetir."""
    vezes, _, corpo = str(valor).rpartition("|")
    vezes = int(vezes or 1)
    passos = []
    for p in corpo.split():
        if re.fullmatch(r"\d{1,5}", p):
            passos.append(min(int(p), 5000))
        elif p[0] in "+-" and p[1:] in VK:
            passos.append((p[0], p[1:]))
        else:
            raise ValueError("macro não reconhecida: grave de novo")
    if not any(isinstance(p, tuple) for p in passos):
        raise ValueError("grave a macro primeiro")
    if len(passos) > PASSOS or not 1 <= vezes <= VEZES:
        raise ValueError("macro longa demais")
    if vezes * sum(p for p in passos if isinstance(p, int)) > DURACAO:
        raise ValueError("a macro passaria de 1 minuto")
    return vezes, passos


def _enviar(codigo, soltar):
    u = ctypes.windll.user32
    vk = VK[codigo]
    u.keybd_event(vk, u.MapVirtualKeyW(vk, 0), (1 if codigo in ESTENDIDAS else 0) | (2 if soltar else 0), 0)


def _tocar(vezes, passos, enviar):
    presas = []
    try:
        for _ in range(vezes):
            for p in passos:
                if isinstance(p, int):
                    if _parar.wait(p / 1000):
                        return
                    continue
                if _parar.wait(0.008):  # sem pausa alguma, muitos programas perdem teclas
                    return
                enviar(p[1], p[0] == "-")
                if p[0] == "+":
                    presas.append(p[1])
                elif p[1] in presas:
                    presas.remove(p[1])
    finally:
        for codigo in dict.fromkeys(presas):  # nunca deixa uma tecla presa
            enviar(codigo, True)
        _rodando.release()


def alternar(valor, enviar=_enviar):
    """Começa a macro; se já houver uma rodando, para."""
    vezes, passos = ler(valor)
    if not _rodando.acquire(blocking=False):
        _parar.set()
        return "Macro parada"
    _parar.clear()
    threading.Thread(target=_tocar, args=(vezes, passos, enviar), daemon=True).start()
    return "Macro em execução (toque de novo para parar)"
