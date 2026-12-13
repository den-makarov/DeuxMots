import test from 'node:test';
import assert from 'node:assert/strict';
import { createDeck } from '../src/deck.js';

test('deck draws each card once per cycle and can reset', () => {
  const entries = [{ id: 1 }, { id: 2 }, { id: 3 }];
  const deck = createDeck(entries, () => 0.5);
  for (let cycle = 0; cycle < 2; cycle++) {
    assert.equal(new Set(entries.map(() => deck.next().id)).size, entries.length);
  }
  deck.next();
  deck.reset();
  assert.equal(new Set(entries.map(() => deck.next().id)).size, entries.length);
  assert.equal(entries.length, 3);
});

test('a new cycle never repeats the previous card back to back', () => {
  const entries = [{ id: 1 }, { id: 2 }, { id: 3 }, { id: 4 }];
  for (const seed of [1, 7, 42]) {
    let state = seed;
    const random = () => (state = (state * 1103515245 + 12345) % 2147483648) / 2147483648;
    const deck = createDeck(entries, random);
    let previous;
    for (let cycle = 0; cycle < 200; cycle++) {
      const ids = entries.map(() => deck.next().id);
      assert.equal(new Set(ids).size, entries.length);
      assert.notEqual(ids[0], previous);
      previous = ids.at(-1);
    }
  }
});

test('empty decks fail explicitly and single-card decks work', () => {
  assert.throws(() => createDeck([]), /No cards/);
  const deck = createDeck([{ id: 1 }]);
  assert.equal(deck.next().id, 1);
  assert.equal(deck.next().id, 1);
});
