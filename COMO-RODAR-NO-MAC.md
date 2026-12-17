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
- Sem modelo local: `OLLAMA_MODEL=nenhum` no `.env` (ou "Não usar modelo local" no guia). Nada é carregado na memória
  e tudo vai para o Claude Code deste computador. Recomendado em Mac com 16 GB ou menos.
- Abas: Agenda, Lembretes, Timer, Sistema, DaVinci, IA, Arquivos, Prints (Cmd+Shift+4), Área de transferência,
  Notas e Notificações.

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

### Abrir sozinho no login
`npm start` fecha junto com o terminal e não volta depois de reiniciar o Mac. Para o Orbit da pasta abrir sozinho
quando você entra, sem janela de terminal:

```bash
zsh tools/abrir-no-login-mac.sh
```

Ele registra um item de login (`~/Library/LaunchAgents/br.com.movid.orbit.plist`) que espera a pasta do projeto
aparecer (até 1 h, para dar tempo de o servidor montar) e abre o Orbit. Já abre na hora também. O que aconteceu em cada
abertura fica em `~/Library/Logs/Orbit/login.log`. Se você fechar o Orbit, rodar o script de novo abre outra vez.
Para desfazer: `zsh tools/abrir-no-login-mac.sh remover`. A versão instalada (empacotada) não precisa disso: ela já se
registra no login sozinha.

Aberto assim, as permissões do macOS (microfone, acessibilidade) passam a ser do próprio Electron, e não mais do
terminal: o macOS pode perguntar de novo na primeira vez.

## Voz local (Zonos)
Sem isso a assistente fala com a voz online da Microsoft. Com `VOICE_ENGINE=zonos` no `.env` ela fala com o
ZONOS3-Mini (Zyphra, licença MIT), que roda no próprio Mac (Apple Silicon) e não manda o texto para fora.

```bash
tools/instalar-zonos-mac.sh
```

- Instala em `~/Library/Application Support/Orbit Dev/zonos` (2,5 GB). O bot sobe o servidor sozinho
  (`127.0.0.1:1919`, ~8 s) e ele sai junto com o bot. Se não estiver instalado ou cair, a fala volta para a Microsoft.
- Custo medido num Mac mini de 16 GB: ~2,2 GB de RAM com pico de 3 a 4,5 GB ao carregar; gera ~4 s de fala por
  segundo (uma resposta de uma frase sai em 0,3 a 0,6 s).
- A voz padrão é a "Leonor" do Zonos deixada mais madura. Para mudar: `ZONOS_VOICE` (nome de uma voz de
  `GET /v2/speakers`) e `ZONOS_CONTROLS` (doses dos controles de `GET /v2/controls`; o padrão é
  `identity.age=1, pitch.pitch=-1, texture.soft=2, pitch.pitch_range=1.5`). O estúdio do Zonos em
  `http://127.0.0.1:1919/studio` serve para experimentar.
- Respostas de uma palavra só ("Pronto.") saem por outro modo do modelo, com o timbre um pouco diferente: no modo
  normal ele inventava sons depois da palavra.

## DaVinci Resolve
A aba DaVinci (projeto, timeline, fila de render e o aviso de render pronto) funciona com o Resolve Studio aberto e
Preferências > Sistema > Geral > "External scripting using" em Local. Testado com o Resolve Studio 21.2.

**Licença do Studio**: quando a licença cai, a pílula mostra "Seu DaVinci Resolve está sem licença" com um ícone de
alerta até você reativar, a aba DaVinci ganha um cartão com a hora da queda e sai um aviso (ilha, voz e Telegram).
Com a licença ativa não aparece nada. Não fala com o Resolve: lê o log dele (linhas `LeManager`) e a pasta `.license`,
então vale mesmo com o scripting desligado. Desliga em Configurações, na página da assistente: "Aviso de licença do
DaVinci Resolve". Instalação fora do padrão: `RESOLVE_LOG_DIR` e `RESOLVE_LICENSE_DIR` no `.env`.

