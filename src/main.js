try {
  const { mountApp } = await import('./app.js');
  if (document.documentElement.dataset.source === 'api') {
    const { apiProvider } = await import('./provider.js');
    const provider = await apiProvider();
    mountApp(document, provider.data, provider);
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
