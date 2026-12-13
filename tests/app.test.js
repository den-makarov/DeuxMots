import test from 'node:test';
import assert from 'node:assert/strict';
import { mountApp } from '../src/app.js';

function page() {
  const elements = {};
  function element() {
    return {
      hidden: false, disabled: false, textContent: '', value: '', events: {}, attributes: {}, children: [],
      addEventListener(name, callback) { this.events[name] = callback; },
      setAttribute(name, value) { this.attributes[name] = value; },
      removeAttribute(name) { delete this[name]; },
      replaceChildren() { this.children = []; },
      append(child) { this.children.push(child); }
    };
  }
  return { elements, document: {
    getElementById(id) { return elements[id] ||= element(); },
    createElement() { return element(); }
  } };
}
const data = {
  groups: [{ id: 'a', title: 'First', available: 2, incomplete: 1 }, { id: 'b', title: 'Second', available: 1 }, { id: 'c', title: 'Empty', available: 0 }],
  english: [{ id: 'en:1', groupId: 'a', prompt: 'hello', meaning: 'A greeting.', equivalent: 'bonjour', example: 'Hello, Sam!' },
    { id: 'en:2', groupId: 'a', prompt: 'bye', meaning: 'A farewell.', equivalent: 'au revoir', example: 'Bye, Sam!' },
    { id: 'en:3', groupId: 'b', prompt: 'cat', meaning: 'An animal.', equivalent: 'chat', example: 'The cat sleeps.' }],
  frenchGroups: [{ id: 'f1', title: 'Greetings', available: 1 }, { id: 'f2', title: 'Animals', available: 1, incomplete: 2 }, { id: 'f3', title: 'Empty', available: 0 }],
  french: [{ id: 'fr:1', groupId: 'f1', prompt: 'merci', equivalent: 'thank you', example: 'Merci beaucoup.' },
    { id: 'fr:2', groupId: 'f2', prompt: 'chat', equivalent: 'cat', example: 'Le chat dort.' }],
  coverage: { french: { incomplete: 0, duplicates: 0 } }
};

test('English groups filter the deck, reset answers, and exclude empty groups', () => {
  const { document, elements: e } = page();
  mountApp(document, data);
  assert.equal(e.language.value, 'en');
  assert.equal(e.language.disabled, false);
  assert.equal(e.practice.attributes['aria-busy'], 'false');
  assert.match(e['card-reference'].textContent, /^Word reference: EN:/);
  assert.equal(e.group.value, 'a');
  assert.equal(e.group.children.length, 2);
  assert.equal(e.answer.hidden, true);
  assert.match(e.coverage.textContent, /2 words available · 1 entry/);
  e.reveal.events.click();
  assert.equal(e.answer.hidden, false);
  assert.equal(e.reveal.attributes['aria-expanded'], 'true');
  assert.ok(e.example.textContent);
  const first = e['prompt-word'].textContent;
  e.next.events.click();
  assert.notEqual(e['prompt-word'].textContent, first);
  assert.equal(e.answer.hidden, true);
  e.group.value = 'b';
  e.group.events.change();
  assert.equal(e['prompt-word'].textContent, 'cat');
  assert.equal(e.answer.hidden, true);
  assert.match(e.dictionary.href, /q=cat$/);
  assert.equal(e['prompt-ipa'].hidden, true);
});

