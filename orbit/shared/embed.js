// Páginas que abrem num quadro dentro da ilha (Configurações, Pastas) usam a ponte da própria ilha.
// O preload do Electron não é confiável dentro de quadros: ele chega de forma assíncrona, às vezes depois dos
// scripts da página e às vezes nunca, e a página morria na primeira linha com `window.orbit` vazio.
// Numa janela própria (Configurações abertas à parte) a ponte já existe e este script não faz nada.
// Tem de vir antes do script da página.
if (!window.orbit && window.parent !== window) {
  try { window.orbit = window.parent.orbit; } catch { /* quadro de outra origem: fica sem ponte */ }
}
