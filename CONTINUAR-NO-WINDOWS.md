# Continuar no Windows (a partir da branch `mac`)

Roteiro para pegar no Windows tudo o que foi feito no Mac e fechar a versão de Windows. Escrito em 16/12/2026.
O contexto da conversa (visão, combinados, decisões, pendências) está no
[RETOMADA-WINDOWS-17-12.md](RETOMADA-WINDOWS-17-12.md): leia aquele primeiro.

**Estado:** a branch `mac` está mais de 30 commits à frente da `master` e **nunca rodou no Windows**. Os testes
automáticos passam no Mac (`258 OK, 2 pulados`). O código é um só para os dois sistemas; o que é de um sistema só
fica atrás de `friday/plataforma.py` (`WIN`, `MAC`) no bot e de `process.platform` na ilha.

## 1. Pegar o código

A `mac` tirou a tela 3D (`orbit/sexta`, `friday/sexta.py`, `friday/mapa.py`). Se o seu Windows roda a assistente do
dia a dia pela pasta da `master`, **não troque a branch nessa pasta**: clone em outra.

```bat
git clone -b mac https://github.com/PsychoMathews/orbit-beta.git orbit-mac
cd orbit-mac
py -3.12 -m venv .venv
.venv\Scripts\pip install -r requirements.txt
cd orbit && npm install
```

Dependências novas em relação à `master`: `PyYAML` (aba Pastas) e `xxhash` (logar cartão). As duas já estão no
`requirements.txt` e no `requirements-lock.txt` (o do instalador).

## 2. Conferir antes de mexer

```bat
.venv\Scripts\python -m unittest discover -s tests
cd orbit && npm run beta
```

- `npm run beta` usa a pasta de dados `%APPDATA%\Orbit Beta` e liga o bot sozinho; `npm start` é o modo antigo
  (dados na pasta do projeto, bot pelo Agendador de Tarefas).
- Os testes não falam com Monday, Google nem servidor de verdade. Alguns são só do Mac e se pulam sozinhos; se algum
  outro falhar no Windows, é o primeiro conserto (o mais provável: caminho com `/`, permissão de arquivo, `os.rename`
  por cima de arquivo existente).
- Para abrir a ilha com DevTools: `set ORBIT_DEBUG=1` antes do `npm run beta` (porta 9229).
- Para o Orbit da pasta abrir sozinho no Windows, sem janela de console: uma tarefa do Agendador "ao fazer logon"
  rodando `wscript.exe "<pasta>\orbit\start-orbit-beta.vbs"` (o mesmo que `npm run beta`). O `start-orbit.vbs` é o
  modo antigo, sem o bot.

## 3. O que veio na branch `mac`

| Parte | Onde está | No Windows |
|---|---|---|
| Painel com menu lateral e Configurações embutidas | `orbit/island`, `orbit/settings` | Deve funcionar; conferir o visual |
| Notificações (bolinha de não vistas, limpar, remover uma, som) | `island/modules/avisos.js` | Deve funcionar |
| Google em um clique + aviso de reunião | `friday/google_auth.py`, `proactive.py` | Deve funcionar (ver item 4) |
| Reunião × evento na Agenda | `proactive.tipo_evento`, `modules/agenda.js` | Deve funcionar |
| Monday (quadro geral + quadro da ilha) | `friday/monday.py`, `modules/monday.js` | Deve funcionar; só API |
| Equipe (status do DaVinci pela pasta do servidor) | `friday/equipe.py`, `modules/equipe.js` | Conferir o caminho padrão da pasta |
| Pastas › Criar projeto | `friday/pastas.py`, `orbit/pastas` | Feito para os dois; conferir letras de unidade |
| Pastas › Logar cartão | `friday/logagem.py`, `orbit/pastas/logar.js` | **Só Mac**: a aba fica escondida |
| Aba IA (uso por IA, planos e skills por setor) | `friday/ia.py`, `friday/skills.py`, `orbit/island/modules/ia.js` | Testado no Windows com os registros reais e com skills inventadas; não testado no Mac |
| Offload (plugin opcional, nasce desligado) | `friday/offload.py`, `orbit/island/modules/offload.js` | Funciona onde o Offload rodar (hoje, só Mac); testado só com um Offload de mentira |
| DaVinci (aba, fila de render, aviso de licença) | `friday/resolve.py`, `resolve_license.py` | Já existia; conferir a licença |
| Escolha de microfone | `mics.py` | Conferir |
| Voz local Zonos, som e mídia do Mac, abrir no login | `mac_audio.py`, `mac_media.py`, `tools/*-mac.sh` | Só Mac; o Windows segue como era |

Os detalhes de cada parte estão no [COMO-RODAR-NO-MAC.md](COMO-RODAR-NO-MAC.md); quase tudo lá vale para os dois
sistemas, trocando os caminhos.

## 4. O que não vem pelo Git (fica na produtora)

