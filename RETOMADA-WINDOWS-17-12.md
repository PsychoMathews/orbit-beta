# Retomada no Windows — 17/12/2026

Contexto da sessão de 14 a 16/12/2026, feita no Mac da ilha de edição, para a sessão seguinte continuar no Windows
como se fosse a mesma conversa. **Quem retoma: leia este arquivo inteiro antes de responder qualquer coisa**, depois
o [CONTINUAR-NO-WINDOWS.md](CONTINUAR-NO-WINDOWS.md) (passos técnicos) e o [COMO-RODAR-NO-MAC.md](COMO-RODAR-NO-MAC.md)
(como cada parte funciona).

O repositório é público. Por isso aqui as pessoas aparecem pelo papel, não pelo nome. Os nomes, os quadros do Monday
e os dados do Google estão num arquivo à parte (`RETOMADA-PRIVADO.md`) que o usuário leva junto e anexa na conversa.
**Esse arquivo nunca entra no Git.**

## 1. Com quem você está falando

- O usuário é editor e cuida da ilha de edição de uma produtora de vídeo. É dono deste repositório e do Orbit.
- Ele fala por voz e a transcrição erra nomes. Leia assim: "Eva" = **AVA** (a assistente); "Move OS", "Movie ID OS",
  "VDOS" = **MovID OS**; "Money" = **Monday**; "da 20", "Da Vinte" = **DaVinci**; "Keynote Captions" = **Kino
  Captions Pro**; "Devs OS" = **Devz OS**; "ZZ" = a editora freela.
- **Responda em português e curto.** Ele já reclamou que "fica muito texto". Primeiro a resposta, depois o detalhe.
- Ele constrói muita coisa por dia e não testa tudo: conta com o seu teste para saber se está de pé.
- Quando ele pergunta "por que precisa disso?", explique em linguagem de quem não é de tecnologia, sem jargão.

## 2. Combinados e permissões

**Pode fazer sem pedir**
- Ler e mexer no código deste repositório; rodar os testes; subir o Orbit em modo de teste.
- **Assumir o computador para testar** o que construiu (abrir o app, clicar, digitar, capturar a tela). Ele disse que
  isso é "uma excelente postura" e que é para fazer sempre. No fim, dizer o que foi testado e o que não deu.
- Commit e push na branch `mac` a cada parte pronta, com mensagem em português. Autor do commit: o do último commit
  do repositório. Push pela conta do GitHub dona do repositório.
- Reiniciar o Orbit dele para carregar código novo (avisando depois). Parar só processos que você mesmo iniciou.

**Só com o OK dele, a cada tipo de ação**
- Escrever no **Monday de verdade** (mudar etapa, status, editor; criar quadro). Leitura é livre.
- Qualquer coisa no **servidor de projetos** (criar, renomear, apagar pasta; logar cartão de verdade). O primeiro
  cartão real é com ele olhando.
- Baixar arquivo, criar conta, aceitar termos, mudar configuração de conta em site.
- Mexer em pasta que não é deste projeto (as do Gerador de Pastas, do MovID OS e do Devz OS são só leitura).

**Nunca**
- Digitar senha, código de verificação ou token dele. Ele mesmo loga, aceita termos e copia tokens.
- Imprimir ou gravar no Git: token, chave, o arquivo do app do Google, número de quadro ou de pessoa do Monday,
  e-mail, nome de cliente ou de colega. Testes usam nomes inventados.
- Escrever em sistema da empresa por um conector que está logado na conta de **outra pessoa**. No Mac, o conector
  do Monday estava na conta do coordenador: por isso ele só foi usado para ler. Confira a conta antes de escrever.
- Propor de novo ligar o Orbit ao Devz OS (decidido: ficam separados).

