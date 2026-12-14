# Orbit no Mac (branch `mac`)

Versão do Orbit para macOS (Apple Silicon). O código é o mesmo do Windows. O que só existe no Windows fica desligado no Mac:
mixer de som, mídia que está tocando, aba Windows (energia e faxina) e modo jogo.

## O que funciona
- Ilha no topo da tela (sobre a barra de menus, em todas as mesas e por cima de apps em tela cheia) e ícone na barra de menus.
- Guia de primeira configuração e Configurações.
- Conversa com a assistente pela ilha (Claude ou Ollama), com as ferramentas do Mac: status do sistema, pastas, Finder,
  comandos no Terminal (sempre com confirmação), área de transferência, links no Chrome.
- Voz: o atalho do `.env` (`HOTKEY`, ex.: Control+Option+F), o microfone da ilha ou "Falar com…" no menu da barra abrem o
  microfone; ela ouve (Whisper), pensa (Claude) e responde falando.
- Palavra de ativação (Configurações > "Atender quando eu chamar pelo nome", desligada por padrão): "AVA, abre o Chrome"
  sem apertar nada. Usa o Whisper que já está carregado; o microfone fica aberto (fechado no mudo) e cada fala do
  ambiente é conferida, o que gasta processador numa sala com muita conversa (ela pausa sozinha se passar de 12 s
  de processamento por minuto). O que não começa com o nome é descartado sem registro.
- Sem modelo local: `OLLAMA_MODEL=nenhum` no `.env` (ou "Não usar modelo local" no guia). Nada é carregado na memória
  e tudo vai para o Claude Code deste computador. Recomendado em Mac com 16 GB ou menos.
- Abas: Agenda, Lembretes, Timer, Sistema, DaVinci, Uso de IA, Arquivos, Prints (Cmd+Shift+4), Área de transferência,
  Notas e Avisos.

## Rodar da pasta do projeto
Precisa de Homebrew com `python@3.12`, `node` e `ffmpeg`.

Se o projeto estiver num disco de rede (NAS), crie o Python e o Electron no disco do Mac e ligue por atalho;
direto no NAS o Python leva ~45 s para abrir.

```bash
L="$HOME/Library/Application Support/Orbit Dev"
python3.12 -m venv "$L/venv" && ln -s "$L/venv" .venv
.venv/bin/pip install -r requirements-mac.txt
mkdir -p "$L/npm" && cp orbit/package.json orbit/package-lock.json "$L/npm/"
(cd "$L/npm" && npm ci) && ln -s "$L/npm/node_modules" orbit/node_modules
cd orbit && npm start
```

Se o `npm ci` deixar o Electron sem o app (erro "Electron failed to install correctly"), extraia o zip do cache com
`ditto -x -k ~/Library/Caches/electron/*/electron-v33.4.11-darwin-arm64.zip node_modules/electron/dist` e crie
`node_modules/electron/path.txt` com `Electron.app/Contents/MacOS/Electron`.

No Mac a ilha sempre liga o bot sozinha (no Windows quem liga é o Agendador de Tarefas). Os dados ficam em
`~/Library/Application Support/Orbit Beta/dados` e o log do bot em `dados/memoria/bot.log`.

## Ainda falta
- App instalável (.dmg) para a produtora, com Python embutido e assinatura da Apple.
- Música tocando, volume por app e controle de mídia no Mac.
