"""Gera pacotes coloridos a partir do Simple Icons (CC0) já baixado.

  python -I ferramentas/montar_jogos.py <pasta 'package' do simple-icons>

jogos: logotipos de jogos e do que se usa junto, em quatro estilos.
marcas-cores: todas as marcas num bloco com a cor oficial.
"""
import json
import re
import sys
import zipfile
from pathlib import Path

DESTINO = Path(__file__).resolve().parent.parent / "app" / "icones"
JOGOS = """discord valorant leagueoflegends riotgames steam steamdeck epicgames fortnite counterstrike dota2
roblox battledotnet ea ubisoft rockstargames gogdotcom playstation playstation5 playstation4 twitch obsstudio
youtube youtubegaming spotify kick nvidia amd razer logitech logitechg corsair steelseries msi asus
republicofgamers alienware intel unity unrealengine godotengine itchdotio humblebundle faceit teamspeak
streamlabs elgato whatsapp telegram instagram tiktok x netflix primevideo crunchyroll""".split()


def marca(svg):
    """Só o desenho (o `d` do path) do ícone 24x24."""
    return "".join(re.findall(r'<path[^>]*\sd="([^"]+)"', svg))


def mistura(cor, alvo, quanto):
    return "".join(f"{round(int(cor[i:i+2], 16) * (1 - quanto) + alvo * quanto):02x}" for i in (0, 2, 4))


def luz(cor):
    r, g, b = (int(cor[i:i+2], 16) for i in (0, 2, 4))
    return 0.299 * r + 0.587 * g + 0.114 * b


def svg(corpo):
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 96 96">{corpo}</svg>'


def estilos(d, hexa):
    viva = mistura(hexa, 255, .55) if luz(hexa) < 70 else hexa  # marcas pretas sumiriam no escuro
    frente = "111318" if luz(hexa) > 170 else "ffffff"
    desenho = lambda extra: f'<path transform="translate(20 20) scale(2.333)" d="{d}" {extra}/>'
    degrade = lambda a, b: (f'<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop stop-color="#{a}"/>'
                            f'<stop offset="1" stop-color="#{b}"/></linearGradient></defs>')
    bloco = 'x="2" y="2" width="92" height="92" rx="22"'
    return {
        "cor": svg(degrade(mistura(hexa, 255, .18), mistura(hexa, 0, .35))
                   + f'<rect {bloco} fill="url(#g)"/>' + desenho(f'fill="#{frente}"')),
        "escuro": svg(degrade("23262f", "0b0c10") + f'<rect {bloco} fill="url(#g)"/>' + desenho(f'fill="#{viva}"')),
        "neon": svg(f'<rect {bloco} fill="#07080c" stroke="#{viva}" stroke-width="3"/>'
                    + desenho(f'fill="none" stroke="#{viva}" stroke-width="1.6" stroke-opacity=".3"')
                    + desenho(f'fill="#{viva}"')),
        "solto": svg(f'<path transform="translate(8 8) scale(3.333)" d="{d}" fill="#{viva}"/>'),
    }


def main(pacote):
    raiz = Path(pacote)
    dados = json.loads((raiz / "data" / "simple-icons.json").read_text(encoding="utf-8"))
    cores = {i["slug"]: i["hex"] for i in (dados if isinstance(dados, list) else dados["icons"]) if "slug" in i}
    jogos, todas = {}, {}
    for arquivo in (raiz / "icons").glob("*.svg"):
        nome = arquivo.stem
        if nome not in cores or not re.fullmatch(r"[a-z0-9_-]+", nome) or arquivo.is_symlink():
            continue
        prontos = estilos(marca(arquivo.read_text(encoding="utf-8")), cores[nome])
        todas[nome] = prontos["cor"]
        if nome in JOGOS:
            jogos.update({f"{nome}-{estilo}": texto for estilo, texto in prontos.items()})
    indice = json.loads((DESTINO / "indice.json").read_text(encoding="utf-8"))
    for pasta, titulo, icones in (("jogos", "Jogos e apps (estilizados)", jogos),
                                  ("marcas-cores", "Marcas coloridas", todas)):
        with zipfile.ZipFile(DESTINO / f"{pasta}.zip", "w", zipfile.ZIP_DEFLATED) as z:
            for nome, texto in icones.items():
                z.writestr(f"{nome}.svg", texto)
        indice["icones"][pasta] = sorted(icones)
        indice["info"][pasta] = {"titulo": titulo, "licenca": "CC0-1.0 (marcas dos donos)",
                                 "colorido": True, "total": len(icones)}
        print(pasta, len(icones))
    print("sem logotipo:", [j for j in JOGOS if j not in todas])
    (DESTINO / "indice.json").write_text(json.dumps(indice), encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1])
