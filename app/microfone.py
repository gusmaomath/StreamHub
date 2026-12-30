"""Microfone virtual: a voz e os sons do soundboard juntos, mandados para o VB-Cable.

O app copia o seu microfone para a entrada do cabo ("CABLE Input") e soma os sons. No
programa de chamada a pessoa escolhe "CABLE Output" como microfone. Nada é gravado.
"""
import json
import threading
import time
from array import array
from pathlib import Path

TAXA, CANAIS, CABO, MAXIMO = 48000, 2, "cable input", 8
SEM_CABO = "O VB-Cable não foi encontrado. Instale, reinicie o PC e volte aqui."

pasta = Path("dados")
simular = False
_config = {"ligado": False, "mic": "", "volume": 80}
_trava = threading.Lock()
_sons = []  # [amostras, posição, ganho de 0 a 256]
_fluxo, _erro, _vivo, _vigia = None, "", 0.0, None
_recarregar = threading.Event()


def misturar(voz, sons):
    """Soma os pedaços dos sons à voz (array de 16 bits), sem estourar. Tira os que acabaram."""
    if not sons:
        return voz
    soma = voz.tolist()
    for som in list(sons):
        amostras, posicao, ganho = som
        pedaco = amostras[posicao:posicao + len(soma)]
        for i, v in enumerate(pedaco):
            soma[i] += v * ganho >> 8
        som[1] = posicao + len(pedaco)
        if som[1] >= len(amostras):
            sons.remove(som)
    return array("h", [32767 if v > 32767 else -32768 if v < -32768 else v for v in soma])


def _gerador():
    global _vivo
    voz = yield b""
    while True:
        _vivo = time.monotonic()
        with _trava:
            saida = misturar(voz, _sons)
        voz = yield saida


def _aparelhos():
    """(microfones de verdade, id da entrada do cabo ou None)."""
    import miniaudio
    lista = miniaudio.Devices(backends=[miniaudio.Backend.WASAPI])
    mics = {d["name"]: d["id"] for d in lista.get_captures() if "cable" not in d["name"].lower()}
    cabo = next((d["id"] for d in lista.get_playbacks() if CABO in d["name"].lower()), None)
    return mics, cabo


def _mic_padrao(mics):
    import audio
    lista, padrao = audio.aparelhos(audio.ENTRADA)
    nome = next((x["nome"] for x in lista if x["id"] == padrao), "")
    if nome not in mics:
        raise ValueError("Escolha o seu microfone na lista (o padrão do Windows não serve aqui).")
    return nome


def _parar():
    global _fluxo
    if _fluxo:
        _fluxo.close()
        _fluxo = None
    with _trava:
        _sons.clear()


def _abrir():
    global _fluxo, _erro, _vivo
    import miniaudio
    mics, cabo = _aparelhos()
    if cabo is None:
        raise ValueError(SEM_CABO)
    nome = _config["mic"] or _mic_padrao(mics)
    if nome not in mics:
        raise ValueError("O microfone escolhido não está conectado.")
    fluxo = miniaudio.DuplexStream(sample_rate=TAXA, playback_channels=CANAIS, capture_channels=CANAIS,
                                   buffersize_msec=20, playback_device_id=cabo, capture_device_id=mics[nome],
                                   backends=[miniaudio.Backend.WASAPI], app_name="Stream Hub")
    gerador = _gerador()
    next(gerador)
    fluxo.start(gerador)
    _fluxo, _erro, _vivo = fluxo, "", time.monotonic()


def _cuidar():
    """Uma só thread abre e fecha o áudio; reabre se um aparelho sumir e voltar."""
    global _erro
    while True:
        mudou = _recarregar.wait(3)
        _recarregar.clear()
        try:
            if not _config["ligado"]:
                _parar()
                _erro = ""
            elif mudou or not _fluxo or time.monotonic() - _vivo > 3:
                _parar()
                _abrir()
        except Exception as erro:  # aparelho ocupado, desconectado ou biblioteca ausente
            _parar()
            _erro = str(erro) if isinstance(erro, ValueError) else "Não consegui abrir o microfone ou o cabo."


def iniciar(dados, simulando=False):
    global pasta, simular, _vigia
    pasta, simular = Path(dados), simulando
    try:
        _ajustar(json.loads((pasta / "virtual.json").read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    if not simular and not _vigia:
        _vigia = threading.Thread(target=_cuidar, daemon=True)
        _vigia.start()
        _recarregar.set()


def _ajustar(novo):
    _config.update(ligado=novo.get("ligado") is True, mic=str(novo.get("mic", ""))[:200],
                   volume=max(0, min(100, int(novo.get("volume", 80)))))


def recarregar():
    _recarregar.set()


def configurar(novo):
    anterior = (_config["ligado"], _config["mic"])
    _ajustar(novo)
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / "virtual.json").write_text(json.dumps(_config, ensure_ascii=False), encoding="utf-8")
    if (_config["ligado"], _config["mic"]) != anterior:
        _recarregar.set()


def _instalado():
    import cabo
    return cabo.instalado()


def _suportado():
    import cabo
    return cabo.suportado()


def situacao():
    try:
        mics, cabo = _aparelhos()
    except Exception:
        mics, cabo = {}, None
    return {**_config, "mics": sorted(mics), "cabo": cabo is not None, "instalado": _instalado(), "suportado": _suportado(), "ativo": _fluxo is not None, "erro": _erro}


def _carregar(arquivo, ganho):
    import miniaudio
    try:
        alvo = Path(arquivo)
        if alvo.stat().st_size > 20_000_000:
            return
        lido = miniaudio.decode(alvo.read_bytes(), nchannels=CANAIS, sample_rate=TAXA)
    except (OSError, miniaudio.MiniaudioError):
        return  # .wma, por exemplo, toca só no seu fone
    with _trava:
        if _fluxo:
            _sons.append([lido.samples, 0, ganho])
            del _sons[:-MAXIMO]


def tocar(arquivo, volume=100):
    """Manda o som também para a chamada, se o microfone virtual estiver ligado."""
    if _fluxo:
        ganho = int(volume) * _config["volume"] * 256 // 10_000
        threading.Thread(target=_carregar, args=(str(arquivo).strip().strip('"'), ganho), daemon=True).start()


def parar_sons():
    with _trava:
        _sons.clear()
