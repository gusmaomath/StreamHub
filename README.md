# Stream Hub

Programa para Windows que controla aparelhos de teclas com telas (os "stream decks"), com interface
própria, mais de cem mil ícones, soundboard, macros e um assistente de IA com a sua própria chave.
Gratuito e de código aberto.

Projeto independente, sem vínculo com fifine, MiraBox, Elgato ou as outras marcas citadas.

*English: Stream Hub is a free, open source Windows app for LCD macro keypads (fifine D6 tested;
Elgato, Ajazz and Mirabox models experimental): custom actions and folders, soundboard, macros,
per-app sound control, live info keys and an AI assistant that uses your own key. The interface is
in Brazilian Portuguese.*

![Tela do Stream Hub: ações à esquerda, teclas do aparelho ao centro e ajustes da tecla à direita](docs/tela.png)

## Índice

- [Instalar](#instalar)
- [Primeiros passos](#primeiros-passos)
- [O que as teclas fazem](#o-que-as-teclas-fazem)
- [Configurar os recursos extras](#configurar-os-recursos-extras)
- [Aparelhos](#aparelhos)
- [Problemas comuns](#problemas-comuns)
- [Privacidade e licença](#privacidade-e-licença)
- [Para desenvolver](#para-desenvolver)

## Instalar

1. Baixe o `StreamHub-Instalar.exe` na página de [Releases](../../releases/latest).
2. Feche o programa do fabricante do seu aparelho: os dois não podem usá-lo ao mesmo tempo.
3. Abra o instalador e siga as etapas.

O instalador ainda não tem assinatura digital, então o Windows pode mostrar "O Windows protegeu o
computador". Baixe somente pela página de Releases deste repositório. Se quiser conferir o arquivo,
compare o resultado deste comando com o `sha256` mostrado no release:

```powershell
Get-FileHash .\StreamHub-Instalar.exe
```

Conferido o arquivo, clique em **Mais informações** e **Executar assim mesmo**.

O programa se atualiza sozinho (dá para desligar em **Ajustes → Versão**). Para fechar de verdade,
clique em **Sair** no ícone perto do relógio. Para remover: Configurações do Windows, Aplicativos.

## Primeiros passos

1. **Arraste uma ação** da lista da esquerda para uma tecla.
2. **Ajuste a tecla** no painel da direita: título, ícone, cores e o que ela faz.
3. **Teste** com dois cliques na tela ou apertando no aparelho.

- **Teclas maiores:** use o controle **Teclas** abaixo do aparelho ou Ctrl + rolagem; arraste as bordas dos
  painéis, ou esconda cada um pelos botões no topo.
- **Claro ou escuro:** em **Ajustes → Geral**; por padrão segue o Windows.
- **Botão direito** numa tecla copia, cola, duplica ou exporta uma pasta.
- **Pasta de teclas** abre um novo conjunto de teclas, com o botão de voltar.
- **Perfis** são conjuntos independentes. Em **Ajustes → Geral**, um perfil pode abrir sozinho
  quando você usa um programa.
- **Padrão de aparência:** em **Ajustes → Teclas**, defina título, tamanho do ícone e cores de tudo.
- **Cópia de segurança:** em **Ajustes → Cópia**. Os arquivos ficam em `Documentos\Stream Hub`.

## O que as teclas fazem

| Categoria | Funções |
| - | - |
| Geral | Abrir programa, pasta, arquivo ou site; pasta de teclas; várias ações em sequência |
| Soundboard | Tocar sons `.mp3`, `.wav` e `.wma`, vários juntos, com volume por tecla; parar tudo; montar uma pasta com todos os sons |
| Macros | Gravar o que você digita e repetir com os mesmos intervalos, até 20 vezes |
| Teclado e texto | Atalhos de teclado e digitação de textos prontos |
| Mídia e som | Tocar, pausar e pular faixas; volume; mudo do microfone; alternar entre duas saídas de som ou dois microfones |
| Windows | Capturar tela, área de trabalho, explorador, gerenciador de tarefas, emojis, bloquear |
| Som por programa e Spotify | Volume de um programa só; música tocando agora; abrir playlist |
| Discord | Mutar, ensurdecer, sair da chamada, modo streamer, overlay, ir para um canal |
| Assistente (IA) | Falar por voz; explicar, traduzir, corrigir ou resumir o texto selecionado |
| Mercado | Dólar, euro, criptomoedas, bolsas do Brasil e dos EUA, ações, ouro, Selic, CDI, IPCA |
| Jogos | Abrir jogos da Steam, Epic e Riot; salvar clipe |
| Desempenho | Processador, placa de vídeo, memória, rede, discos e temperaturas |
| Informações | Relógio, data, cronômetro, Pomodoro, clima, ping, bateria de aparelhos Logitech |
| Aparelho | Aumentar e diminuir o brilho |

**Ícones:** além dos pacotes que já vêm, **＋ Adicionar meus ícones** aceita as suas imagens.

**Passar para outra pessoa:** exporte uma pasta (botão direito) ou um perfil (**Ajustes → Cópia**).
Antes de importar, o app lista o que as teclas vão fazer. Importe apenas arquivos de quem você confia.

## Configurar os recursos extras

### Discord

Atalhos de teclado não chegam ao Discord em segundo plano, por isso a ligação é feita pela própria
API dele, com um aplicativo criado por você. O passo a passo está em **Ajustes → Discord**. O
*Client Secret* é uma senha: não compartilhe.

### Assistente de IA

Abra o **Assistente**, escolha o serviço (Claude, OpenAI, Gemini, Groq, OpenRouter, Ollama ou um
compatível) e cole a sua chave. O uso é cobrado pelo serviço escolhido.

### Salvar clipe

Quem grava é outro programa; a tecla envia o atalho dele:

| Gravador | Atalho | O que ligar antes |
| - | - | - |
| NVIDIA | `Alt+F10` | Repetição instantânea |
| Windows (Barra de Jogo) | `Win+Alt+G` | Configurações → Jogos → Capturas → gravação em segundo plano |

### Sons na chamada (experimental)

Para os amigos ouvirem o soundboard junto com a sua voz, em **Ajustes → Som**:

1. Instale o [VB-Cable](https://vb-audio.com/Cable/), da VB-Audio (donationware), pelo botão do app
   ou pelo site, e reinicie o PC.
2. Marque **Juntar minha voz e os sons** e escolha o seu microfone.
3. No Discord, em **Voz e vídeo**, escolha **CABLE Output** como microfone e desligue a supressão de
   ruído, que corta os sons.

Deixe o Stream Hub aberto. Arquivos `.wma` tocam apenas no seu fone. Este recurso ainda não foi
testado de ponta a ponta numa chamada; se algo falhar, abra uma [issue](../../issues).

### Temperatura do processador

Só em AMD Ryzen. Em **Ajustes → Temperatura**, o app instala o driver [PawnIO](https://pawnio.eu/) e
usa o módulo de leitura de [PawnIO.Modules](https://github.com/namazso/PawnIO.Modules)
(LGPL-2.1-or-later), com a sua permissão de administrador.

## Aparelhos

| Situação | Modelos |
| - | - |
| Testado | fifine D6 |
| Experimental (nunca testado no aparelho) | Elgato Stream Deck (1ª geração, V2, MK.2, Mini, XL, Neo, +); Ajazz AKP153 e AKP03; Mirabox HSV293S e N3; Mars Gaming MSD-ONE e MSD-TWO; Soomfon; TreasLin N3; Redragon SS-551; Mad Dog; Streonor; TMICE; Womier; Monstargear e outros da mesma família |

Os botões giratórios e as faixas de toque ainda não têm função. A lista completa está em
[aparelhos.py](app/aparelhos.py), escrita a partir de
[python-elgato-streamdeck](https://github.com/abcminiuser/python-elgato-streamdeck),
[mirajazz](https://github.com/4ndv/mirajazz), [opendeck-akp153](https://github.com/4ndv/opendeck-akp153)
e [opendeck-akp03](https://github.com/4ndv/opendeck-akp03).

## Problemas comuns

| Problema | O que fazer |
| - | - |
| O aparelho não é encontrado | Feche o programa do fabricante (também no ícone perto do relógio) e reconecte o cabo |
| Uma função nova não aparece | Clique em **Sair** no ícone perto do relógio, abra de novo e confira a versão no topo |
| A tecla não funciona num jogo | Jogos abertos como administrador, ou com proteção contra trapaças, podem ignorar teclas enviadas por outros programas |
| A bateria Logitech não aparece | Deixe o Logitech G HUB aberto |

**Macros em jogos online** podem ser proibidas pelas regras do jogo e causar banimento.

## Privacidade e licença

O Stream Hub não coleta dados e não envia nada ao autor. A [política de privacidade](PRIVACY.md)
lista cada caso em que ele usa a internet. O clima vem do [Open-Meteo](https://open-meteo.com/)
(CC BY 4.0).

Código sob a [licença MIT](LICENSE). Veja também os [termos de uso](montagem/termos.txt), a
[Code signing policy](CODE_SIGNING.md) e os créditos dos
[ícones](app/icones/CREDITOS.md), que têm licenças próprias. As funções de plugins antigos
dependem do programa da fifine instalado no PC.

## Para desenvolver

Python 3.13 no Windows:

```powershell
pip install -r requirements.txt
```

```powershell
python app/app.py
```

Para gerar o executável e o instalador, use o Git Bash: `bash montagem/montar.sh`. O resultado sai em `build/`.

| Pasta | O que tem |
| --- | --- |
| `app/` | O programa; a tela fica em `app/interface/` e os ícones em `app/icones/` |
| `montagem/` | O que gera o executável e o instalador |
| `ferramentas/` | Scripts de uso ocasional (gerar ícones, importar perfis) |
| `docs/` | Imagens da documentação |

Para publicar uma versão, envie uma etiqueta. O GitHub monta o instalador e cria o release:

```powershell
git tag v1.1.0
```

```powershell
git push origin main v1.1.0
```