**Como testar sem tocar em nada real:** Monday de mentira (`tests/monday_falso.py`), pastas falsas (`GERADOR_RAIZ`,
`ORBIT_EQUIPE_DIR`, `LOGAR_VOLUMES`), tudo em pasta temporária. Detalhe no CONTINUAR-NO-WINDOWS.md, item 4. O Orbit
de teste divide a pasta de dados com o de uso: limpe avisos e preferências de teste no fim e diga o que mexeu.

## 3. A visão

- O Orbit nasceu como assistente pessoal dele no Windows (a ilha preta no topo da tela). Agora está virando o **hub
  das ferramentas internas da produtora**, para todos os funcionários, em todas as máquinas.
- **Cada ferramenta é um módulo** que a pessoa liga ou esconde (catálogo em `orbit/shared/catalog.js`, Configurações
  › Recursos). Editor deixa a aba DaVinci; atendimento nem vê. Módulo novo não pode depender de outro estar ligado.
- No futuro o hub ganha o nome e o design da produtora: **MovID OS**. É desenvolvido em paralelo; por enquanto o
  nome é Orbit e os caminhos têm de ser configuráveis, porque o nome vai mudar.
- Existe também, no servidor, uma pasta do **MovID OS "cérebro"**: o sistema que junta o conhecimento da empresa
  para uma IA consultar ("manter todo mundo integrado"). Vai entrar no Orbit um dia, **não agora**. Não mexer nela.
- **Devz OS** é o sistema do coordenador (tarefas, fila, revisão, tempo). Fica separado do Orbit. Os dois se
  encontram no Monday. Do Devz OS veio só o jeito de trabalhar a tarefa: um vídeo atual por pessoa, com Começar,
  Pausar e Pronta para revisar.
- **Ligar ferramenta = um passo por pessoa.** Ele não quer configurar por cada colega. A pessoa liga a própria conta
  e o Orbit acha o resto (quadros, convites). O que vale para todos é configurado uma vez e chega pela **pasta da
  equipe** no servidor.
- O público é leigo. Pedir chave de API ou token "é falar grego". Nada de passo de desenvolvedor para quem instala.
- Ele desenvolve em dois lugares: no Mac da ilha e no Windows de casa. Tudo tem de valer para os dois sistemas e o
  que não foi testado num deles precisa ser dito.

## 4. O que foi feito, na ordem

**14/12**
- Branch `mac` criada a partir da `master`; Orbit rodando no macOS (ilha, guia, Configurações, conversa).
- Animação de abrir e fechar o painel refeita várias vezes até ficar boa: fechar é o abrir ao contrário, os ícones
  esmaecem rápido, a ilha sai da frente sozinha quando ele precisa clicar atrás dela, e o aviso de download ficou
  clicável.
- AVA só com Claude, sem modelo local (o Mac tem pouca memória); atalho para falar. A palavra de ativação pelo nome foi retirada em 17/12.
- Voz local no Mac (Zonos): ele escolheu a voz "A", uma mulher mais madura. Ficou como padrão deste Mac.
- Tirada a **tela 3D** (o "segundo app" com mapa, relógio e modelos): descontinuada, a pedido dele.
- **Aviso de licença do DaVinci** na pílula, portado de um programinha dele; fila de render na aba DaVinci.
- Escolha do microfone nas Configurações.
- **Aba Pastas**: o Gerador de Pastas da produtora dentro do Orbit, com a interface original.
- **Aba Equipe**: o DaVinci de cada um, publicado num arquivo do servidor (ideia do coordenador). É alinhamento, não
  cobrança; fica escrito na tela que o status está sendo compartilhado; são dois módulos separados.
- Painel com menu lateral e Configurações embutidas.

**15/12**
- Orbit abrindo sozinho no login do Mac.
- **Aba Monday** inteira (ver item 5). No caminho, um defeito travou a ilha preta e grande na frente dele: um método
  do módulo tinha o nome do gancho `live`. Lição: testar módulo novo com a ilha **fechada**, não só fixada aberta.

