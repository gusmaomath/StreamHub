"""Transforma as teclas 'pendente' de um perfil salvo em teclas de plugin.

  python migrar.py <pasta dados>
Só muda essas teclas; o que você editou fica como está.
"""
import sys as _sys
from pathlib import Path as _Path

_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent / "app"))
import json
import shutil
import sys
import uuid
from pathlib import Path

import importar
import plugins


def originais():
    """nome da imagem importada -> (uuid da ação, ajustes)."""
    achados = {}
    raiz = importar.perfil_em_uso().parent
    for manifesto in [raiz / "manifest.json", *raiz.glob("profiles/*/manifest.json")]:
        for acao in importar.ler(manifesto).get("Actions", {}).values():
            estados = acao.get("States") or [{}]
            imagem = estados[min(acao.get("State", 0), len(estados) - 1)].get("Image")
            # teclas que mudam sozinhas não têm imagem: casam pelo nome da ação
            achados.setdefault("nome:" + (acao.get("Name") or ""), (acao["UUID"], acao.get("Settings") or {}))
            if imagem:
                origem = manifesto.parent / "Images" / imagem
                nome = uuid.uuid5(uuid.NAMESPACE_URL, str(origem)).hex + origem.suffix.lower()
                achados[nome] = (acao["UUID"], acao.get("Settings") or {})
    return achados


def main(pasta):
    arquivo = Path(pasta) / "perfil.json"
    estado = json.loads(arquivo.read_text(encoding="utf-8"))
    antigos, catalogo, conta = originais(), plugins.catalogo(), [0, 0]

    def andar(teclas):
        for t in teclas:
            if not t:
                continue
            andar(t.get("keys", []))
            if t["type"] != "pendente":
                continue
            chave = t.get("image") or "nome:" + t.get("name", "")
            acao, ajustes = antigos.get(chave, ("", {}))
            if acao in catalogo:
                t.update(type="plugin", uuid=acao, settings=ajustes, ctx=uuid.uuid4().hex.upper(),
                         name=catalogo[acao]["nome"] or t["name"])
                conta[0] += 1
            else:
                conta[1] += 1

    for p in estado["perfis"].values():
        andar(p["keys"])
    shutil.copyfile(arquivo, arquivo.with_name("perfil.antes-dos-plugins.json"))
    arquivo.write_text(json.dumps(estado, ensure_ascii=False), encoding="utf-8")
    print(f"ligadas a plugins: {conta[0]} | sem plugin correspondente: {conta[1]}")


if __name__ == "__main__":
    main(sys.argv[1])
