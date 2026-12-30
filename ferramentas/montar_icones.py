"""Junta os pacotes de ícones baixados em um zip por pacote, com as licenças.

  python -I ferramentas/montar_icones.py <pasta dos SVG> <pasta dos @iconify-json>
"""
import json
import re
import sys
import zipfile
from pathlib import Path

DESTINO = Path(__file__).resolve().parent.parent / "app" / "icones"
NOME = re.compile(r"[a-z0-9_-]+")
# pacote -> (título, licença, pasta extraída, [(subpasta, padrão)])
SVGS = {
    "lucide": ("Lucide", "ISC", "lucide-static-", [("icons", "*.svg")]),
    "tabler": ("Tabler", "MIT", "tabler-icons-", [("icons/outline", "*.svg"), ("icons/filled", "*.svg")]),
    "phosphor": ("Phosphor", "MIT", "phosphor-icons-core-", [("assets/regular", "*.svg"), ("assets/fill", "*.svg")]),
    "material": ("Material Design", "Apache-2.0", "mdi-svg-", [("svg", "*.svg")]),
    "fluent": ("Fluent", "MIT", "fluentui-svg-icons-", [("icons", "*_24_regular.svg"), ("icons", "*_24_filled.svg")]),
    "marcas": ("Simple Icons (marcas)", "CC0-1.0", "simple-icons-", [("icons", "*.svg")]),
}
JA_INCLUIDOS = {"ph"}


def gravar(pacote, icones, legais):
    with zipfile.ZipFile(DESTINO / f"{pacote}.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for nome, texto in icones.items():
            z.writestr(f"{nome}.svg", texto)
        for nome, texto in legais.items():
            z.writestr(f"_{nome}", texto)


def main(pasta_svg, pasta_iconify):
    DESTINO.mkdir(exist_ok=True)
    indice, info = {}, {}

    def registrar(pacote, titulo, licenca, colorido, icones, legais):
        gravar(pacote, icones, legais)
        indice[pacote] = sorted(icones)
        info[pacote] = {"titulo": titulo, "licenca": licenca, "colorido": colorido, "total": len(icones)}
        print(f"{pacote}: {len(icones)}", flush=True)

    for pacote, (titulo, licenca, prefixo, fontes) in SVGS.items():
        raiz = next(p for p in Path(pasta_svg).iterdir() if p.is_dir() and p.name.startswith(prefixo)) / "package"
        icones = {}
        for subpasta, padrao in fontes:
            for arquivo in (raiz / subpasta).glob(padrao):
                sufixo = "-filled" if subpasta.endswith("filled") else ""
                nome = (arquivo.stem.replace("_24_", "_") + sufixo).lower()
                if NOME.fullmatch(nome) and not arquivo.is_symlink():
                    icones[nome] = arquivo.read_text(encoding="utf-8")
        legais = {n: (raiz / n).read_text(encoding="utf-8", errors="replace")
                  for n in ("LICENSE", "LICENSE.md", "DISCLAIMER.md", "package.json") if (raiz / n).is_file()}
        registrar(pacote, titulo, licenca, False, icones, legais)

    for raiz in sorted(Path(pasta_iconify).glob("iconify-json-*/package")):
        pacote = raiz.parent.name.removeprefix("iconify-json-").rsplit("-", 1)[0]
        if pacote in JA_INCLUIDOS:
            continue
        dados = json.loads((raiz / "icons.json").read_text(encoding="utf-8"))
        ficha = json.loads((raiz / "info.json").read_text(encoding="utf-8"))
        icones = {}
        for nome, i in dados["icons"].items():
            if not NOME.fullmatch(nome) or i.get("hidden"):
                continue
            x, y, w, h = (i.get(k, dados.get(k, p)) for k, p in (("left", 0), ("top", 0), ("width", 16), ("height", 16)))
            icones[nome] = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{x} {y} {w} {h}">{i["body"]}</svg>'
        legais = {"info.json": json.dumps(ficha, indent=1, ensure_ascii=False)}
        registrar(pacote, ficha["name"], ficha["license"].get("spdx", "?"), bool(ficha.get("palette")), icones, legais)

    (DESTINO / "indice.json").write_text(json.dumps({"info": info, "icones": indice}), encoding="utf-8")
    linhas = [f"- {i['titulo']}: {i['licenca']}" for i in info.values()]
    (DESTINO / "CREDITOS.md").write_text(
        "# Créditos dos ícones\n\nLicenças e autores de cada pacote estão dentro do respectivo zip.\n"
        "Logotipos continuam sendo marcas registradas dos donos.\n\n" + "\n".join(linhas) + "\n", encoding="utf-8")
    print("total:", sum(i["total"] for i in info.values()))


if __name__ == "__main__":
    main(*sys.argv[1:3])
