// Processo da tela 3D (holograma da assistente): o mesmo executável do Orbit, aberto com --sexta (main.js desvia para cá antes de tudo).
// Processo separado de propósito: o Orbit desliga a aceleração da placa de vídeo (a ilha transparente ficava preta em
// algumas NVIDIA) e o 3D precisa dela. Aqui a placa fica ligada, com pasta de dados própria (dois processos do Electron
// não podem dividir a mesma) e uma janela normal, que dá para pôr em tela cheia (F11) ou em outro monitor.
// A página é servida pelo protocolo sexta://app/ (módulos, .glb e o wasm do Draco funcionam como num site), e os dados
// vêm da ponte do bot (127.0.0.1:8788/orbit/...) pelo preload, igual à ilha.
const { app, BrowserWindow, ipcMain, protocol, shell } = require('electron');
const http = require('http');
const fs = require('fs');
const path = require('path');
const beta = require('../beta');

const PORT = Number(process.env.ORBIT_PORT || (beta.ON ? beta.PORT : 8788));
const RAIZ = __dirname;
const TIPOS = { '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css', '.json': 'application/json', '.wasm': 'application/wasm',
  '.glb': 'model/gltf-binary', '.png': 'image/png', '.jpg': 'image/jpeg', '.svg': 'image/svg+xml', '.txt': 'text/plain' };

app.setPath('userData', path.join(app.getPath('appData'), beta.ON ? 'Orbit Beta' : 'orbit', 'tela-3d'));
app.setName('Orbit tela 3D');
protocol.registerSchemesAsPrivileged([{ scheme: 'sexta', privileges: { standard: true, secure: true, supportFetchAPI: true, corsEnabled: true, stream: true } }]);

let win = null;
if (!app.requestSingleInstanceLock()) { app.quit(); return; }
app.on('second-instance', () => { if (win) { if (win.isMinimized()) win.restore(); win.show(); win.focus(); } });

function servir() {
  protocol.handle('sexta', async (req) => {
    const rel = decodeURIComponent(new URL(req.url).pathname).replace(/^\/+/, '') || 'index.html';
    const arq = path.resolve(RAIZ, rel);
    if (!arq.startsWith(RAIZ + path.sep) || /janela\.js$|preload\.js$/.test(arq)) return new Response('', { status: 404 });
    try {
      const corpo = await fs.promises.readFile(arq);
      return new Response(corpo, { headers: { 'Content-Type': TIPOS[path.extname(arq).toLowerCase()] || 'application/octet-stream', 'Cache-Control': 'no-cache' } });
    } catch { return new Response('', { status: 404 }); }
  });
}

// ---------- Ponte do bot ----------
function ponte(p, corpo) {
  return new Promise((ok) => {
    const dados = corpo === undefined ? null : Buffer.from(JSON.stringify(corpo));
    const req = http.request({ host: '127.0.0.1', port: PORT, path: p, method: dados ? 'POST' : 'GET', timeout: 25000,
      headers: { 'X-Orbit': '1', ...(dados ? { 'Content-Type': 'application/json', 'Content-Length': dados.length } : {}) } }, (res) => {
      let out = ''; res.setEncoding('utf8'); res.on('data', (c) => { out += c; });
      res.on('end', () => { try { ok(JSON.parse(out)); } catch { ok({ erroPonte: `resposta inválida (${res.statusCode})` }); } });
    });
    req.on('timeout', () => req.destroy(new Error('demorou demais')));
    req.on('error', (e) => ok({ erroPonte: `a Friday não respondeu (${e.message})` }));
    req.end(dados || undefined);
  });
}
ipcMain.handle('sexta:get', (_e, p) => (typeof p === 'string' && p.startsWith('/orbit/') ? ponte(p) : { erroPonte: 'rota não permitida' }));
// POST só para falar com ela e controlar a mídia (nada de ferramentas, arquivos ou configurações)
ipcMain.handle('sexta:post', (_e, p, corpo) => (typeof p === 'string' && /^\/orbit\/(ask|trigger|confirm|sexta\/gosto|sexta\/marcas|media\/[a-z_]+)$/.test(p) ? ponte(p, corpo || {}) : { erroPonte: 'rota não permitida' }));