## Equipe (status do DaVinci)
Cada Orbit grava o que o DaVinci está fazendo num arquivo do servidor e a aba **Equipe** mostra todo mundo:
projeto, timeline, página do Resolve (Edit, Color, Fairlight…), render com progresso e licença caída.
- **Configurações › Equipe**: a **sigla** (SFO, JFK…) e o nome de cada pessoa. Sem sigla o Orbit não publica nada.
  Dá para desligar o compartilhamento e continuar vendo os outros. A linha "Situação" diz o que está valendo.
- **Pasta**: `Public/Geral/Orbit/equipe` no servidor (no Mac, `/Volumes/Public/Geral/Orbit/equipe`; no Windows o
  padrão é `\\Servidor\Public\Geral\Orbit\equipe`, ainda não testado). Troca-se em Configurações › Equipe ou pela
  variável `ORBIT_EQUIPE_DIR`. Dentro dela, `status/<SIGLA>.json`, um por pessoa, regravado a cada 20 s.
- **À vista**: quem aparece para a equipe vê isso escrito na aba DaVinci e no topo da aba Equipe. Só vai o DaVinci:
  nada de telas, teclas ou tempo parado.
- São dois recursos separados em Configurações › Recursos: quem edita usa **DaVinci**; quem só acompanha liga
  **Equipe**. Publicar não depende de nenhuma das duas abas estar ligada, só da sigla.
- Quem fica mais de 75 s sem gravar aparece como fora do ar (Orbit fechado ou fora do servidor). A página do Resolve
  precisa do scripting ligado (Preferências › Sistema › Geral › External scripting using: Local).
- Regras em `friday/equipe.py`, testes em `tests/test_equipe.py`.

## Monday (board da ilha)
A aba **Monday** é um board no jeito do Monday: uma linha por vídeo em aberto, agrupada por cliente, com as colunas
Editor, **Etapa** (da ilha), **Status** e Prazo (do quadro geral). Visões: Meus, Ilha (por etapa), Sem editor, Todos.
- **Macro e micro**: o quadro geral de jobs é o macro, de toda a produtora. O micro é um quadro só da ilha
  ("Ilha de edição"), com uma linha por vídeo que alguém pegou e a etapa: Na fila, Decupando, Editando, Colorindo,
  Áudio, Renderizando, Revisão interna, Enviado, Ajustes, Aprovado.
- **Tarefa** (o modelo vem do Devz OS, o sistema da coordenação): cada pessoa tem um vídeo atual por vez. **▶** começa
  (entra como editor; a etapa vira Editando, ou Ajustes se o vídeo já tinha saído da ilha), **Pausar** tira do atual
  sem mudar a etapa e **Pronta para revisar** põe Revisão interna. O vídeo atual vai para a aba Equipe, ao lado do
  DaVinci. Aqui não se mede tempo nem ausência.
- **Ligação ilha ↔ quadro geral** (`ligar` em `friday/monday.py`, pelo fluxo da coordenação): o Status do geral tem
  dois donos. A **edição** marca Em andamento, Revisão interna e Link disponível; o **atendimento** marca Editar,
  Ajustar, Em validação, Aguardando cliente, Aprovado, Stand by e Caiu. **Editar e Ajustar são coisas diferentes**:
  editar é trabalho novo para a ilha, ajustar é vídeo que já saiu e voltou (o rótulo antigo "Editar/ Ajustar" ainda
  é entendido).
  - Ilha → geral, na hora: Decupando, Editando, Colorindo, Áudio, Renderizando e Ajustes põem "Em andamento";
    Revisão interna põe "Revisão interna"; Enviado põe "Link disponível". Na fila e Aprovado não mexem no geral.
  - Geral → ilha, em até 2 minutos (`conciliar`, pelo Orbit de quem está no vídeo): "Ajustar" vira Ajustes; "Editar"
    devolve para Na fila o que já tinha saído; "Em validação" vira Enviado; "Aprovado" vira Aprovado. Também acerta
    o que alguém mudou direto no Monday, sem o Orbit.
