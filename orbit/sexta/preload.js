// Ponte da tela 3D (PC): só leitura das rotas /orbit/ do bot e os eventos ao vivo. Ver janela.js.
const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('sextaPonte', {
  get: (p) => ipcRenderer.invoke('sexta:get', p),
  post: (p, corpo) => ipcRenderer.invoke('sexta:post', p, corpo),
  onEvento: (fn) => ipcRenderer.on('sexta:evento', (_e, ev) => fn(ev)),
});
