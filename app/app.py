"""StreamHub como programa de Windows: janela própria e ícone perto do relógio."""
import ctypes
import sys
import threading
import time
from pathlib import Path

import extras
import ia
import idioma
from idioma import t
import tema

BASE = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).parent


def aviso(texto):
    ctypes.windll.user32.MessageBoxW(None, t(texto), "StreamHub", 0x40)


def figura():
    from PIL import Image
    return Image.open(Path(__file__).parent / "deck.ico").convert("RGBA").resize((64, 64))


def chamar_aberto(porta):
    import urllib.request
    endereco = f"http://127.0.0.1:{porta}"
    pedido = urllib.request.Request(endereco + "/mostrar", b"{}",
                                    {"Content-Type": "application/json", "Origin": endereco})
    ctypes.windll.user32.AllowSetForegroundWindow(-1)
    try:
        urllib.request.urlopen(pedido, timeout=3).close()
        return True
    except OSError:
        return False


def alternar_inicio(icone, _):
    try:
        extras.definir_inicio(not extras.inicia_com_windows(), extras.inicia_escondido())
    except (ValueError, OSError):
        aviso("Iniciar com o Windows só funciona no programa instalado.")
    icone.update_menu()


def remover():
    """Desinstala. Os perfis (pasta dados) ficam."""
    import os
    import subprocess
    import winreg

    if not getattr(sys, "frozen", False):
        return
    if ctypes.windll.user32.MessageBoxW(None, t("Remover o StreamHub deste computador?\nSeus perfis serão mantidos."),
                                        "StreamHub", 0x24) != 6:
        return
    import sensor
    try:
        sensor.desativar()  # pede administrador só se o leitor de temperatura foi ligado
    except OSError:
        pass
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Uninstall\StreamHub")
    except OSError:
        pass
    extras.definir_inicio(False)
    # espera este processo sair; depois apaga só o que o instalador colocou
    comando = ("Start-Sleep 3; foreach($p in 'Programs','Desktop'){Remove-Item -LiteralPath (Join-Path "
               "([Environment]::GetFolderPath($p)) 'StreamHub.lnk') -ErrorAction SilentlyContinue;"
               "Remove-Item -LiteralPath (Join-Path ([Environment]::GetFolderPath($p)) 'Stream Hub.lnk') "
               "-ErrorAction SilentlyContinue};"
               "foreach($i in 'StreamHub.exe','_internal','icones'){Remove-Item -LiteralPath (Join-Path $env:SH_DIR $i) "
               "-Recurse -Force -ErrorAction SilentlyContinue}")
    subprocess.Popen(["powershell", "-NoProfile", "-NonInteractive", "-Command", comando],
                     cwd=os.environ["TEMP"], env={**os.environ, "SH_DIR": str(BASE)}, creationflags=0x08000000)


