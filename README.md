# Stream Hub

Programa para Windows que controla um aparelho de teclas com telas (testado no fifine D6, 15 teclas),
com interface própria, milhares de ícones e um assistente de IA com a sua própria chave.

Projeto independente, sem vínculo com fifine, MiraBox, Elgato ou as marcas citadas.

## Instalar

Baixe o `StreamHub-Instalar.exe` na página de [Releases](../../releases/latest) e siga as etapas.
O Windows pode avisar que o editor é desconhecido, porque o programa não é assinado.

## O que faz

- Teclas com programas, atalhos, pastas, perfis automáticos por aplicativo
- Som por programa, microfone, Spotify, jogos, cotações e índices, bateria de aparelhos Logitech
- Assistente de IA (Claude, OpenAI, Gemini, Groq, OpenRouter, Ollama ou compatível)
- Funções de plugins antigos dependem do programa da fifine instalado no PC

Os [termos de uso](prototipo/termos.txt) valem para o programa. Os pacotes de ícones têm licenças
próprias, listadas em [CREDITOS.md](prototipo/icones/CREDITOS.md).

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
