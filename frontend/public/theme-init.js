// Applies the saved theme before first paint (no flash of the wrong theme). Mirrors applyTheme() in src/state.tsx.
// Kept as an external file so the nginx CSP (script-src 'self') does not need 'unsafe-inline'.
try {
  if (localStorage.getItem('wfstudio_theme') === 'dark') {
    document.documentElement.classList.add('dark')
    document.documentElement.style.colorScheme = 'dark'
  }
} catch (e) { /* storage unavailable: default light theme */ }