- **Células editáveis**: Etapa, Status e Editor. O menu do Editor tem **Começar tarefa** (o mesmo que o ▶) e a lista
  de quem edita: clicar num nome **põe ou tira** a pessoa do vídeo, quantas quiser, inclusive você (na linha da ilha
  e na pós do quadro geral; o menu fica aberto para mexer em mais de uma). A visão **Ilha** agrupa por pessoa, com o
  vídeo de agora em cima.
- **Subitens, como no Monday**: a tarefa principal fica em cima, com o resumo dos subitens (quem, etapas, status e o
  prazo mais perto); a **setinha** no começo da linha abre e fecha os subitens, em quantos níveis houver. Começa
  fechada; abre sozinha na busca e onde está o vídeo em que alguém trabalha agora. O **▶** (Começar / Pausar) fica
  no fim do nome do vídeo.
- **Editores da ilha** (`editores` em `friday/monday.py`): a lista de "Repassar para" traz todos os editores, mesmo
  quem ainda não pegou vídeo. Vem, nesta ordem: de quem foi marcado em Configurações › Monday › Ajustes da equipe
  (vale para a equipe toda, pelo `monday.json` da pasta da equipe); de uma equipe do Monday chamada Pós, Ilha,
  Edição ou Editores; ou da conta inteira. A conta compartilhada nunca entra.
- **Automático**: com **Acompanhar o DaVinci** ligado, a etapa do vídeo atual segue a página do Resolve (Edit →
  Editando, Color → Colorindo, Fairlight → Áudio, render → Renderizando), depois de uns minutos na página. Não mexe
  em vídeo já enviado, nem tira alguém de Decupando para Editando (decupa-se na mesma página).
- **Configurações › Monday** é um passo só por pessoa: **Conectar minha conta**. O Orbit abre a página do token no
  navegador e fica olhando a área de transferência por 5 minutos; quando a pessoa clica em Copiar, ele conecta
  sozinho, limpa a área de transferência e não guarda o token no histórico de cópias. Só aceita texto com o formato
  e os campos de um token do Monday. O token fica só no computador dela (`monday.json` na pasta de dados) e o que ela
  muda sai no nome dela. "Prefiro colar o token" continua existindo.
- **O resto o Orbit acha**: os quadros, a conta compartilhada e o endereço da conta vão para
  `<pasta da equipe>/monday.json`, e os outros Orbits só conectam. Sem nada combinado, ele procura pelo nome entre os
  quadros que a conta enxerga (o geral: o único com "job" no nome; o da ilha: "Ilha de edição" com as colunas certas)
  e, na dúvida, oferece a lista em **Ajustes da equipe** (quadros e conta compartilhada escolhidos de uma lista,
  sem colar link). Quem cuida da ilha clica **Criar agora** uma vez para o quadro da ilha.
- **Quadro da ilha fechado, sem convite na mão** (privado; num plano do Monday sem quadro privado, como o Standard,
  o Orbit cria compartilhável, que também só aparece para quem foi incluído; nunca cria aberto para a conta toda): quem já está no quadro inclui sozinho quem da equipe ligou o Monday
  no Orbit (o número da pessoa vem do status da equipe). Confere no máximo a cada 2 minutos e só quando aparece
  alguém novo.
- **OAuth ("Autorizar" em vez de copiar o token)** ficou de fora de propósito: no Monday ele pede um app criado e
  instalado por um administrador, um segredo que teria de ir para cada computador, e o acesso vence a cada 24 h.
- Nenhum número de quadro ou de pessoa mora no código: as colunas são achadas pelo tipo e pelo título (Status, Pós,
  Deadline; na ilha, Etapa, Editor, Projeto, Job, Job ID).
