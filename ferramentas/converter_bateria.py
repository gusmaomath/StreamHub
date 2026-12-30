"""Troca as teclas do plugin de bateria pela leitura direta do G HUB."""
import sys as _sys
from pathlib import Path as _Path

_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent / "app"))
import json
import shutil
import sys
from pathlib import Path

import logi


def main(pasta):
    arquivo = Path(pasta) / "perfil.json"
    estado = json.loads(arquivo.read_text(encoding="utf-8"))
    nomes = {a["tipo"]: a["nome"] for a in logi.consultar() if a["bateria"] is not None}
    fone, mouse = nomes.get("headset", ""), nomes.get("mouse", "")

    def tecla(valor):
        return {"type": "logi.bat", "title": "", "icon": "bat", "color": "#000000",
                "value": valor, "name": "Bateria Logitech"}

    def andar(teclas):
        trocadas = 0
        for i, t in enumerate(teclas):
            if not t:
                continue
            if "keys" in t:
                andar(t["keys"])
            elif t.get("uuid") == "com.mirabox.streamdock.battery.action1":
                teclas[i] = tecla(mouse if "mouse" in str(t.get("settings", {}).get("select", "")) else fone)
                trocadas += 1
        livre = next((i for i, t in enumerate(teclas) if not t), None)
        usados = {t["value"] for t in teclas if t and t.get("type") == "logi.bat"}
        if trocadas and mouse and mouse not in usados and livre is not None:
            teclas[livre] = tecla(mouse)

    shutil.copyfile(arquivo, arquivo.with_name("perfil.antes-da-bateria.json"))
    for p in estado["perfis"].values():
        andar(p["keys"])
    arquivo.write_text(json.dumps(estado, ensure_ascii=False), encoding="utf-8")
    print("teclas de bateria prontas")


if __name__ == "__main__":
    main(sys.argv[1])
