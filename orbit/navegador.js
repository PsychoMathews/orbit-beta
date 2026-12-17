// Em qual navegador o Orbit abre os links (Monday, reunião, arquivo do Drive).
// Sem escolha, vale o navegador padrão do sistema. Com escolha (Configurações > Ilha), abre naquele, se estiver
// instalado; se não estiver mais, volta ao padrão em vez de falhar calado.
const fs = require('fs');
const os = require('os');
const path = require('path');
const { spawn } = require('child_process');

const MAC = process.platform === 'darwin';
const env = process.env;
const PF = [env.ProgramFiles, env['ProgramFiles(x86)'], env.LOCALAPPDATA].filter(Boolean);

// win: caminho do programa a partir de Arquivos de Programas ou de AppData\Local. mac: nome do app em Aplicativos.
const LISTA = [
  { id: 'chrome', nome: 'Google Chrome', win: ['Google/Chrome/Application/chrome.exe'], mac: 'Google Chrome' },
  { id: 'opera', nome: 'Opera', win: ['Programs/Opera/opera.exe', 'Opera/opera.exe'], mac: 'Opera' },
  { id: 'operagx', nome: 'Opera GX', win: ['Programs/Opera GX/opera.exe', 'Opera GX/opera.exe'], mac: 'Opera GX' },
  { id: 'firefox', nome: 'Firefox', win: ['Mozilla Firefox/firefox.exe'], mac: 'Firefox' },
  { id: 'brave', nome: 'Brave', win: ['BraveSoftware/Brave-Browser/Application/brave.exe'], mac: 'Brave Browser' },
  { id: 'arc', nome: 'Arc', win: [], mac: 'Arc' },
  { id: 'safari', nome: 'Safari', win: [], mac: 'Safari' },
  { id: 'edge', nome: 'Microsoft Edge', win: ['Microsoft/Edge/Application/msedge.exe'], mac: 'Microsoft Edge' },
];

function caminho(b) {
  const tenta = MAC
    ? ['/Applications', path.join(os.homedir(), 'Applications')].map((d) => path.join(d, b.mac + '.app'))
    : b.win.flatMap((rel) => PF.map((raiz) => path.join(raiz, rel)));
  return tenta.find((p) => { try { return fs.existsSync(p); } catch { return false; } }) || '';
}

/** Navegadores instalados neste computador: [{id, nome}]. */
function instalados() {
  return LISTA.filter((b) => caminho(b)).map(({ id, nome }) => ({ id, nome }));
}

/** Abre o link no navegador escolhido. Devolve o nome do navegador usado, ou '' quando caiu no padrão do sistema. */
function abrir(url, id, padrao) {
  const b = id && LISTA.find((x) => x.id === id), onde = b ? caminho(b) : '';
  if (!onde) { padrao(url); return ''; }
  try {
    // O link vai como argumento, sem passar por shell: nada do que estiver nele é interpretado como comando.
    const p = MAC ? spawn('open', ['-a', onde, url], { detached: true, stdio: 'ignore' })
      : spawn(onde, [url], { detached: true, stdio: 'ignore' });
    p.on('error', () => padrao(url));
    p.unref();
    return b.nome;
  } catch { padrao(url); return ''; }
}

module.exports = { instalados, abrir };