def main():
    idioma.configurar(BASE / "dados")
    if "--remover" in sys.argv:
        return remover()
    (BASE / "dados").mkdir(exist_ok=True)
    if getattr(sys, "frozen", False):  # sem console: os registros vão para um arquivo
        sys.stdout = sys.stderr = open(BASE / "dados" / "streamhub.log", "w", encoding="utf-8", buffering=1)

    import pystray
    import webview

    import atualizacao
    import servidor

    if getattr(sys, "frozen", False):
        # os programas abertos pelas teclas herdariam a pasta de DLLs do StreamHub e prenderiam
        # arquivos dela (o Riot Client fazia isso e a atualização parava no meio)
        import ctypes
        ctypes.windll.kernel32.SetDllDirectoryW(None)

    try:
        http = servidor.iniciar()
    except OSError:  # já está aberto: traz a janela dele para a frente
        if "--bandeja" not in sys.argv and not chamar_aberto(servidor.PORTA):
            aviso("O StreamHub já está aberto (veja o ícone perto do relógio).")
        return
    threading.Thread(target=http.serve_forever, daemon=True).start()

    escondida = "--bandeja" in sys.argv
    saindo = threading.Event()
    visivel = threading.Event()
    if not escondida:
        visivel.set()
    janela = webview.create_window("StreamHub", f"http://127.0.0.1:{servidor.PORTA}/",
                                   width=1240, height=780, min_size=(820, 560), hidden=escondida, maximized=True,
                                   background_color=tema.fundo())

    def ao_fechar():
        if saindo.is_set():
            return True
        visivel.clear()
        janela.hide()  # o aparelho continua funcionando
        return False

    def abrir(*_):
        visivel.set()
        janela.show()
        janela.maximize()  # sempre abre ocupando a tela toda

    def sair(icone, _=None):
        saindo.set()
        icone.stop()
        ajudante.destroy()
        janela.destroy()

    janela.events.closing += ao_fechar
    servidor.mostrar = abrir

    def atualizar(instalador):
        import os
        import subprocess
        # sem isto o instalador herdaria a pasta temporária deste programa
        os.environ["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
        subprocess.Popen([str(instalador), "--atualizar"] + ([] if visivel.is_set() else ["--bandeja"]))
        sair(icone)  # o instalador precisa do programa fechado

    servidor.atualizar = atualizar

    # janelinha do assistente: fica escondida até uma tecla ou o botão chamar
    ajudante = webview.create_window("Assistente · StreamHub", f"http://127.0.0.1:{servidor.PORTA}/assistente",
                                     width=440, height=600, min_size=(340, 420), hidden=True, on_top=True,
                                     background_color=tema.fundo())

    def ao_fechar_ajudante():
        if saindo.is_set():
            return True
        ajudante.hide()
        return False

    def mostrar_ajudante():
        ajudante.show()
        ajudante.restore()

    ajudante.events.closing += ao_fechar_ajudante
    ia.mostrar = mostrar_ajudante

    def barras(escolha=None):
        """As barras de título das janelas acompanham o modo claro ou escuro do programa."""
        for alvo in (janela, ajudante):
            tema.barra_de_titulo(alvo, escolha)

    servidor.tema_mudou = barras
    for alvo in (janela, ajudante):
        alvo.events.shown += lambda *_: barras()
    icone = pystray.Icon("streamhub", figura(), "StreamHub", pystray.Menu(
        pystray.MenuItem(lambda _: t("Abrir"), abrir, default=True),
        pystray.MenuItem(lambda _: t("Assistente"), lambda *_: ia.chamar("abrir")),
        pystray.MenuItem(lambda _: t("Iniciar com o Windows"), alternar_inicio,
                         checked=lambda _: extras.inicia_com_windows()),
        pystray.MenuItem(lambda _: t("Sair"), sair)))
    icone.run_detached()

    def vigiar():
        """Procura versão nova ao abrir e de hora em hora; instala sozinho se estiver ligado."""
        tentativa = servidor.DADOS / "atualizacao.json"
        proxima, nova, avisada, abrindo = 0.0, "", "", True
        espera = 5
        while not saindo.wait(espera):
            espera = 15
            try:
                if time.time() >= proxima:
                    proxima = time.time() + 3600
                    nova = atualizacao.situacao()["nova"]
                if not nova:
                    abrindo = False
                    continue
                sozinho = servidor.app["estado"].get("autoatualizar", True) and getattr(sys, "frozen", False)
                # cada versão é tentada uma vez: se a instalação falhar, não fica em repetição
                ja_tentou = tentativa.is_file() and tentativa.read_text(encoding="utf-8") == nova
                if sozinho and not ja_tentou:
                    if abrindo or not visivel.is_set():  # nunca fecha o programa no meio de uma edição
                        instalador = atualizacao.baixar()
                        # só conta como tentativa depois de baixar: se a rede falhar, tenta de novo
                        tentativa.write_text(nova, encoding="utf-8")
                        atualizar(instalador)
                        return
                elif nova != avisada:
                    icone.notify(t(f"Versão {nova} disponível. Abra o StreamHub para atualizar."), "StreamHub")
                    avisada = nova
                abrindo = False
            except Exception as erro:  # a atualização nunca derruba o programa
                abrindo = False
                nova = ""  # tenta de novo na próxima hora, não a cada 15 segundos
                print(f"atualização: {erro}", flush=True)

    threading.Thread(target=vigiar, daemon=True).start()
    webview.start(private_mode=False, storage_path=str(BASE / "dados" / "janela"))
    icone.stop()


if __name__ == "__main__":
    main()
