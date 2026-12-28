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
    getElementById(id) { return elements[id] ||= { ...element(), id }; },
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

test('API rapid switching discards stale responses and failed groups hide old cards', async () => {
  const { document, elements: e } = page();
  const pending = [];
  const provider = { cards: id => new Promise((resolve, reject) => pending.push({ id, resolve, reject })) };
  mountApp(document, { ...data, english: [], french: [] }, provider);
  assert.equal(e.flashcard.hidden, true);
  assert.equal(e.reveal.disabled, true);
  e.group.value = 'b';
  const switched = e.group.events.change();
  pending[1].resolve([data.english[2]]);
  await switched;
  assert.equal(e['prompt-word'].textContent, 'cat');
  pending[0].resolve([data.english[0]]);
  await new Promise(resolve => globalThis.setTimeout(resolve, 0));
  assert.equal(e['prompt-word'].textContent, 'cat');
  e.group.value = 'a';
  const failed = e.group.events.change();
  pending[2].reject(new Error('Unavailable'));
  await failed;
  assert.equal(e.flashcard.hidden, true);
  assert.equal(e.retry.hidden, false);
  assert.equal(e.reveal.attributes['aria-expanded'], 'false');
  assert.equal(e['practice-caption'].textContent, 'First');
  assert.equal(e.language.disabled, false);
  assert.equal(e.reveal.disabled, true);
});

test('accepted details stay behind reveal and collapse on next', () => {
  const { document, elements: e } = page();
  mountApp(document, { ...data, groups: [data.groups[1]], english: [{ ...data.english[2], details: [
    { scope: 'alternative', text: 'A different sense', attribution: 'Fixture', license: 'Test', source: 'https://example.org' }
  ] }] });
  assert.equal(e.answer.hidden, true);
  assert.equal(e['more-details'].hidden, false);
  assert.match(e['details-content'].children[0].textContent, /Alternative meaning/);
  e.reveal.events.click();
  assert.equal(e.answer.hidden, false);
  e['more-details'].open = true;
  e.next.events.click();
  assert.equal(e['more-details'].open, false);
  assert.equal(e.answer.hidden, true);
});

test('audio failures are optional and playback stops on next and group change', async () => {
  const { document, elements: e } = page();
  const previous = globalThis.Audio;
  const players = [];
  globalThis.Audio = class {
    constructor() { this.paused = false; players.push(this); }
    addEventListener() {}
    async play() { throw new Error('Unavailable'); }
    pause() { this.paused = true; }
  };
  try {
    mountApp(document, { ...data, groups: [data.groups[1]], english: [
      { ...data.english[2], audio: { path: 'media/test.ogg', dialect: 'Test dialect' } }
    ] });
    await e['play-audio'].events.click();
    assert.equal(e['audio-status'].hidden, false);
    assert.equal(e.next.disabled, false);
    assert.equal(e.answer.hidden, true);
    e.next.events.click();
    assert.equal(players[0].paused, true);
    assert.equal(e['audio-status'].hidden, true);
    await e['play-audio'].events.click();
    e.language.value = 'fr';
    e.language.events.change();
    assert.equal(players[1].paused, true);
    assert.equal(e['play-audio'].hidden, true);
  } finally {
    globalThis.Audio = previous;
  }
});

test('legacy English shows its course path without redundant selectors', () => {
  const { document, elements: e } = page();
  mountApp(document, data);
  assert.equal(e['course-path'].textContent, 'English › Pre-intermediate › Words');
  assert.ok(e['level-control'].hidden && e['type-control'].hidden);
  e.language.value = 'fr';
  e.language.events.change();
  assert.ok(e['course-path'].hidden);
  assert.equal(e.group.value, 'f1');
});

