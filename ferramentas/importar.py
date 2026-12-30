"""Importa uma CÓPIA do perfil do fifine Control Deck. O original só é lido.

  python importar.py               importa se ainda não houver perfil salvo
  python importar.py --substituir  troca o perfil salvo (guarda o anterior)
"""
import json
import os
import shutil
import sys
import uuid
from pathlib import Path

AQUI = Path(__file__).parent
DADOS = AQUI.parent / "app" / "dados"
PERFIS = Path(os.environ["APPDATA"]) / "HotSpot" / "StreamDock" / "profiles"
MIDIA = {"playpause": "sp.play", "next": "sp.next", "previous": "sp.prev"}


def ler(caminho):
    return json.loads(Path(caminho).read_text(encoding="utf-8-sig"))


def copiar_imagem(origem):
    origem = Path(origem)
    if not origem.is_file() or origem.suffix.lower() not in (".png", ".jpg", ".jpeg"):
        return ""
    nome = uuid.uuid5(uuid.NAMESPACE_URL, str(origem)).hex + origem.suffix.lower()
    shutil.copyfile(origem, DADOS / "imagens" / nome)
    return nome


def atalho(settings):
    partes = []
    for h in settings.get("Hotkeys", []):
        vk = h.get("VKeyCode", -1)
        if vk <= 0:
            continue
        mods = [n for n, c in (("Ctrl", "KeyCtrl"), ("Shift", "KeyShift"),
                               ("Alt", "KeyOption"), ("Win", "KeyCmd")) if h.get(c)]
        if 0x30 <= vk <= 0x5A:
            tecla = chr(vk)
        elif 0x70 <= vk <= 0x87:
            tecla = f"F{vk - 0x6F}"
        else:
            tecla = f"VK{vk}"
        partes.append("+".join(mods + [tecla]))
    return ", ".join(partes)


NOMES = {"voicechannel": "Canal de voz do Discord", "mute": "Silenciar no Discord",
         "deaf": "Ensurdecer no Discord"}


def nome_legivel(tipo, original):
    fim = tipo.rsplit(".", 1)[-1]
    if ".discord." in tipo:
        return NOMES.get(fim, "Discord")
    if ".spotify." in tipo:
        return "Spotify: " + fim
    return original


def converter(manifesto, raiz, visitados):
    dados = ler(manifesto)
    teclas = [None] * 15
    for pos, acao in dados.get("Actions", {}).items():
        col, linha = map(int, pos.split(","))
        estados = acao.get("States") or [{}]
        estado = estados[min(acao.get("State", 0), len(estados) - 1)]
        tipo = acao.get("UUID", "")
        fim = tipo.rsplit(".", 1)[-1]
        ajustes = acao.get("Settings") or {}
        imagem = estado.get("Image") or ""
        tecla = {"type": "pendente", "title": estado.get("Title") or "", "icon": "star",
                 "color": "#000000", "value": "", "name": nome_legivel(tipo, acao.get("Name") or fim),
                 "image": copiar_imagem(manifesto.parent / "Images" / imagem) if imagem else ""}
        if fim == "openApps":
            apps = ajustes.get("applications") or []
            i = int(ajustes.get("appId", -1))
            if 0 <= i < len(apps):
                app = apps[i]
                tecla.update(type="open", icon="app", name=app.get("name", ""),
                             value="shell:AppsFolder\\" + app["path"])
                tecla["image"] = tecla["image"] or copiar_imagem(app.get("image", ""))
        elif fim == "hotkey":
            tecla.update(type="hotkey", icon="keyboard", value=atalho(ajustes))
        elif fim == "openchild":
            tecla["name"] = "Pasta"
            filho = Path(ajustes.get("ProfileUUID", "")).name
            alvo = raiz / "profiles" / filho / "manifest.json"
            if filho and filho not in visitados and alvo.is_file():
                tecla.update(type="folder", icon="folder",
                             keys=converter(alvo, raiz, visitados | {filho}))
        elif fim == "backtoparent":
            tecla.update(type="back", icon="back")
        elif fim in ("cpu", "memory") and ".stream." in tipo:
            tecla.update(type="mon.cpu" if fim == "cpu" else "mon.ram", icon="cpu", image="")
        elif ".dateTime." in tipo:
            tecla.update(type="clock", icon="clock", image="")
        elif ".spotify." in tipo and fim in MIDIA:
            tecla.update(type=MIDIA[fim], icon={"playpause": "play", "next": "next", "previous": "prev"}[fim])
        if 0 <= col < 5 and 0 <= linha < 3:
            teclas[linha * 5 + col] = tecla
    return teclas


def perfil_em_uso():
    """O perfil raiz do D6 com mais teclas."""
    candidatos = []
    for m in PERFIS.glob("*.sdProfile/manifest.json"):
        dados = ler(m)
        if dados.get("DeviceUUID") == "D6":
            candidatos.append((len(dados.get("Actions", {})), m))
    if not candidatos:
        raise SystemExit("Nenhum perfil do D6 encontrado.")
    return max(candidatos)[1]


def resumo(teclas, conta):
    for t in teclas:
        if t:
            conta[t["type"]] = conta.get(t["type"], 0) + 1
            resumo(t.get("keys", []), conta)
    return conta


def main():
    destino = DADOS / "perfil.json"
    if destino.exists() and "--substituir" not in sys.argv:
        raise SystemExit("Já existe um perfil salvo. Use --substituir para trocar.")
    (DADOS / "imagens").mkdir(parents=True, exist_ok=True)
    origem = perfil_em_uso()
    teclas = converter(origem, origem.parent, set())
    if destino.exists():
        shutil.copyfile(destino, DADOS / "perfil.anterior.json")
    estado = {"brilho": 100, "perfis": {"p": {"nome": "Meu perfil", "keys": teclas},
                                        "s": {"nome": "Novo perfil", "keys": [None] * 15}}}
    destino.write_text(json.dumps(estado, ensure_ascii=False, indent=1), encoding="utf-8")
    print("importado:", resumo(teclas, {}))


if __name__ == "__main__":
    main()
