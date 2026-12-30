"""Instalador do Stream Hub (um .exe só, sem pedir administrador).

Leva o programa dentro de `app.zip`. Com STREAMHUB_DESTINO definido instala ali,
sem criar atalhos nem registro (usado nos testes).
"""
import ctypes
import json
import os
import subprocess
import sys
import threading
import time
import tkinter as tk
import zipfile
from datetime import datetime
from pathlib import Path
from tkinter import messagebox, ttk

NOME = "Stream Hub"
TESTE = os.environ.get("STREAMHUB_DESTINO")
DESTINO = Path(TESTE or Path(os.environ["LOCALAPPDATA"]) / "Programs" / NOME)
PACOTE = Path(getattr(sys, "_MEIPASS", Path(__file__).parent)) / "app.zip"
SEM_JANELA = 0x08000000


def aberto():
    saida = subprocess.run(["tasklist", "/FI", "IMAGENAME eq StreamHub.exe", "/NH"],
                           capture_output=True, creationflags=SEM_JANELA).stdout
    return b"StreamHub.exe" in saida


def atalho(pasta_especial, exe):
    """Cria o atalho; os caminhos vão por variáveis, sem montar texto de comando."""
    comando = ("$p=Join-Path ([Environment]::GetFolderPath($env:SH_PASTA)) 'Stream Hub.lnk';"
               "$a=(New-Object -ComObject WScript.Shell).CreateShortcut($p);"
               "$a.TargetPath=$env:SH_EXE;$a.WorkingDirectory=Split-Path $env:SH_EXE;$a.Save()")
    subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", comando], check=True,
                   env={**os.environ, "SH_PASTA": pasta_especial, "SH_EXE": str(exe)}, creationflags=SEM_JANELA)


def versao():
    try:
        return json.loads(recurso("versao.json").read_text(encoding="utf-8"))["versao"]
    except (OSError, ValueError, KeyError):
        return "1.0.0"


def registrar(exe, iniciar):
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER,
                          r"Software\Microsoft\Windows\CurrentVersion\Uninstall\StreamHub") as k:
        for nome, valor in (("DisplayName", NOME), ("DisplayIcon", str(exe)), ("DisplayVersion", versao()),
                            ("InstallLocation", str(DESTINO)), ("UninstallString", f'"{exe}" --remover')):
            winreg.SetValueEx(k, nome, 0, winreg.REG_SZ, valor)
    if iniciar:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run",
                            0, winreg.KEY_SET_VALUE) as k:
            winreg.SetValueEx(k, NOME, 0, winreg.REG_SZ, f'"{exe}" --bandeja')


def extrair(z, item):
    try:
        z.extract(item, DESTINO)
    except PermissionError:
        # outro programa está usando o arquivo (uma DLL): o Windows não deixa regravar, mas deixa renomear
        alvo = DESTINO / item.filename
        alvo.rename(alvo.with_name(f"{alvo.name}.{time.time_ns()}.antigo"))
        z.extract(item, DESTINO)


def instalar(area, iniciar, progresso, atalhos=True):
    """Os perfis (pasta `dados`) de uma instalação anterior são mantidos."""
    DESTINO.mkdir(parents=True, exist_ok=True)
    for sobra in DESTINO.rglob("*.antigo"):  # o que estava em uso numa atualização anterior
        try:
            sobra.unlink()
        except OSError:
            pass
    with zipfile.ZipFile(PACOTE) as z:
        itens = z.infolist()
        for n, item in enumerate(itens, 1):
            extrair(z, item)
            progresso(100 * n / len(itens))
    exe = DESTINO / "StreamHub.exe"
    if not TESTE and not atalhos:  # atualização: os atalhos e a inicialização ficam como estão
        anotar_versao()
    elif not TESTE:
        atalho("Programs", exe)
        if area:
            atalho("Desktop", exe)
        registrar(exe, iniciar)
    return exe


def anotar_versao():
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER,
                          r"Software\Microsoft\Windows\CurrentVersion\Uninstall\StreamHub") as k:
        winreg.SetValueEx(k, "DisplayVersion", 0, winreg.REG_SZ, versao())


def abrir_programa(exe, bandeja):
    os.environ["PYINSTALLER_RESET_ENVIRONMENT"] = "1"  # o programa não usa a pasta temporária daqui
    subprocess.Popen([str(exe)] + (["--bandeja"] if bandeja else []), cwd=str(exe.parent))


def e_atualizacao():
    """Pedida pelo programa. Versões até a 1.0.4 não mandam a opção, mas baixam para uma pasta streamhub-*."""
    return "--atualizar" in sys.argv or (Path(sys.executable).parent.name.startswith("streamhub-")
                                         and (DESTINO / "StreamHub.exe").is_file())


