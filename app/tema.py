"""Cor da barra de título e do fundo da janela, no mesmo modo (claro ou escuro) da interface."""
import ctypes
import winreg

_escolha = ""  # "", "claro" ou "escuro": o que foi escolhido em Ajustes


def escuro(escolha=None):
    global _escolha
    if escolha is not None:
        _escolha = escolha
    if _escolha in ("claro", "escuro"):
        return _escolha == "escuro"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
            return not winreg.QueryValueEx(k, "AppsUseLightTheme")[0]
    except OSError:
        return True


def fundo():
    return "#0a0e22" if escuro() else "#ffffff"  # a superfície de tokens.css


def barra_de_titulo(janela, escolha=None):
    valor = ctypes.c_int(escuro(escolha))
    if getattr(janela, "native", None):
        ctypes.windll.dwmapi.DwmSetWindowAttribute(ctypes.c_void_p(janela.native.Handle.ToInt64()), 20,
                                                   ctypes.byref(valor), 4)