// O "hello" (estado e nome da assistente) chega logo ao conectar, às vezes antes de a página carregar: fica guardado
// e vai de novo quando ela (re)carrega.
const guardados = {};
function enviar(ev) {
  if (ev.type === 'hello' || ev.type === 'ponte') guardados[ev.type] = ev;
  if (ev.type === 'state' && guardados.hello) guardados.hello = { ...guardados.hello, state: ev.state };
  if (win && !win.isDestroyed() && !win.webContents.isLoading()) win.webContents.send('sexta:evento', ev);
}
let tentando = false;
function eventos() {
  const req = http.get({ host: '127.0.0.1', port: PORT, path: '/orbit/events', headers: { 'X-Orbit': '1' } }, (res) => {
    if (res.statusCode !== 200) { res.resume(); return deNovo(); }
    enviar({ type: 'ponte', ok: true });
    let buf = ''; res.setEncoding('utf8');
    res.on('data', (chunk) => {
      buf += chunk; let i;
      while ((i = buf.indexOf('\n\n')) >= 0) {
        const bloco = buf.slice(0, i); buf = buf.slice(i + 2);
        for (const l of bloco.split('\n')) if (l.startsWith('data: ')) { try { enviar(JSON.parse(l.slice(6))); } catch {} }
      }
    });
    res.on('end', deNovo); res.on('error', deNovo);
  });
  req.on('error', deNovo);
  req.setTimeout(40000, () => req.destroy());   // o servidor manda ping a cada 15 s
}
function deNovo() {
  if (tentando) return; tentando = true; enviar({ type: 'ponte', ok: false });
  setTimeout(() => { tentando = false; eventos(); }, 3000);
}

function abrir() {
  win = new BrowserWindow({
    width: 1440, height: 900, minWidth: 360, minHeight: 560, title: 'Tela 3D', backgroundColor: '#04050a', autoHideMenuBar: true, show: false,
    icon: app.isPackaged ? undefined : path.join(RAIZ, '..', 'build-assets', 'icon.png'),
    webPreferences: { preload: path.join(RAIZ, 'preload.js'), backgroundThrottling: true },
  });
  win.loadURL('sexta://app/index.html' + (process.env.SEXTA_CENA ? `#cena=${process.env.SEXTA_CENA}` : ''));
  win.once('ready-to-show', () => win.show());
  win.webContents.on('did-finish-load', () => { for (const ev of Object.values(guardados)) win.webContents.send('sexta:evento', ev); });
  win.webContents.on('will-navigate', (e) => e.preventDefault());
  win.webContents.setWindowOpenHandler(({ url }) => { if (/^https:\/\//.test(url)) shell.openExternal(url); return { action: 'deny' }; });
  win.webContents.on('before-input-event', (_e, i) => {
    if (i.type !== 'keyDown') return;
    if (i.key === 'F11') win.setFullScreen(!win.isFullScreen());
    if (i.key === 'Escape' && win.isFullScreen()) win.setFullScreen(false);
    if (i.key === 'F12' || (i.control && i.shift && i.key.toLowerCase() === 'i')) win.webContents.toggleDevTools();
    if (i.key === 'F5' || (i.control && i.key.toLowerCase() === 'r')) win.webContents.reload();
  });
  win.webContents.on('render-process-gone', (_e, d) => { console.error('Tela 3D: a página caiu', d.reason); setTimeout(() => win && !win.isDestroyed() && win.reload(), 1500); });
  win.on('closed', () => { win = null; });
}

app.whenReady().then(() => { servir(); eventos(); abrir(); });
app.on('window-all-closed', () => app.quit());