test('levels scope units and keep the current type when possible', () => {
  const { document, elements: e } = page();
  const groups = [
    ['elementary', 'words'], ['pre-intermediate', 'words'], ['pre-intermediate', 'idioms'],
    ['advanced', 'idioms'], ['advanced', 'words'], ['upper-intermediate', 'words']
  ].map(([levelId, typeId], i) => ({ levelId, typeId, title: 'Unit 1', id: String(i), available: i === 5 ? 0 : 1 }));
  const options = ids => ids.map(id => ({ id, title: id }));
  const curriculum = { levels: options(['elementary', 'pre-intermediate', 'upper-intermediate', 'advanced']),
    types: options(['words', 'idioms']), levelId: 'pre-intermediate', typeId: 'words' };
  const english = groups.slice(0, 5).map(g => ({ ...data.english[0], groupId: g.id, id: 'en:' + g.id, prompt: g.id }));
  mountApp(document, { ...data, groups, curriculum, english });
  assert.equal(e.level.children.length, 3);
  assert.equal(e.group.children.length, 1);
  assert.equal(e.group.value, '1');
  e.reveal.events.click();
  e.type.value = 'idioms';
  e.type.events.change();
  assert.equal(e['prompt-word'].textContent, '2');
  assert.ok(e.answer.hidden);
  e.level.value = 'advanced';
  e.level.events.change();
  assert.equal(e.group.value, '3');
  e.level.value = 'elementary';
  e.level.events.change();
  assert.equal(e.type.value, 'words');
  assert.ok(e['type-control'].hidden);
  assert.equal(e.group.value, '0');
  e.language.value = 'fr';
  e.language.events.change();
  assert.ok(e['level-control'].hidden && e['type-control'].hidden);
  e.language.value = 'en';
  e.language.events.change();
  assert.equal(e.group.value, '1');
});

test('review groups shuffle all batches together and retain missing meanings', () => {
  const { document, elements: e } = page();
  const curriculum = { levels: ['elementary', 'pre-intermediate'].map(id => ({ id, title: id })),
    types: [{ id: 'words', title: 'Words' }], levelId: 'pre-intermediate', typeId: 'words' };
  const groups = [...data.groups, { id: 'review', levelId: 'elementary', title: 'First', available: 2, batches: ['one', 'two'] },
    { id: 'other', levelId: 'elementary', title: 'Second', available: 1, batches: ['three'] }];
  const drafts = ['one', 'two', 'three'].map((batch, i) => ({
    id: 'en:elementary:' + i, batch, prompt: batch, groupId: i === 2 ? 'other' : 'review',
    meaning: i ? 'Candidate' : '', equivalent: '', proposed: i ? ['meaning'] : [], network: ['ipa']
  }));
  mountApp(document, { ...data, curriculum, groups, english: [...data.english, ...drafts] });
  assert.equal(e.level.value, 'pre-intermediate');
  e.level.value = 'elementary';
  e.level.events.change();
  assert.equal(e.batch, undefined);
  assert.match(e.coverage.textContent, /^2 words available/);
  const seen = new Set();
  for (let i = 0; i < 2; i++) {
    assert.ok(e.answer.hidden);
    const prompt = e['prompt-word'].textContent;
    seen.add(prompt);
    e.reveal.events.click();
    if (prompt === 'one') {
      assert.match(e['answer-word'].textContent, /pending/);
      assert.match(e['review-note'].textContent, /Needs research · IPA/);
    } else {
      assert.match(e['review-note'].textContent, /Suggested · meaning/);
    }
    e.next.events.click();
  }
  assert.deepEqual(seen, new Set(['one', 'two']));
  e.group.value = 'other';
  e.group.events.change();
  assert.equal(e['prompt-word'].textContent, 'three');
  e.language.value = 'fr';
  e.language.events.change();
  assert.ok(e['review-note'].hidden);
  assert.equal(e['prompt-word'].textContent, 'merci');
});

test('alternative senses stay with their own examples and clear on group changes', () => {
  const { document, elements: e } = page();
  const alternatives = [{ pos: 'verb', meaning: 'To guide.', equivalent: 'guider', example: 'Guide the visitors.' },
    { pos: 'noun', meaning: 'A handbook.' }];
  mountApp(document, { ...data, english: data.english.map(c => c.groupId === 'a' ? { ...c, alternatives } : c) });
  assert.ok(e.answer.hidden);
  e.reveal.events.click();
  assert.equal(e['other-meanings'].hidden, false);
  const [first, second] = e['sense-list'].children;
  assert.deepEqual(first.children.map(x => x.textContent), ['verb · To guide.', 'guider', 'Guide the visitors.']);
  assert.equal(first.children[1].lang, 'fr');
  assert.equal(second.children.length, 1);
  e.group.value = 'b';
  e.group.events.change();
  assert.ok(e.answer.hidden && e['other-meanings'].hidden);
  assert.equal(e['sense-list'].children.length, 0);
});

