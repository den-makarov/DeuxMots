import test from 'node:test';
import assert from 'node:assert/strict';

// Exercise the actual UI module with the small DOM surface it uses.
test('reveal, next, and direction changes update both languages and dictionary links', async () => {
  const ids = ['direction', 'reveal', 'next', 'prompt-language', 'answer-language', 'prompt-word', 'prompt-ipa', 'answer-word', 'answer-ipa', 'dictionary', 'dictionary-name', 'answer', 'hint', 'error', 'flashcard'];
  const elements = Object.fromEntries(ids.map(id => [id, {
    hidden: false, disabled: false, textContent: '', value: '', events: {},
    addEventListener(name, callback) { this.events[name] = callback; }
  }]));
  elements.direction.value = 'en-fr';
  globalThis.document = { getElementById: id => elements[id] };
  try {
    await import('../src/app.js');
    assert.equal(elements['prompt-language'].textContent, 'ENGLISH');
    assert.equal(elements.answer.hidden, true);
    elements.reveal.events.click();
    assert.equal(elements.answer.hidden, false);
    assert.equal(elements['dictionary-name'].textContent, 'Oxford Dictionary');
    assert.match(elements.dictionary.href, /^https:\/\/www\.oxfordlearnersdictionaries\.com\//);
    elements.next.events.click();
    assert.equal(elements.answer.hidden, true);
    assert.equal(elements.reveal.disabled, false);
    elements.direction.value = 'fr-en';
    elements.direction.events.change();
    assert.equal(elements['prompt-language'].textContent, 'FRANÇAIS');
    assert.equal(elements['answer-language'].textContent, 'ENGLISH');
    assert.equal(elements.answer.hidden, true);
    elements.reveal.events.click();
    assert.equal(elements['dictionary-name'].textContent, 'Larousse');
    assert.match(elements.dictionary.href, /^https:\/\/www\.larousse\.fr\/dictionnaires\/francais\//);
    assert.match(elements['prompt-ipa'].textContent, /^\/.+\/$/);
    assert.match(elements['answer-ipa'].textContent, /^\/.+\/$/);
  } finally {
    delete globalThis.document;
  }
});
