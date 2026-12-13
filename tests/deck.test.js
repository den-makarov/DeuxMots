import test from 'node:test';
import assert from 'node:assert/strict';
import { createDeck, validateVocabulary } from '../src/deck.js';
import { vocabulary } from '../src/vocabulary.js';

test('sample vocabulary is valid and invalid or duplicate entries are rejected', () => {
  assert.equal(validateVocabulary(vocabulary), vocabulary);
  assert.throws(() => validateVocabulary([]));
  assert.throws(() => validateVocabulary([{ ...vocabulary[0], frIpa: '' }]));
  assert.throws(() => validateVocabulary([vocabulary[0], { ...vocabulary[0], id: 'other' }]));
});

test('deck draws every card once before reshuffling and can reset', () => {
  const deck = createDeck(vocabulary, () => 0.5);
  const first = Array.from({ length: vocabulary.length }, () => deck.next().id);
  assert.equal(new Set(first).size, vocabulary.length);
  assert.ok(vocabulary.includes(deck.next()));
  deck.reset();
  const reset = Array.from({ length: vocabulary.length }, () => deck.next().id);
  assert.equal(new Set(reset).size, vocabulary.length);
});