test('group ranges count playable groups and reset when switching languages', () => {
  const { document, elements: e } = page();
  const groups = Array.from({ length: 19 }, (_, i) => ({ id: String(i), title: `Topic ${i}`, available: 1 }));
  const english = groups.map(g => ({ ...data.english[0], groupId: g.id, prompt: g.title }));
  mountApp(document, { ...data, groups: [...data.groups, ...groups], english: [...data.english, ...english] });
  const range = e['group-page'];
  assert.equal(e['group-page-control'].hidden, false);
  assert.deepEqual(range.children.map(item => item.textContent), ['1–10 · First', '11–20 · Topic 8', '21 · Topic 18']);
  assert.equal(e.group.children.length, 10);
  e.reveal.events.click();
  range.value = '10';
  range.events.change();
  assert.equal(e.answer.hidden, true);
  assert.equal(e['prompt-word'].textContent, 'Topic 8');
  assert.equal(e.group.children.length, 10);
  range.value = '20';
  range.events.change();
  assert.equal(e.group.children.length, 1);
  assert.equal(e['prompt-word'].textContent, 'Topic 18');
  e.language.value = 'fr';
  e.language.events.change();
  assert.equal(e['group-page-control'].hidden, true);
  assert.equal(e.group.value, 'f1');
  e.language.value = 'en';
  e.language.events.change();
  assert.equal(range.value, '0');
  assert.equal(e.group.value, 'a');
});

test('verified review cards star the items that need confirmation', () => {
  const { document, elements: e } = page();
  const label = 'AI-suggested, needs confirmation';
  const card = (id, groupId, verification, unconfirmed) => ({ id, groupId, verification, unconfirmed, proposed: ['meaning'], network: [], batch: 'b',
    prompt: id, meaning: 'Meaning', equivalent: 'mot', example: '', ipa: '' });
  const groups = [{ id: 'a', title: 'A', available: 1, batches: ['b'], verification: { agreed: 1 } },
    { id: 'c', title: 'C', available: 1, batches: ['b'], verification: { [label]: 1 } }];
  mountApp(document, { ...data, groups, english: [card('one', 'a', 'agreed', []), card('two', 'c', label, ['equivalent'])] });
  assert.equal(e['prompt-language'].textContent, 'ENGLISH');
  assert.ok(e.verification.hidden);
  assert.ok(e['translate-block'].hidden);
  assert.ok(e['review-note'].hidden);
  assert.equal(e.equivalent.textContent, 'mot');
  assert.equal(e.coverage.textContent, '1 word available');
  assert.doesNotMatch(e.level.children.map(option => option.textContent).join(), /review/);
  e.group.value = 'c';
  e.group.events.change();
  assert.equal(e['prompt-language'].textContent, 'ENGLISH');
  assert.ok(e.answer.hidden);
  e.reveal.events.click();
  assert.ok(!e.answer.hidden);
  assert.ok(!e.verification.hidden);
  assert.equal(e.verification.textContent, `* ${label}`);
  assert.equal(e.equivalent.textContent, 'mot *');
  assert.ok(!e['translate-block'].hidden);
  assert.equal(e.translate.href, 'https://translate.google.com/?sl=fr&tl=en&op=translate&text=mot');
  assert.equal(e['answer-word'].textContent, 'Meaning');
});

test('Oxford links appear for single words only', () => {
  for (const [prompt, query] of [['cat', 'cat'], ['well-known', 'well-known'], ['the Internet', 'Internet'],
    ['carry out', null], ['traffic lights', null], ['the day after tomorrow', null]]) {
    const { document, elements: e } = page();
    mountApp(document, { ...data, english: [{ ...data.english[0], prompt }] });
    assert.equal(e.dictionary.hidden, !query, prompt);
    if (query) assert.ok(e.dictionary.href.endsWith(`?q=${query}`), prompt);
  }
});

test('an expired release offers a reload while an outage offers a retry', async () => {
  const { document, elements: e } = page();
  let reloads = 0;
  document.defaultView = { location: { reload() { reloads++; } } };
  let failure = new Error('Unavailable');
  let requests = 0;
  mountApp(document, { ...data, english: [], french: [] }, { async cards() { requests++; throw failure; } });
  await new Promise(resolve => globalThis.setTimeout(resolve));
  assert.equal(e.retry.textContent, 'Try again');
  failure = Object.assign(new Error('Expired'), { permanent: true });
  e.retry.events.click();
  await new Promise(resolve => globalThis.setTimeout(resolve));
  assert.deepEqual([requests, reloads], [2, 0]);
  assert.equal(e.retry.textContent, 'Reload page');
  e.retry.events.click();
  assert.deepEqual([requests, reloads], [2, 1]);
});