- Regras em `friday/monday.py`, testes em `tests/test_monday.py`. Para ver a aba sem tocar no Monday de verdade:
  `python -m tests.monday_falso 8791` e `ORBIT_MONDAY_URL=http://127.0.0.1:8791 ORBIT_MONDAY_FILE=/tmp/monday.json npm start`.
- **Ainda não testado no Monday de verdade**: as escritas (etapa, editor, Status, pós), incluir
  gente no quadro da ilha e o endereço direto da página do token (`<conta>.monday.com/apps/manage/tokens`). Foram
  conferidos contra o esquema da API e contra o Monday de mentira; a leitura do quadro geral foi conferida de verdade.
- **Freela**: em Ajustes da equipe, "Conta dos freelas" diz qual conta do Monday representa quem é de fora. Ela
  aparece como "Freela" no fim de todo menu de editor, mesmo com os editores da ilha escolhidos. A conta precisa
  existir no Monday (o Orbit não cria usuário).
- **Novidades viram notificação**: puseram um vídeo com você, tiraram, o Status de um vídeo seu mudou ou ele saiu
  dos abertos. Conferido a cada 2 minutos; o que você mesmo muda pelo Orbit não avisa; a primeira conferida só tira
  o retrato (guardado ao lado do `monday.json`, então o que mudou com o Orbit fechado aparece quando ele abre).
- **Devz OS**: o servidor da coordenação (tarefas, fila, revisão, tempo) é outro sistema, e fica separado: o Orbit
  não conversa com ele. Os dois se encontram no Monday. Daqui só veio o jeito de trabalhar a tarefa.

## Notificações
A aba **Notificações** (antes "Avisos") junta reunião que vai começar, novidades do Monday, lembretes, timer, render
e avisos da assistente.
- O que ainda não foi visto conta na **bolinha vermelha com o número**, na aba e na pílula fechada. Abrir a aba marca
  tudo como visto; o que era novo fica com uma barra vermelha enquanto ela está aberta.
- O **x** de cada linha tira aquela notificação; **Limpar tudo** esvazia a caixa. O mesmo aviso repetido não empilha:
  sobe para o topo com a contagem ("4 vezes"). Ficam as 80 mais recentes.
- Em Configurações › Ilha: **Som nas notificações** (o toque; a bolinha aparece de qualquer jeito) e
  **Notificações do Monday**.
- Reunião e Monday trazem um botão no aviso e na lista: **Entrar na reunião** (Meet, Zoom, Teams) e **Abrir**.

## Google Agenda (um clique por pessoa)
Cada pessoa clica em **Entrar com Google** (aba Agenda ou Configurações › Permissões), escolhe a conta da empresa no
navegador e pronto: a aba Agenda mostra as reuniões e o aviso chega 5 minutos antes (`MEETING_ALERT_MIN`).
- O app do Google é **um só para a produtora**: o arquivo fica na pasta da equipe como `google.json`. Quem cuida do
  Orbit cria uma vez e escolhe em Configurações › Permissões › Google Agenda › "Escolher o arquivo":
  1. console.cloud.google.com, com uma conta da organização: criar um projeto (ex.: "Orbit").
  2. APIs e serviços › Biblioteca: ativar **Google Calendar API**.
  3. Tela de consentimento OAuth: tipo de usuário **Interno** (só contas da organização entram, sem revisão do
     Google e sem limite de pessoas).
  4. Credenciais › Criar credenciais › ID do cliente OAuth › **App para computador**; baixar o JSON.
- **Reunião ou evento:** na conta da empresa o Google põe link do Meet em todo convite, até na festa. Por isso o
  Orbit separa pelo título, pela duração e pelo endereço: **Reunião** é a chamada (aviso com "Entrar na reunião"),
  **Presencial** tem endereço, **Evento** é a data marcada (save the date, confraternização, folga, dia inteiro, três
  horas ou mais). Evento e presencial avisam a hora, sem botão de entrar. Se o Orbit errar, clique no chip do item na
  aba Agenda: vale para a série toda e fica só neste computador (`memoria/agenda_tipo.json`).
