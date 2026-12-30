# Stream Hub

Programa para Windows que controla aparelhos de teclas com telas,
com interface própria, milhares de ícones e um assistente de IA com a sua própria chave.

Projeto independente, sem vínculo com fifine, MiraBox, Elgato ou as marcas citadas.

*English: Stream Hub is an open source Windows app for LCD macro keypads (fifine D6 tested; Elgato,
Ajazz and Mirabox models experimental), with custom actions, per-app sound control, thousands of
icons and an AI assistant that uses your own key.*

## Instalar

Baixe o `StreamHub-Instalar.exe` na página de [Releases](../../releases/latest) e siga as etapas.
O Windows pode avisar que o editor é desconhecido, porque o programa não é assinado.
Para remover: Configurações do Windows, Aplicativos.

## Aparelhos

| Situação | Modelos |
| - | - |
| Testado | fifine D6 |
| Experimental (nunca testado no aparelho) | Elgato Stream Deck (1ª geração, V2, MK.2, Mini, XL, Neo, +); Ajazz AKP153 e AKP03; Mirabox HSV293S e N3; Mars Gaming MSD-ONE e MSD-TWO; Soomfon; TreasLin N3; Redragon SS-551; Mad Dog; Streonor; TMICE; Womier; Monstargear e outros da mesma família |

Os botões giratórios e as faixas de toque ainda não têm função. Feche o programa do fabricante
antes de usar. A lista completa está em [aparelhos.py](prototipo/aparelhos.py), escrita a partir de
[python-elgato-streamdeck](https://github.com/abcminiuser/python-elgato-streamdeck),
[mirajazz](https://github.com/4ndv/mirajazz), [opendeck-akp153](https://github.com/4ndv/opendeck-akp153)
e [opendeck-akp03](https://github.com/4ndv/opendeck-akp03).

## Aviso do Windows na instalação

O instalador ainda não tem assinatura digital, então o Windows pode mostrar "O Windows protegeu o
computador". Baixe apenas pela página de [Releases](../../releases) deste repositório. Se quiser
conferir o arquivo, compare o código abaixo com o `sha256` mostrado ao lado dele no release:

```powershell
Get-FileHash .\StreamHub-Instalar.exe
```

Conferido o arquivo, clique em **Mais informações** e **Executar assim mesmo**.

## O que faz

- Teclas com programas, atalhos, pastas, perfis automáticos por aplicativo
- Som por programa, microfone, Spotify, jogos, cotações e índices, bateria de aparelhos Logitech
- Assistente de IA (Claude, OpenAI, Gemini, Groq, OpenRouter, Ollama ou compatível)
- Temperatura do processador AMD Ryzen (opcional, em Ajustes), com o driver
  [PawnIO](https://pawnio.eu/) e o módulo de leitura de
  [PawnIO.Modules](https://github.com/namazso/PawnIO.Modules) (LGPL-2.1-or-later)
- Troca de saída de som e de microfone, clima (dados de [Open-Meteo](https://open-meteo.com/), CC BY 4.0),
  ping, Pomodoro, atalho de clipe e exportação de perfis ou pastas
- Soundboard (vários sons juntos, com volume por tecla), macro de teclado gravada e biblioteca
  de ícones próprios
- Microfone virtual: junta a sua voz aos sons do soundboard (precisa do
  [VB-Cable](https://vb-audio.com/Cable/), da VB-Audio, donationware; o app instala se você pedir)
- Funções de plugins antigos dependem do programa da fifine instalado no PC

O código é aberto sob a [licença MIT](LICENSE). Veja também os [termos de uso](prototipo/termos.txt). Os pacotes de ícones têm licenças
próprias, listadas em [CREDITOS.md](prototipo/icones/CREDITOS.md).

## Code signing policy

Veja a [Code signing policy](CODE_SIGNING.md) e a [política de privacidade](PRIVACY.md).

## Para desenvolver

```powershell
pip install -r requirements.txt
python prototipo/app.py
```

Gerar o executável e o instalador (Git Bash): `bash montar.sh`

## Publicar uma versão nova

```powershell
git tag v1.1.0
git push origin main v1.1.0
```

O GitHub monta o instalador e cria o release. Quem usa a versão instalada recebe o aviso de atualização.
