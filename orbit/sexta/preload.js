// Ponte da tela Sexta-feira (PC): só leitura das rotas /orbit/ do bot e os eventos ao vivo. Ver janela.js.
const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('sextaPonte', {
  get: (p) => ipcRenderer.invoke('sexta:get', p),
  onEvento: (fn) => ipcRenderer.on('sexta:evento', (_e, ev) => fn(ev)),
});