- O login pede só a agenda. O Gmail (triagem e resposta de e-mail pela assistente) é um pedido à parte:
  `POST /orbit/google/conectar {"email": true}`; ainda sem botão.
- Instalação sozinha, sem pasta da equipe: o arquivo vai para `dados/credentials.json`, como antes.
- Testado com o Google de verdade em uma conta só (16/12/2026); falta outra pessoa da equipe entrar pelo próprio
  Orbit. Os testes automáticos usam um fluxo de login de mentira.

## Pastas (Gerador de Pastas)
A aba **Pastas** cria a estrutura padrão de um projeto novo, com a tela do app Gerador de Pastas:
- **Destino**: o servidor (acha sozinho o volume que tem a pasta `CLIENTES` e trabalha em `CLIENTES/<ano>`), um SSD
  ou disco ligado, ou outra pasta escolhida no Finder.
- **Cliente ou pasta**: digite para achar qualquer nível, ou navegue pela lista. **Nome do projeto**: vira MAIÚSCULO
  com `_`. A lista mostra antes o que já existe e o que vai nascer; se já houver uma pasta igual, nada é criado.
- **Template**: vem de `CLIENTES/_CONFIG/templates/*.yaml` no servidor; sem isso vale o padrão embutido. Cada criação
  é anotada em `CLIENTES/_CONFIG/_log.txt`, como no app.
- As regras rodam no bot (`friday/pastas.py`, as mesmas do app, com os testes dele em `tests/test_pastas.py`). Nunca
  apaga nem sobrescreve nada. Para testar sem tocar no servidor: `GERADOR_RAIZ=/caminho/de/teste npm start`.

### Logar cartão (cópia com conferência)
Na mesma aba, o botão **Logar cartão** copia um cartão de câmera para o projeto e confere a cópia. É o porte do
protótipo "logar cartão" do Gerador de Pastas (as mesmas regras, agora em `friday/logagem.py`).

- **Destino sugerido:** `<projeto>/02_BRUTOS/<Camera|Fotos>/DIA<n>_<dd.mm>/<OPERADOR>/CARD <n>`. Dá para somar um
  segundo destino (um SSD de backup, por exemplo); o cartão é lido uma vez só e gravado nos dois.
- **Três modos:** *Rápido* (confere o que leu do cartão, não relê o destino), *Equilibrado* (padrão: relê o destino e
  compara) e *Paranoico* (relê também o cartão e abre cada vídeo e foto com o ffmpeg, se houver).
- **Nunca sobrescreve:** cada arquivo é gravado como `.parcial` e só ganha o nome final depois de conferido. Se o
  arquivo já existe e é igual, conta como "já logado"; se é diferente, a logagem para com "Conflito".
- **Fica registrado:** cada destino ganha a pasta `ascmhl/` com a lista de hashes (`.mhl`) e um `relatorio_<quando>.txt`.
- **Um cartão por vez, em fila.** O andamento aparece na aba e na pílula ("Logando CARTAO 42%"); ao terminar chega
  uma notificação. Fechar o Orbit no meio não perde nada: na volta a aba oferece **Retomar** ou **Descartar**.
- **Ejetar cartão** só libera depois que a logagem daquele cartão terminou. O Orbit nunca formata nada.

Só no Mac por enquanto (depende do `diskutil` e da leitura sem cache do macOS); no Windows a aba mostra só "Criar
projeto". Precisa do pacote `xxhash` (já está nos `requirements`).

Para testar sem cartão nem servidor: `LOGAR_VOLUMES=<pasta>` faz cada subpasta valer como um disco externo (uma com
`DCIM/` vira "cartão"), `GERADOR_RAIZ=<pasta>` faz o papel de `CLIENTES` e `ORBIT_LOGAR_FILE=<arquivo>` guarda a fila
fora da pasta de dados. Os testes ficam em `tests/test_logagem.py`.

### IA (uso, planos e skills)

