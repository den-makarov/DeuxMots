try {
  const { mountApp } = await import('./app.js');
  if (document.documentElement.dataset.source === 'api') {
    const { apiProvider } = await import('./provider.js');
    const provider = await apiProvider();
    // Sign-in returns here with the group that was requested before.
    const requested = new globalThis.URLSearchParams(globalThis.location.search).get('group');
    if (requested) globalThis.history.replaceState(null, '', globalThis.location.pathname);
    mountApp(document, provider.data, provider, requested);
    if (provider.data.viewer === 'learner') {
      // Signing out in another tab must also remove the private cards that are open here.
      const check = async () => {
        if (document.visibilityState !== 'visible') return;
        try {
          if (!await provider.signedIn()) globalThis.location.reload();
        } catch { /* The server is unreachable. Keep practicing. */ }
      };
      document.addEventListener('visibilitychange', check);
      globalThis.addEventListener('pageshow', event => { if (event.persisted) check(); });
    }
  } else {
    const { dictionaries } = await import('./dictionaries.generated.js');
    mountApp(document, dictionaries);
  }
} catch {
  const error = document.getElementById('error');
  error.textContent = 'The flashcards could not be loaded. Please reload the page or contact the administrator.';
  error.hidden = false;
  document.getElementById('coverage').textContent = '';
  document.getElementById('practice').setAttribute('aria-busy', 'false');
  for (const id of ['language', 'group', 'reveal', 'next']) document.getElementById(id).disabled = true;
  document.getElementById('flashcard').hidden = true;
  document.getElementById('card-reference').hidden = true;
}