Nada de chave, token ou dado da empresa entra no repositório, que é público.

- **Pasta da equipe** (no servidor): guarda o app do Google (`google.json`), a combinação dos quadros do Monday
  (`monday.json`) e os status do DaVinci. Fora da rede da produtora ela não existe. Para trabalhar sem ela, aponte
  `ORBIT_EQUIPE_DIR` para uma pasta local.
- **Google:** sem o `google.json` o botão "Entrar com Google" avisa que falta o app. Leve o arquivo por um meio seu
  e escolha em Configurações › Permissões › Google Agenda, ou ponha na pasta de `ORBIT_EQUIPE_DIR`.
- **Monday:** cada pessoa conecta a própria conta. Sem a pasta da equipe, o Orbit procura os quadros pelo nome.
- **Servidor de projetos:** a aba Pastas procura a pasta `CLIENTES` nas unidades montadas. No Windows: primeiro nas letras de
  unidade; se nenhuma levar ao servidor, nas pastas de rede a que o computador já está ligado (a lista do `net use`)
  e nas outras pastas dos mesmos servidores. Rede local ou VPN dá no mesmo: vale o que o Windows está enxergando.

Para desenvolver sem tocar em nada real:

```bat
.venv\Scripts\python -m tests.monday_falso 8791
set ORBIT_MONDAY_URL=http://127.0.0.1:8791
set ORBIT_MONDAY_FILE=%TEMP%\orbit-teste\monday.json
set ORBIT_EQUIPE_DIR=%TEMP%\orbit-teste\equipe
set GERADOR_RAIZ=%TEMP%\orbit-teste\CLIENTES
```

Com `GERADOR_RAIZ` a aba Pastas nunca chega ao servidor de verdade. O Orbit de teste divide a pasta de dados com o
de uso: avisos e preferências de teste aparecem lá, então limpe depois.

## 5. O que falta para a versão de Windows

1. **Subir e passar os testes** (item 2) e corrigir o que quebrar. **Feito em 17/12** (`258 OK, 9 pulados`): cinco
   testes supunham o Mac (barra `/` no caminho, link simbólico sem ser administrador, acento decomposto no nome da
   pasta); faltava `anthropic` no `requirements.txt`; e a porta da beta (8790) batia com a do app do celular, então
   a beta agora procura portas livres de 8790 em diante (`beta.pickPorts`).
2. **Olhar cada aba na tela**: Notificações, Agenda, Monday, Equipe, Pastas, DaVinci, Configurações. **Feito em 17/12
   pelo DevTools**, com Monday e servidor de mentira: as 18 abas e as Configurações abrem sem erro; criar projeto,
   começar tarefa, etapa, editor e o status da equipe funcionam. **Falta ver na tela de verdade** (transparência,
   animação, clique atravessando) e a conversa com a assistente, que depende do Claude Code logado no computador.
3. **Pasta da equipe no Windows:** o padrão em `friday/equipe.py` (`PADRAO`) é um nome de exemplo; acertar para o
   caminho de rede da produtora ou deixar por Configurações › Equipe.
4. **Logar cartão no Windows:** o motor (`friday/logagem.py`) já separa o que é do macOS. Falta a parte do sistema:
   listar discos removíveis, ejetar, ler sem cache, manter o PC acordado e o nome exclusivo ao terminar. Depois, tirar
   a trava `/Mac/` em `orbit/pastas/pastas.js`.
5. **Instalador:** `npm run dist` (README). O `tools/preparar_beta.js` copia todos os `.py` de `friday/`; conferir se
   as pastas novas da ilha entraram em `build.files` do `orbit/package.json` (`pastas/**` já está).
6. **Voz local:** no Mac é o Zonos; no Windows a opção própria é a do `requirements-voz.txt`. Decidir qual entra no
   instalador simples.
7. **Juntar na `master`** quando o Windows estiver de pé: a `mac` sai direto da `master` (sem commits do outro lado),
   então é um avanço simples.

## 6. Decisões já tomadas (para não refazer)

- O Orbit é o hub das ferramentas da produtora: cada ferramenta é um módulo que a pessoa liga ou desliga.
- Cada pessoa usa o próprio Claude; não há chave da empresa para todos.
- A sigla da aba Equipe é da **máquina** (a estação da ilha), não da pessoa: não se liga ao login do Google.
- Quem não é fixo entra no Monday pela conta "Freela".
- Reunião é chamada com link; evento é data marcada. O link do Meet sozinho não decide.
- Próximo passo combinado: instalador simples (perfil por time, voz homem ou mulher, voz local instalada junto,
  sem passos de desenvolvedor).

## 7. Ainda não testado de verdade

- Logar cartão com cartão real e servidor real (só com cartão e servidor de mentira).
- Primeiro "Começar tarefa", pôr e tirar editor no Monday real.
- "Entrar com Google" por outra pessoa além de quem criou o app.
- Equipe com mais de um computador publicando.