**16/12**
- Monday: subitens com setinha, "Começar tarefa", pôr e tirar editores à vontade; quadro da ilha criado.
- Ficha geral de status e proposta de instalação simples; ele respondeu com as decisões do item 6.
- **Notificações** (antes "Avisos"): bolinha vermelha com o número de não vistas, limpar tudo, tirar uma, som que
  dá para desligar; avisos do Monday e de reunião entram ali.
- **Google em um clique**: ele criou, comigo guiando, o app do Google da empresa (tipo Interno: só contas da
  organização). O arquivo desse app fica na pasta da equipe; cada pessoa só clica em "Entrar com Google". O login
  dele funcionou e a Agenda mostrou as reuniões.
- **Conta "Freela"** no Monday para quem não é fixo.
- **Logar cartão** na aba Pastas: cópia com conferência, portada do protótipo do coordenador. Só Mac por enquanto.
- **Reunião × evento** na Agenda (ver item 5).
- Tudo enviado para o GitHub, com clone limpo passando nos testes.

## 5. Decisões de desenho que não estão óbvias no código

**Monday**
- Dois níveis. **Macro**: o quadro geral de jobs do ano, de toda a produtora. **Micro**: um quadro só da ilha, com a
  etapa de cada vídeo. Mudar a etapa na ilha muda o Status no geral, e o contrário também.
- O objetivo é os editores se enxergarem e se alinharem, não a liderança microgerenciar. Não se mede tempo.
- Visões aprovadas por ele e pelo coordenador: **Meus**, **Ilha** (por pessoa), **Sem editor** (onde os dois repassam
  demanda) e **Todos**.
- O Status tem **dois donos** (fluxo desenhado pela coordenação): a **edição** marca Em andamento, Revisão interna e
  Link disponível; o **atendimento** marca Caiu, Stand by, Aguardando cliente, Em validação, Aprovado, Editar e
  Ajustar. Ele pediu **Editar e Ajustar separados** ("são coisas diferentes").
- "Entrar neste vídeo" virou **Começar tarefa**. "Repassar para" virou pôr e tirar qualquer pessoa, quantas quiser,
  inclusive ele mesmo: "tem que ser liberado pra fazer o que eu quiser".
- Para 2027: um quadro geral novo, o quadro da ilha ligado a ele e **quadros por projeto** para jobs grandes que não
  cabem no geral (com estrutura própria, servindo de consulta para a IA do MovID OS). Os por projeto não foram feitos.
- O plano do Monday da empresa não tem quadro privado: o quadro da ilha foi criado como compartilhável. Está vazio.
- Contas "só visualização" do Monday não conseguem mudar etapa nem status.

**Equipe**
- A **sigla** (códigos de aeroporto) identifica a **máquina**, a estação da ilha, não a pessoa. A pessoa pode logar
  de casa, em outra máquina. **Não ligar a sigla ao login** do Google nem do Monday. A configuração fica para depois.

**Agenda**
- Na conta da empresa o Google põe link do Meet em todo convite, até na festa. O link não diz que é reunião.
- **Reunião** é chamada (aviso com "Entrar na reunião"); **Presencial** tem endereço; **Evento** é data marcada (save
  the date, confraternização, folga, dia inteiro, três horas ou mais). Evento não oferece entrar nem gravar.
- Se a regra errar, um chip no item corrige, por série, só naquele computador.
- O aviso chega 5 minutos antes. O caso que ele citou: o alinhamento semanal em que o pessoal entra atrasado.
- O login pede só a agenda. E-mail é um pedido à parte e ainda não tem botão.

**Logar cartão**
- Nunca sobrescreve: arquivo igual vira "já logado", arquivo diferente com o mesmo nome para com erro.
- Grava como `.parcial`, confere relendo o destino e só então dá o nome final. Interrompido, oferece Retomar.
- Um cartão por vez. O pedido fica salvo para sobreviver a fechar o Orbit.

