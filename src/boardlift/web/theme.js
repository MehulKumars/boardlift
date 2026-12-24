// Runs before the first paint, so the page never flashes in the wrong colours. "auto" follows the system.
(() => {
  const dark = matchMedia('(prefers-color-scheme: dark)');
  const read = () => { try { return localStorage.getItem('theme') || 'auto'; } catch { return 'auto'; } };
  const set = () => { const t = read(); document.documentElement.dataset.theme = t === 'auto' ? (dark.matches ? 'dark' : 'light') : t; };
  dark.addEventListener('change', set);
  set();
})();