A aba **IA** tem duas partes, **Uso** e **Skills**.

- **Uso:** um cartão para cada IA encontrada nesta máquina (Claude Code, Codex, Claude por API quando há chave no
  `.env`, modelo local quando ligado), com o plano e uma barra para cada limite que a própria conta informa. Nada é
  fixo: plano sem a janela de 5 horas mostra só a semana. Abaixo, o gasto somado de todas as IAs por período (hoje,
  7 dias, 30 dias e o ano, mês a mês), com os projetos e os modelos que mais pesaram.
- **De onde vêm os números:** dos registros que o Claude Code e o Codex já gravam neste computador
  (`~/.claude/projects` e `~/.codex/sessions`) e das chamadas de API feitas pelo próprio Orbit. A leitura é
  incremental e o total por dia fica em `memoria/ia_historico.json`, que não diminui quando a IA apaga registros
  antigos. O valor é o que custaria na API (tabela em `friday/ia.py`); modelo fora da tabela entra só com os
  tokens, sem valor inventado. É o uso **deste computador**, não o da equipe.
- **Skills:** aponte a pasta de skills da casa (botão da pasta). A estrutura é `<pasta>/<setor>/<skill>/SKILL.md`.
  A aba lista por setor, mostra em quais IAs cada skill está (em dia, versão antiga ou ausente) e instala ou
  atualiza nas pastas de skills do Claude Code e do Codex. A pasta da casa é só lida. A versão substituída vai
  para `memoria/skills_antigas/`. Skill que ficou para trás vira notificação.
- **Cérebro:** o cartão "Agora" mostra quem responde à conversa e às tarefas pesadas nesta máquina. A troca
  continua no `.env` (`CLOUD_BACKEND=plano` ou `api` com `ANTHROPIC_API_KEY`); o Codex ainda não responde como
  cérebro.
- **Testes:** `tests/test_ia.py` e `tests/test_skills.py`, com pastas e nomes inventados.

### Offload (plugin opcional)
A aba **Offload** liga o Orbit ao app de logagem Offload, que é instalado à parte. Ela nasce desligada: quem usa o
Offload liga em Configurações › Recursos. O Orbit é só a interface; quem copia, confere e gera os relatórios é o
Offload (`friday/offload.py` fala com ele, `orbit/island/modules/offload.js` é a aba).

- **O que faz:** a logagem em cinco passos, com a trilha no alto da aba: **Origem** (os cartões e discos que o Offload
  enxerga; cada um abre a escolha entre "Tudo", "Escolher pasta" e "Escolher arquivos"; fora deles, "Outra pasta" e
  "Outros arquivos". Vários arquivos soltos vão juntos, numa pasta com o nome do job), **Projeto** (número e nome do job, rolo), **Destino** (os favoritos e recentes do
  Offload, ou "Outra pasta"; um ou mais), **Cópia** (resumo, "Iniciar cópia" e o andamento) e **Conferência** (como
  terminou, avisos, relatório e ejetar). Antes de a cópia começar dá para voltar clicando num passo já feito. O
  cartão seguinte do mesmo job já vem com projeto e destino preenchidos. A cópia aparece na pílula e avisa quando
  termina. Com o Offload fechado, o botão "Abrir" abre o app instalado. É o que a automação do Offload oferece hoje: `listar_cartoes`,
  `listar_destinos`, `comecar_job`, `status` e `ejetar_cartao`. Decupagem com IA e montagem no DaVinci continuam só
  na tela do Offload, porque ele não as oferece por automação.
- **Para ligar:** no Offload (1.2.2 em diante), Configurações › "Deixar o Claude Code e o Orbit controlarem o
  Offload". A aba diz o que falta: "Offload não instalado", "Offload fechado" ou "Controle desligado no Offload".
