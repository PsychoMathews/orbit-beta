#!/bin/zsh
# Faz o Orbit (rodando da pasta do projeto) abrir sozinho quando você entra no Mac, sem janela de terminal.
#
#   zsh tools/abrir-no-login-mac.sh            instala e já abre
#   tools/abrir-no-login-mac.sh remover    desfaz
#
# Para que serve: `npm start` morre junto com o terminal e não volta depois de reiniciar. A versão instalada
# (empacotada) já se registra sozinha no login; isto é para quem roda da pasta, como no Mac de desenvolvimento.
#
# O que instala, tudo no disco do Mac (o projeto pode estar no servidor):
#   ~/Library/Application Support/Orbit Dev/abrir-orbit.sh   espera a pasta do projeto aparecer e abre o Orbit
#   ~/Library/LaunchAgents/br.com.movid.orbit.plist          chama o script acima no login
#   ~/Library/Logs/Orbit/login.log                           o que aconteceu em cada abertura
set -e

ROTULO="br.com.movid.orbit"
PLIST="$HOME/Library/LaunchAgents/$ROTULO.plist"
LOCAL="$HOME/Library/Application Support/Orbit Dev"
ABRIR="$LOCAL/abrir-orbit.sh"
LOGS="$HOME/Library/Logs/Orbit"
ALVO="gui/$(id -u)"
PROJ="${0:A:h:h}"   # a pasta do projeto: a de cima de tools/

# Tira o item de login e espera o macOS terminar de fechar o Orbit que ele abriu: registrar de novo antes disso falha.
tirar() {
  launchctl bootout "$ALVO/$ROTULO" 2>/dev/null || true
  for i in {1..40}; do launchctl print "$ALVO/$ROTULO" >/dev/null 2>&1 || return 0; sleep 0.5; done
}

if [[ "$1" == "remover" ]]; then
  tirar
  rm -f "$PLIST" "$ABRIR"
  echo "Removido: o Orbit não abre mais sozinho no login. (Se ele estava aberto por aqui, foi fechado.)"
  exit 0
fi

[[ -f "$PROJ/orbit/main.js" ]] || { echo "Não achei o Orbit em $PROJ/orbit"; exit 1; }
mkdir -p "$LOCAL" "$LOGS" "$HOME/Library/LaunchAgents"

cat > "$ABRIR" <<EOF
#!/bin/zsh
# Gerado por tools/abrir-no-login-mac.sh: abre o Orbit no login. Para desfazer: tools/abrir-no-login-mac.sh remover
PROJ="$PROJ"
echo "\$(date '+%Y-%m-%d %H:%M:%S') login: esperando \$PROJ"
# O projeto pode estar no servidor, que monta um pouco depois do login (ou só quando você conecta): espera até 1 h.
for i in {1..720}; do
  [[ -f "\$PROJ/orbit/main.js" && -f "\$PROJ/orbit/node_modules/electron/path.txt" ]] && break
  sleep 5
done
if [[ ! -f "\$PROJ/orbit/main.js" ]]; then
  echo "\$(date '+%Y-%m-%d %H:%M:%S') desisti: a pasta do projeto não apareceu em 1 h (servidor desconectado?)"
  exit 1
fi
cd "\$PROJ/orbit"
ELECTRON="\$PROJ/orbit/node_modules/electron/dist/\$(cat node_modules/electron/path.txt)"
ELECTRON="\${ELECTRON:A}"   # caminho real: se node_modules é atalho para o disco do Mac, abre de lá e não pela rede
echo "\$(date '+%Y-%m-%d %H:%M:%S') abrindo o Orbit"
# exec: o próprio Electron passa a ser o item de login. Assim as permissões do macOS (microfone, pasta de rede,
# acessibilidade) ficam no nome dele, e não no de um terminal.
exec "\$ELECTRON" .
EOF
chmod +x "$ABRIR"

# zsh -l: carrega o ~/.zprofile (Homebrew no PATH), que o bot usa para achar ffmpeg, node e o claude.
cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$ROTULO</string>
  <key>ProgramArguments</key>
  <array><string>/bin/zsh</string><string>-l</string><string>$ABRIR</string></array>
  <key>RunAtLoad</key><true/>
  <key>ProcessType</key><string>Interactive</string>
  <key>StandardOutPath</key><string>$LOGS/login.log</string>
  <key>StandardErrorPath</key><string>$LOGS/login.log</string>
</dict>
</plist>
EOF

tirar
launchctl bootstrap "$ALVO" "$PLIST"
echo "Pronto: o Orbit abre sozinho no login (e está abrindo agora)."
echo "Projeto: $PROJ"
echo "Registro: $LOGS/login.log"
