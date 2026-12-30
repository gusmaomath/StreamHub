"""Exportar e importar um perfil ou uma pasta de teclas, para passar a outra pessoa."""
import io
import json
import re
import time
import uuid
import zipfile

import biblioteca

CAMPOS = ("type", "title", "icon", "color", "value", "name", "image", "formato", "cor2", "borda",
          "titPos", "titCor", "titTam", "icoTam", "iconColor", "volume", "keys")
# ações que mexem no computador: quem importa vê a lista antes
SENSIVEIS = {"open": "abre o programa", "path": "abre o arquivo ou pasta", "url": "abre o site",
             "hotkey": "envia o atalho", "text": "digita", "multi": "faz em sequência", "som": "toca o arquivo",
             "sp.link": "abre", "dc.canal": "abre", "jogo": "abre o jogo", "clipe": "envia o atalho",
             "claude.abrir": "abre", "claude.perguntar": "pede à IA",
             "macro": "repete sozinha as teclas"}
TAMANHO = 4_000_000


def limpar(tecla, imagens):
    """Só os campos conhecidos. Plugins ficam de fora (são programas de terceiros e guardam logins)."""
    if not isinstance(tecla, dict) or tecla.get("type") == "plugin":
        return None
    nova = {c: tecla[c] for c in CAMPOS if c in tecla and c != "keys"}
    if not re.fullmatch(r"[a-z0-9._]{0,30}", str(nova.get("type", "?"))):
        return None
    if not re.fullmatch(r"[A-Za-z0-9:._-]{0,80}", str(nova.get("icon", ""))):
        nova["icon"] = "star"
    if nova.get("image"):
        imagens.add(nova["image"])
    if isinstance(tecla.get("keys"), list):
        nova["keys"] = [limpar(t, imagens) for t in tecla["keys"][:36]]
    return nova


def acoes(teclas):
    """O que as teclas sensíveis fazem, em frases curtas."""
    frases = []
    for t in teclas:
        if not t:
            continue
        verbo = SENSIVEIS.get(t.get("type"))
        if verbo or (str(t.get("type", "")).startswith("dc.") and t.get("value")):
            alvo = str(t.get("value", ""))
            if alvo.startswith("lib:"):
                alvo = "que veio no arquivo"
            elif t.get("type") == "macro":  # mostra o que seria digitado
                alvo = " ".join(re.sub(r"^\+(Key|Digit)?", "", p) for p in alvo.rpartition("|")[2].split() if p[:1] == "+")
            frases.append(f"{t.get('title') or t.get('name') or t['type']}: {verbo or 'envia o atalho'} {alvo[:200]}".strip())
        frases += acoes(t.get("keys") or [])
    return frases


def _usados(teclas):
    """(tipo, arquivo) dos ícones e sons da biblioteca que as teclas usam."""
    for t in teclas:
        if not t:
            continue
        if str(t.get("icon", "")).startswith("meu:"):
            yield "icone", f"{t['icon'][4:]}.png"
        if t.get("type") == "som" and str(t.get("value", "")).startswith("lib:"):
            yield "som", t["value"][4:]
        yield from _usados(t.get("keys") or [])


def exportar(pasta, dados, tipo, nome, teclas, tecla_pasta=None):
    imagens = set()
    limpas = [limpar(t, imagens) for t in teclas]
    conteudo = {"tipo": tipo, "nome": nome[:60], "keys": limpas}
    if tecla_pasta:
        conteudo["tecla"] = limpar({**tecla_pasta, "keys": None}, imagens)
    pasta.mkdir(parents=True, exist_ok=True)
    curto = re.sub(r"[^\w -]", "", nome).strip()[:30] or tipo
    arquivo = pasta / f"{tipo}-{curto}-{time.strftime('%Y%m%d-%H%M%S')}.streamhubpasta"
    with zipfile.ZipFile(arquivo, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("parte.json", json.dumps(conteudo, ensure_ascii=False))
        for imagem in imagens:
            caminho = dados / "imagens" / str(imagem)
            if caminho.is_file():
                z.write(caminho, f"imagens/{caminho.name}")
        # ícones e sons da biblioteca vão junto, até o arquivo ainda poder ser importado
        nomes = {t: dict(biblioteca.lista(t)) for t in biblioteca.PASTAS}
        sobra, levados = TAMANHO - 500_000, {}
        for tipo, item in dict.fromkeys(_usados(limpas + ([conteudo.get("tecla")] if tecla_pasta else []))):
            origem = biblioteca.caminho(tipo, item)
            if origem and origem.stat().st_size <= sobra:
                sobra -= origem.stat().st_size
                z.write(origem, f"biblioteca/{tipo}/{item}")
                levados[f"{tipo}/{item}"] = nomes[tipo].get(item, "sem nome")
        z.writestr("biblioteca.json", json.dumps(levados, ensure_ascii=False))
    return str(arquivo)


def abrir(bruto, nome_de_imagem):
    """(conteúdo limpo, {nome da imagem: bytes}). Não grava nada."""
    if len(bruto) > TAMANHO:
        raise ValueError("arquivo grande demais")
    try:
        with zipfile.ZipFile(io.BytesIO(bruto)) as z:
            if sum(i.file_size for i in z.infolist()) > 40_000_000:
                raise ValueError("arquivo grande demais")
            lido = json.loads(z.read("parte.json"))
            imagens = set()
            if lido["tipo"] not in ("perfil", "pasta") or not isinstance(lido["keys"], list):
                raise ValueError("arquivo não reconhecido")
            conteudo = {"tipo": lido["tipo"], "nome": str(lido["nome"])[:60],
                        "keys": [limpar(t, imagens) for t in lido["keys"][:36]]}
            if conteudo["tipo"] == "pasta":
                conteudo["tecla"] = limpar(lido.get("tecla") or {}, imagens)
            arquivos = {n: z.read(f"imagens/{n}") for n in imagens
                        if isinstance(n, str) and nome_de_imagem.fullmatch(n) and f"imagens/{n}" in z.namelist()}
    except (zipfile.BadZipFile, KeyError, TypeError, AttributeError, RecursionError):
        raise ValueError("arquivo não reconhecido") from None
    return conteudo, arquivos


def trazer_biblioteca(bruto):
    """Grava os ícones e sons que vieram no arquivo, depois de a pessoa confirmar."""
    with zipfile.ZipFile(io.BytesIO(bruto)) as z:
        try:
            levados = json.loads(z.read("biblioteca.json")).items()
        except (KeyError, ValueError, AttributeError):
            return
        for chave, nome in levados:
            tipo, _, item = str(chave).partition("/")
            if tipo in biblioteca.NOME and biblioteca.NOME[tipo].fullmatch(item) and f"biblioteca/{chave}" in z.namelist():
                biblioteca.guardar(tipo, item, z.read(f"biblioteca/{chave}"), str(nome))


def novo_id(existentes):
    while True:
        ident = uuid.uuid4().hex[:8]
        if ident not in existentes:
            return ident