def atualizar(bandeja):
    """Sem perguntas: espera o programa fechar, troca os arquivos e abre de novo."""
    janela = tk.Tk()
    s = janela.winfo_fpixels("1i") / 96
    largura, altura = round(360 * s), round(110 * s)
    janela.title(f"Atualizando o {NOME}")
    janela.resizable(False, False)
    janela.geometry(f"{largura}x{altura}+{(janela.winfo_screenwidth() - largura) // 2}"
                    f"+{(janela.winfo_screenheight() - altura) // 3}")
    janela.configure(bg=FUNDO)
    janela.protocol("WM_DELETE_WINDOW", lambda: None)
    try:
        janela.iconbitmap(default=str(recurso("deck.ico")))
    except tk.TclError:
        pass
    tk.Label(janela, text=f"Atualizando para a versão {versao()}…", bg=FUNDO, fg=TEXTO,
             font=("Segoe UI", 10)).pack(pady=(round(24 * s), round(10 * s)))
    barra = ttk.Progressbar(janela, maximum=100, length=round(300 * s))
    barra.pack()
    estado = {"valor": 0, "fim": False, "erro": None}

    def trabalhar():
        try:
            limite = time.time() + 40
            while not TESTE and aberto():
                if time.time() > limite:
                    raise OSError("o Stream Hub não fechou")
                time.sleep(0.5)
            instalar(False, False, lambda v: estado.update(valor=v), atalhos=False)
        except (OSError, zipfile.BadZipFile) as erro:
            estado["erro"] = erro
        estado["fim"] = True

    def acompanhar():
        barra["value"] = estado["valor"]
        if not estado["fim"]:
            return janela.after(100, acompanhar)
        if estado["erro"]:
            janela.withdraw()
            messagebox.showerror(NOME, f"Não consegui atualizar:\n{estado['erro']}")
        exe = DESTINO / "StreamHub.exe"
        if not TESTE and exe.is_file() and not aberto():
            abrir_programa(exe, bandeja)
        janela.destroy()

    threading.Thread(target=trabalhar, daemon=True).start()
    acompanhar()
    janela.mainloop()


def recurso(nome, outro=None):
    """Arquivo embutido no instalador; rodando do código, procura ao lado dele."""
    pasta = getattr(sys, "_MEIPASS", None)
    return Path(pasta) / nome if pasta else Path(__file__).parent / (outro or nome)


FUNDO, LATERAL, TEXTO, APAGADO, DESTAQUE = "#ffffff", "#11141b", "#1b1f29", "#667085", "#4f6ef7"
PASSOS = ("Boas-vindas", "Termos de uso", "Opções", "Instalação", "Concluído")