const guestData = {
  ...data, viewer: 'guest', english: [], french: [],
  curriculum: { levels: [{ id: 'a1', title: 'A1' }, { id: 'b1', title: 'B1' }], types: [{ id: 'words', title: 'Words' }], levelId: 'a1', typeId: 'words' },
  groups: [
    ...Array.from({ length: 12 }, (_, n) => ({ id: `a${n}`, title: `A ${n}`, available: 1, levelId: 'a1', access: n === 11 ? 'open' : 'locked' })),
    { id: 'b0', title: 'B 0', available: 1, levelId: 'b1', access: 'locked' }
  ],
  frenchGroups: [{ id: 'f0', title: 'F 0', available: 1, access: 'open' }, { id: 'f1', title: 'F 1', available: 1, access: 'locked' }]
};
const settle = () => new Promise(resolve => globalThis.setTimeout(resolve));

test('guests start in the free group and never request a locked one', async () => {
  const { document, elements: e } = page();
  const requests = [];
  const visits = [];
  document.defaultView = { location: { assign: url => visits.push(url) } };
  document.getElementById('group').focus = () => {};
  mountApp(document, globalThis.structuredClone(guestData), { async cards(id) { requests.push(id); return [{ id: 'en:1', groupId: id, prompt: 'x', equivalent: 'y' }]; } });
  await settle();
  assert.equal(e.group.value, 'a11');
  assert.equal(e['group-page'].value, '10');
  assert.equal(e.locked.hidden, true);
  assert.equal(e.flashcard.hidden, false);
  assert.equal(e['account-link'].textContent, 'Sign in');
  assert.match(e.group.children[0].textContent, /^🔒 A 10 .*sign in$/);
  assert.equal(e.group.children[1].textContent, 'A 11 (1)');
  e.level.value = 'b1';
  e.level.events.change();
  await settle();
  assert.equal(e.group.value, 'b0');
  assert.equal(e.locked.hidden, false);
  assert.equal(e.flashcard.hidden, true);
  assert.equal(e.next.disabled, true);
  assert.equal(e.practice.attributes['aria-busy'], 'false');
  e['sign-in'].events.click();
  assert.deepEqual(visits, ['/auth/google/start?group=b0']);
  e['continue-guest'].events.click();
  await settle();
  assert.equal(e.group.value, 'a11');
  assert.equal(e.locked.hidden, true);
  assert.deepEqual(requests, ['a11', 'a11']);
});

test('sign-in returns to the requested group on any language, level and page', async () => {
  const learner = globalThis.structuredClone(guestData);
  learner.viewer = 'learner';
  for (const item of [...learner.groups, ...learner.frenchGroups]) delete item.access;
  for (const [wanted, language, shown] of [['a10', 'en', 'a10'], ['b0', 'en', 'b0'], ['f1', 'fr', 'f1'], ['none', 'en', 'a0'], [null, 'en', 'a0']]) {
    const { document, elements: e } = page();
    mountApp(document, globalThis.structuredClone(learner), { async cards(id) { return [{ id: 'x:1', groupId: id, prompt: 'x', equivalent: 'y' }]; } }, wanted);
    await settle();
    assert.equal(e.language.value, language);
    assert.equal(e.group.value, shown);
    assert.equal(e['account-link'].textContent, 'Account');
    assert.equal(e.flashcard.hidden, false);
  }
});

test('an ended session shows the sign-in panel instead of an error', async () => {
  const { document, elements: e } = page();
  mountApp(document, { ...globalThis.structuredClone(data), viewer: 'learner', english: [], french: [] },
    { async cards() { throw Object.assign(new Error('refused'), { permanent: true, signIn: true }); } });
  await settle();
  assert.equal(e.locked.hidden, false);
  assert.equal(e['continue-guest'].hidden, true);
  assert.equal(e.error.hidden, true);
  assert.equal(e.retry.hidden, true);
});
