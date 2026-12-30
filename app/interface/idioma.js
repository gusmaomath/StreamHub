// Traduz a tela enquanto ela é montada: o português do código é a chave de DIC.
// Elementos com data-nao guardam texto da pessoa (nomes de perfil, pastas) e ficam como estão.
(() => {
  document.documentElement.lang = {pt:'pt-BR', en:'en', es:'es'}[IDIOMA];
  if (IDIOMA === 'pt') return;
  const moldes = Object.keys(DIC).filter(k => k.includes('{}')).sort((a, b) => b.length - a.length).map(k => [
    new RegExp('^' + k.split('{}').map(p => p.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('([\\s\\S]*?)') + '$'), DIC[k]]);
  const prontos = new Set(Object.values(DIC));
  window.semTraducao = new Set();
  function t(texto) {
    const chave = texto.replace(/\s+/g, ' ').trim();
    if (!chave) return texto;
    let novo = DIC[chave];
    if (novo === undefined) for (const [re, modelo] of moldes) {
      const m = chave.match(re);
      if (m) { let n = 1; novo = modelo.replace(/\{\}/g, () => { const g = m[n++]; return DIC[g] ?? g; }); break; }
    }
    if (novo === undefined) { if (!prontos.has(chave) && /[A-Za-zÀ-ú]{3}/.test(chave)) semTraducao.add(chave); return texto; }
    return texto.match(/^\s*/)[0] + novo + texto.match(/\s*$/)[0];
  }
  const ATRIBUTOS = ['title', 'placeholder', 'aria-label'];
  const fora = e => e.closest('script,style,textarea,[data-nao]');
  function traduz(no) {
    if (no.nodeType === 3) {
      if (!no.parentElement || fora(no.parentElement)) return;
      const novo = t(no.nodeValue);
      if (novo !== no.nodeValue) no.nodeValue = novo;
    } else if (no.nodeType === 1) {
      if (no.closest('script,style,[data-nao]')) return;
      for (const a of ATRIBUTOS) if (no.hasAttribute(a)) {
        const antes = no.getAttribute(a), novo = t(antes);
        if (novo !== antes) no.setAttribute(a, novo);
      }
      if (no.tagName !== 'TEXTAREA') for (const filho of no.childNodes) traduz(filho);
    }
  }
  new MutationObserver(mudancas => {
    for (const m of mudancas) m.type === 'childList' ? m.addedNodes.forEach(traduz) : traduz(m.target);
  }).observe(document.documentElement, {childList:true, subtree:true, characterData:true, attributes:true, attributeFilter:ATRIBUTOS});
})();