- **Como o Orbit acha o Offload:** `GET /status` (sem senha) diz que ele está aberto, a versão e se o interruptor
  está ligado. Com o interruptor ligado, o Offload mantém o `conexao.json` nos dados dele, com o endereço e a
  senha; o Orbit lê esse arquivo a cada pedido, não copia nem escreve em log, e só manda a senha para este
  computador. Ninguém copia senha à mão. `OFFLOAD_SENHA` e `OFFLOAD_URL` no `.env` são só para os testes.
- **Sem o Offload:** em sistema para o qual o Offload não publica instalador (hoje, tudo que não é Mac), a aba diz
  "Offload sem versão para ..." e não oferece botão. No Mac, sem o app, diz "Offload não instalado"; com
  `OFFLOAD_BAIXAR=https://...` no `.env` aparece o botão "Baixar", que só abre essa página no navegador. Quando o
  Offload sair para outro sistema, acrescente-o em `SISTEMAS_COM_INSTALADOR` (`friday/offload.py`).
- **Testes:** `tests/test_offload.py`, contra um Offload de mentira (`tests/offload_falso.py`, que também roda
  sozinho com `python -m tests.offload_falso` para ver a aba na tela). Ainda não foi testado com o Offload de
  verdade.
- **Quando o Offload mudar:** os nomes e os campos dos comandos estão em `src/main/mcp/ferramentas.ts` do
  repositório dele, e o `api` do `/status` sobe quando eles mudam (a ponte conhece o `api` 1). Comando novo lá vira
  função nova em `friday/offload.py`.

## Música e Som
- **Música**: mostra o que está tocando em qualquer player (Spotify, Música, YouTube no navegador) e controla
  tocar/pausar, pular e avançar. Vem do "Tocando agora" do macOS, lido pelo `osascript` (desde o macOS 15.4 só
  programas da Apple podem ler). O macOS informa um player por vez e a capa não vem por esse caminho.
- **Som**: volume geral, mudo, troca da saída (fone, caixa, monitor), microfone e a lista de quem está tocando.
  O macOS não tem volume por programa, então a lista não tem controle individual.

## Painel
- **Configurações** abrem dentro do painel (engrenagem), não mais numa janela à parte.
- **Layout do painel** (Configurações > Ilha): abas em cima ou menu lateral com os recursos em lista.
- **Acesso remoto**: não tem opção para ligar. Com a mesma sigla da estação, o Orbit de casa percebe sozinho que
  chega ao servidor por VPN (o caminho até ele sai por outra rede) e a equipe vê o nome do computador com a sigla
  entre parênteses. O status vai para um arquivo próprio, sem tomar o lugar do Orbit da estação. Parte do princípio
  de que as estações ficam na mesma rede do servidor; numa rede diferente disso, `ORBIT_EQUIPE_REMOTO=1` ou `0` no
  `.env` decide à mão. No Windows, se o nome do servidor não abrir pela VPN, aponte "Pasta da equipe" para o
  endereço dele.
- **Modo fácil** (Configurações > Ilha, desligado por padrão): as Configurações mostram só o rótulo de cada opção e o
  estado real (conectado, erro, o que falta). Ligado, voltam a explicação de cada opção, a introdução de cada página
  e as dicas. Texto novo de ajuda entra com a classe `ajuda` (ou a função `ajuda()` em `settings.js`); aviso e estado não.
- **Navegador dos links** (Configurações > Ilha): escolhe em qual navegador o Orbit abre os links do Monday, das
  reuniões e dos arquivos, entre os instalados no computador. "Padrão do sistema" segue o do macOS ou do Windows.
- **Microfone** (Configurações, na página da assistente): escolhe por qual microfone ela te ouve (botão de falar
  e atalho). "Padrão do sistema" segue o microfone do macOS. A troca vale na hora; se o escolhido
  estiver desligado, ela usa o padrão e a tela avisa. `MIC_DEVICE` no `.env` continua valendo quando nada foi escolhido.

## Ainda falta
- App instalável (.dmg) para a produtora, com Python embutido e assinatura da Apple.
- Volume por programa no Mac (precisaria de um ajudante nativo de áudio) e a capa da música.