test('French groups filter cards and returning to English selects the first group', () => {
  const { document, elements: e } = page();
  mountApp(document, data);
  e.group.value = 'b';
  e.language.value = 'fr';
  e.language.events.change();
  assert.equal(e['group-control'].hidden, false);
  assert.equal(e['group-label'].textContent, 'FRENCH GROUP');
  assert.equal(e.group.children.length, 2);
  assert.equal(e.group.value, 'f1');
  assert.equal(e['prompt-word'].textContent, 'merci');
  assert.equal(e['prompt-word'].lang, 'fr');
  assert.equal(e['answer-word'].textContent, 'thank you');
  assert.equal(e.dictionary.hidden, false);
  assert.equal(e.dictionary.href, 'https://www.larousse.fr/dictionnaires/francais/merci');
  assert.equal(e['equivalent-block'].hidden, true);
  e.reveal.events.click();
  assert.equal(e.answer.hidden, false);
  e.group.value = 'f2';
  e.group.events.change();
  assert.equal(e['prompt-word'].textContent, 'chat');
  assert.equal(e.answer.hidden, true);
  assert.match(e.coverage.textContent, /1 word available · 2 entries not ready/);
  e.next.events.click();
  assert.equal(e['prompt-word'].textContent, 'chat');
  e.language.value = 'en';
  e.language.events.change();
  assert.equal(e.group.value, 'a');
  assert.equal(e['group-control'].hidden, false);
  assert.equal(e.answer.hidden, true);
});

test('empty languages disable card actions and can recover by switching mode', () => {
  const { document, elements: e } = page();
  mountApp(document, { ...data, french: [], frenchGroups: [] });
  e.language.value = 'fr';
  e.language.events.change();
  assert.equal(e.empty.hidden, false);
  assert.equal(e.flashcard.hidden, true);
  assert.equal(e.reveal.disabled, true);
  assert.equal(e.next.disabled, true);
  e.language.value = 'en';
  e.language.events.change();
  assert.equal(e.empty.hidden, true);
  assert.equal(e.next.disabled, false);
});

test('invalid bundles display an error', () => {
  const { document, elements: e } = page();
  mountApp(document, null);
  assert.equal(e.error.hidden, false);
  assert.match(e.error.textContent, /invalid/);
  assert.equal(e.reveal.disabled, true);
});


test('unavailable English can recover by selecting French and optional fields stay concealed', () => {
  const { document, elements: e } = page();
  mountApp(document, { ...data, groups: [], english: [] });
  assert.equal(e.empty.hidden, false);
  assert.equal(e.reveal.disabled, true);
  assert.equal(e.language.disabled, false);
  e.language.value = 'fr';
  e.language.events.change();
  assert.equal(e.empty.hidden, true);
  assert.equal(e['card-reference'].textContent, 'Word reference: FR:1');
  assert.equal(e['meaning-extra'].hidden, true);
  assert.equal(e['explanation-fr'].hidden, true);
});

test('French pronunciation and reviewed dictionary links are shown when supplied', () => {
  const { document, elements: e } = page();
  mountApp(document, { ...data, french: [{ ...data.french[0], ipa: 'mɛʁsi', dictionaryUrl: 'https://www.larousse.fr/dictionnaires/francais/merci/50583' }] });
  e.language.value = 'fr';
  e.language.events.change();
  assert.equal(e['prompt-ipa'].hidden, false);
  assert.equal(e['prompt-ipa'].textContent, '/mɛʁsi/');
  assert.equal(e.dictionary.hidden, false);
  assert.equal(e.dictionary.href, 'https://www.larousse.fr/dictionnaires/francais/merci/50583');
  assert.equal(e['dictionary-name'].textContent, 'Larousse');
});

test('English IPA is displayed and French lookup encodes the whole prompt', () => {
  const { document, elements: e } = page();
  mountApp(document, { ...data,
    groups: [data.groups[1]],
    english: [{ ...data.english[2], ipa: 'kæt' }],
    french: [{ ...data.french[0], prompt: 'café au lait' }]
  });
  assert.equal(e['prompt-ipa'].textContent, '/kæt/');
  assert.equal(e['prompt-ipa'].hidden, false);
  e.language.value = 'fr';
  e.language.events.change();
  assert.equal(e['prompt-ipa'].hidden, true);
  assert.equal(e.dictionary.href, 'https://www.larousse.fr/dictionnaires/francais/caf%C3%A9%20au%20lait');
});