**Notificações**
- A bolinha é para incentivar a pessoa a abrir. A caixa tem de poder ficar limpa: tirar uma ou limpar tudo.

## 6. Instalador simples (o próximo passo grande)

Decidido por ele em 16/12:
1. **Um pacote de instalar**, sem Terminal e sem passo de desenvolvedor.
2. **Perfil por time**: a instalação pergunta se a pessoa é da ilha de edição, financeiro, comercial, atendimento ou
   dev, e já liga os módulos daquele time. Ilha: DaVinci ligado. Atendimento: DaVinci nem aparece de primeira.
3. **Voz**: só a escolha homem ou mulher. O instalador instala e configura o **modelo de voz local** junto.
4. **Cérebro da AVA**: **nada de chave de API da empresa para todos** (gasto em dólar). Cada pessoa liga o próprio
   Claude. Na ilha todos têm; no atendimento ainda estão implantando, e ele vai alinhar isso com o coordenador.
   Todos devem ter a assistente: "é o diferencial do app".
5. **Google Agenda** vinha antes do instalador. Está feito.

Proposta minha que ele viu e não contestou: três telas na primeira abertura (quem é você e o time; voz; contas do
time, um clique cada, dá para pular). Chave de API, modelo local, personalidade, atalho e cidade saem da instalação
e ficam numa área "Avançado". A tabela de quais módulos cada time vê é sugestão minha, não decisão dele.

**Não comece o instalador sem ele mandar.** A última pergunta minha foi essa e ele respondeu com outros pedidos.

## 7. O que ele pediu para agora

"Pegar tudo que a gente fez, compilar e fazer a versão de Windows", para continuar de casa nos dias 16 e 17/12.
A ordem está no CONTINUAR-NO-WINDOWS.md, item 5: subir, passar os testes, olhar cada aba, acertar o que quebrar.

Lembre: a branch `mac` **nunca rodou no Windows**. O Windows de casa tem a versão pessoal dele, mais antiga em
ferramentas da produtora. Ele disse que, com o Windows de pé, junta na `master` e compara o que falta de cada lado.

## 8. Pendências abertas

- Primeiro "Começar tarefa", pôr e tirar editor no Monday **real**: só com o OK dele.
- A conta "Freela" precisa existir no Monday (quem convida é ele ou o coordenador) e ser escolhida em Ajustes da
  equipe. A editora freela e outra pessoa da ilha ainda não existem na conta.
- Separar o rótulo "Editar/ Ajustar" no quadro de verdade (o Orbit entende os dois jeitos).
- Confirmar duas leituras minhas: etapa Enviado = Status "Link disponível"; "Editar" devolve o vídeo para Na fila.
- Primeiro cartão real na logagem, com ele olhando. Logagem no Windows (hoje a aba fica escondida).
- Outra pessoa entrar com o Google pelo próprio Orbit; segundo computador publicando na aba Equipe.
- Botão para liberar o e-mail no Google.
- Visão do Monday para o atendimento (a aba de hoje foi desenhada para a ilha).

**Para depois, quando ele pedir:** aba de mandar arquivo entre a equipe ("tipo AirDrop"), Kino Captions Pro dentro
da aba DaVinci, quadros por projeto, instalador do Mac com assinatura da Apple, tela de perfil com a sigla.

## 9. Lições desta sessão

- Efeito de janela não aparece no DevTools: conferir aparência e animação na **tela de verdade**.
- Ao testar módulo novo da ilha: ver fechada, abrindo sozinha e fixada, e conferir se o log não tem "Uncaught".
- Função de módulo da ilha não pode se chamar `live`, `start`, `mount`, `show`, `hide`, `onEvent` ou `onFriday` sem
  ser o gancho.
- Quando ele diz "não mudou nada", acredite e procure a causa fora de onde você estava olhando.
- Diga sempre o que **não** foi testado. Ele decide em cima disso.