class Assistente:
    def __init__(self, janela):
        self.janela = janela
        self.s = janela.winfo_fpixels("1i") / 96
        px = self.px = lambda v: round(v * self.s)
        janela.title(f"Instalação do {NOME}")
        janela.resizable(False, False)
        largura, altura = px(700), px(470)
        x = (janela.winfo_screenwidth() - largura) // 2
        y = (janela.winfo_screenheight() - altura) // 3
        janela.geometry(f"{largura}x{altura}+{x}+{y}")
        janela.configure(bg=FUNDO)
        try:
            janela.iconbitmap(default=str(recurso("deck.ico")))
        except tk.TclError:
            pass

        estilo = ttk.Style(janela)
        estilo.configure("TButton", font=("Segoe UI", 9), padding=(px(10), px(4)))
        estilo.configure("TCheckbutton", background=FUNDO, font=("Segoe UI", 10))
        estilo.configure("Horizontal.TProgressbar", thickness=px(14))

        self.aceito = tk.BooleanVar(value=False)
        self.area = tk.BooleanVar(value=True)
        self.iniciar = tk.BooleanVar(value=False)
        self.abrir = tk.BooleanVar(value=True)
        self.passo, self.exe, self.instalando = 0, None, False

        self.lateral = tk.Canvas(janela, width=px(200), bg=LATERAL, highlightthickness=0)
        self.lateral.pack(side="left", fill="y")
        direita = tk.Frame(janela, bg=FUNDO)
        direita.pack(side="left", fill="both", expand=True)
        rodape = tk.Frame(direita, bg="#f3f4f7", padx=px(20), pady=px(12))
        rodape.pack(side="bottom", fill="x")
        self.cancelar = ttk.Button(rodape, text="Cancelar", command=self.fechar)
        self.cancelar.pack(side="left")
        self.avancar = ttk.Button(rodape, command=self.seguir)
        self.avancar.pack(side="right")
        self.voltar = ttk.Button(rodape, text="Voltar", command=lambda: self.mostrar(self.passo - 1))
        self.voltar.pack(side="right", padx=px(8))
        self.corpo = tk.Frame(direita, bg=FUNDO, padx=px(28), pady=px(24))
        self.corpo.pack(fill="both", expand=True)
        janela.protocol("WM_DELETE_WINDOW", self.fechar)
        self.mostrar(0)

    # ---------- peças ----------

    def desenhar_lateral(self):
        c, px = self.lateral, self.px
        c.delete("all")
        for linha in range(2):
            for col in range(3):
                x, y = px(24 + col * 17), px(28 + linha * 17)
                c.create_rectangle(x, y, x + px(13), y + px(13), fill=DESTAQUE, outline="")
        c.create_text(px(22), px(80), text=NOME, anchor="w", fill="#ffffff", font=("Segoe UI Semibold", 15))
        for n, nome in enumerate(PASSOS):
            y, atual, feito = px(132 + n * 38), n == self.passo, n < self.passo
            c.create_oval(px(22), y - px(11), px(44), y + px(11), outline="" if atual or feito else "#3a4152",
                          fill=DESTAQUE if atual else "#2b3550" if feito else LATERAL)
            c.create_text(px(33), y, text="✓" if feito else str(n + 1), fill="#ffffff" if atual or feito else "#7b8396",
                          font=("Segoe UI Semibold", 9))
            c.create_text(px(54), y, text=nome, anchor="w", fill="#ffffff" if atual else "#8d95a8",
                          font=("Segoe UI Semibold" if atual else "Segoe UI", 10))
        c.create_text(px(22), px(445), text=f"Versão {versao()}", anchor="w", fill="#5b6377", font=("Segoe UI", 8))

    def rotulo(self, texto, tamanho=10, cor=TEXTO, negrito=False, antes=0, depois=8):
        r = tk.Label(self.corpo, text=texto, bg=FUNDO, fg=cor, justify="left", anchor="w",
                     wraplength=self.px(440), font=("Segoe UI Semibold" if negrito else "Segoe UI", tamanho))
        r.pack(fill="x", pady=(self.px(antes), self.px(depois)))
        return r

    def caixa_de_texto(self, pai, texto, linhas):
        quadro = tk.Frame(pai, bg="#d5d9e2", padx=1, pady=1)
        barra = ttk.Scrollbar(quadro)
        barra.pack(side="right", fill="y")
        t = tk.Text(quadro, wrap="word", height=linhas, width=10, relief="flat", bg="#fafbfc", fg=TEXTO,
                    font=("Segoe UI", 9), padx=self.px(10), pady=self.px(8), yscrollcommand=barra.set)
        t.insert("1.0", texto)
        t.config(state="disabled")
        t.pack(side="left", fill="both", expand=True)
        barra.config(command=t.yview)
        return quadro

    def licencas(self):
        topo = tk.Toplevel(self.janela)
        topo.title("Licenças dos ícones")
        topo.geometry(f"{self.px(460)}x{self.px(420)}")
        try:
            texto = recurso("CREDITOS.md", "icones/CREDITOS.md").read_text(encoding="utf-8")
        except OSError:
            texto = "Veja o arquivo CREDITOS.md na pasta icones do programa."
        self.caixa_de_texto(topo, texto.replace("# ", ""), 20).pack(fill="both", expand=True, padx=8, pady=8)
        topo.transient(self.janela)
        topo.grab_set()

    # ---------- telas ----------

    def mostrar(self, passo):
        self.passo = passo
        self.desenhar_lateral()
        for filho in self.corpo.winfo_children():
            filho.destroy()
        self.voltar.config(state="normal" if passo in (1, 2) else "disabled")
        self.cancelar.config(state="disabled" if passo >= 3 else "normal")
        self.avancar.config(text=("Avançar", "Avançar", "Instalar", "Instalando…", "Concluir")[passo],
                            state="disabled" if passo == 3 or (passo == 1 and not self.aceito.get()) else "normal")
        (self.boas_vindas, self.termos, self.opcoes, self.progresso, self.fim)[passo]()

    def boas_vindas(self):
        self.rotulo(f"Bem-vindo ao {NOME}", 18, negrito=True, depois=12)
        self.rotulo("Este assistente vai instalar o programa que controla o seu aparelho de teclas.", depois=14)
        for item in ("Teclas personalizáveis, com milhares de ícones", "Som, Spotify, jogos e cotações",
                     "Assistente de IA com a sua própria chave"):
            self.rotulo("•  " + item, depois=4)
        self.rotulo("A instalação é feita só para o seu usuário e não pede senha de administrador.", 9, APAGADO,
                    antes=18)
        self.rotulo("Clique em Avançar para continuar.", 9, APAGADO)

    def termos(self):
        self.rotulo("Termos de uso", 15, negrito=True, depois=4)
        self.rotulo("Leia e aceite para continuar.", 9, APAGADO, depois=8)
        try:
            texto = recurso("termos.txt").read_text(encoding="utf-8")
        except OSError:
            texto = ""
        self.caixa_de_texto(self.corpo, texto, 13).pack(fill="x")
        link = self.rotulo("Ver licenças dos ícones", 9, DESTAQUE, antes=6, depois=4)
        link.config(cursor="hand2")
        link.bind("<Button-1>", lambda _: self.licencas())
        ttk.Checkbutton(self.corpo, text="Li e aceito os termos de uso", variable=self.aceito,
                        command=lambda: self.avancar.config(state="normal" if self.aceito.get() else "disabled")
                        ).pack(anchor="w")

    def opcoes(self):
        self.rotulo("Opções de instalação", 15, negrito=True, depois=14)
        self.rotulo("Pasta de instalação", 9, APAGADO, depois=2)
        self.rotulo(str(DESTINO), 9, depois=18)
        for texto, variavel in (("Criar atalho na área de trabalho", self.area),
                                ("Iniciar junto com o Windows", self.iniciar)):
            ttk.Checkbutton(self.corpo, text=texto, variable=variavel).pack(anchor="w", pady=self.px(4))
        self.rotulo("O atalho no menu Iniciar é sempre criado. Perfis de uma instalação anterior são mantidos.",
                    9, APAGADO, antes=18)

    def progresso(self):
        self.rotulo("Instalando", 15, negrito=True, depois=14)
        self.situacao = self.rotulo("Copiando arquivos…", depois=10)
        self.barra = ttk.Progressbar(self.corpo, maximum=100)
        self.barra.pack(fill="x")

    def fim(self):
        self.rotulo("Instalação concluída", 18, negrito=True, depois=12)
        self.rotulo(f"O {NOME} está pronto para usar.", depois=12)
        self.rotulo("Já usava o programa em outra pasta? Abra Ajustes e escolha a sua cópia em "
                    "Restaurar uma cópia.", 9, APAGADO, depois=18)
        ttk.Checkbutton(self.corpo, text=f"Abrir o {NOME} agora", variable=self.abrir).pack(anchor="w")

    # ---------- ações ----------

    def seguir(self):
        if self.passo == 2:
            return self.comecar()
        if self.passo == 4:
            if self.abrir.get() and self.exe:
                os.startfile(self.exe)
            return self.janela.destroy()
        self.mostrar(self.passo + 1)

    def comecar(self):
        if not TESTE and aberto():
            return messagebox.showwarning(NOME, "Feche o Stream Hub (ícone perto do relógio → Sair) e tente de novo.")
        self.mostrar(3)
        self.instalando = True
        estado = {"valor": 0, "fim": None}
        escolhas = self.area.get(), self.iniciar.get()

        def trabalhar():
            try:
                exe = instalar(*escolhas, lambda v: estado.update(valor=v))
                (DESTINO / "aceite.txt").write_text(
                    f"Termos de uso 1.0 aceitos em {datetime.now():%d/%m/%Y %H:%M}\n", encoding="utf-8")
                estado["fim"] = exe, None
            except (OSError, zipfile.BadZipFile, subprocess.SubprocessError) as erro:
                estado["fim"] = None, erro

        def acompanhar():
            self.barra["value"] = estado["valor"]
            if estado["valor"] >= 100:
                self.situacao.config(text="Criando atalhos…")
            if estado["fim"] is None:
                return self.janela.after(100, acompanhar)
            self.instalando = False
            exe, erro = estado["fim"]
            if erro:
                messagebox.showerror(NOME, f"Não consegui instalar:\n{erro}")
                return self.mostrar(2)
            self.exe = exe
            self.mostrar(4)

        threading.Thread(target=trabalhar, daemon=True).start()
        acompanhar()

    def fechar(self):
        if self.instalando:
            return
        if self.passo == 4 or messagebox.askyesno(NOME, "Cancelar a instalação?"):
            self.janela.destroy()


def main():
    if "--silencioso" in sys.argv:
        instalar(False, False, lambda _: None)
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)  # texto nítido em telas com escala
    except (AttributeError, OSError):
        pass
    if e_atualizacao():
        return atualizar("--bandeja" in sys.argv)
    janela = tk.Tk()
    Assistente(janela)
    janela.mainloop()


if __name__ == "__main__":
    main()
