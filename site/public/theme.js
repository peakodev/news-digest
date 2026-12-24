// Runs before the first paint, so a saved theme does not flash.
try {
  const saved = localStorage.getItem('brekhunets-theme');
  if (saved === 'light' || saved === 'dark') document.documentElement.dataset.theme = saved;
} catch {}
