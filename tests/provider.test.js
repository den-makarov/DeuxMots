import test from 'node:test';
import assert from 'node:assert/strict';
import { apiProvider } from '../src/provider.js';

const release = 'a'.repeat(64);
const catalog = { schemaVersion: 1, collection: 'samples', release, groups: [{id: 'a', available: 1}], frenchGroups: [] };
const response = value => ({ ok: true, json: async () => value });

test('API caches by pinned release and rejects mismatched releases', async () => {
  const requests = [];
  const provider = await apiProvider(async path => {
    requests.push(path);
    return response(path.endsWith('catalog') ? catalog : { ...catalog, groupId: 'a', cards: [{ id: 'en:1', groupId: 'a', prompt: 'fixture', equivalent: 'fixture' }] });
  });
  assert.equal((await provider.cards('a'))[0].id, 'en:1');
  await provider.cards('a');
  assert.equal(requests.length, 2);
  assert.ok(requests[1].endsWith(`release=${release}`));
  const bad = await apiProvider(async path => response(path.endsWith('catalog') ? catalog : { ...catalog, release: 'b'.repeat(64), groupId: 'a', cards: [] }));
  await assert.rejects(bad.cards('a'), /mismatch/);
});

test('transport failure retries once; expiration never retries or changes release', async () => {
  let attempts = 0;
  const provider = await apiProvider(async path => {
    if (path.endsWith('catalog')) return response(catalog);
    attempts++;
    return { ok: false, status: 503 };
  });
  await assert.rejects(provider.cards('a'), /unavailable/);
  assert.equal(attempts, 2);
  attempts = 0;
  const expired = await apiProvider(async path => {
    if (path.endsWith('catalog')) return response(catalog);
    attempts++;
    return { ok: false, status: 410 };
  });
  await assert.rejects(expired.cards('a'), /expired/);
  assert.equal(attempts, 1);
});

test('malformed card payload cannot become a deck', async () => {
  const provider = await apiProvider(async path => response(path.endsWith('catalog') ? catalog : {
    ...catalog, groupId: 'a', cards: [{groupId: 'a'}]
  }));
  await assert.rejects(provider.cards('a'), /mismatch/);
});

test('malformed optional details and external audio cannot remove a playable card', async () => {
  const card = { id: 'en:1', groupId: 'a', prompt: 'fixture', equivalent: 'fixture' };
  const provider = await apiProvider(async path => response(path.endsWith('catalog') ? catalog : {
    ...catalog, groupId: 'a', cards: [{ ...card, details: [null, {}], audio: { path: 'https://example.org/test.mp3' } }]
  }));
  assert.deepEqual(await provider.cards('a'), [{ ...card, details: [] }]);
});

test('incomplete drafts require both a private review catalog and matching batch', async () => {
  async function load(collection, batch) {
    const preview = { ...catalog, collection, groups: [{ id: 'a', batches: ['first'], available: 1 }] };
    const card = { id: 'en:advanced:1', prompt: 'fixture', batch, groupId: 'a',
      equivalent: '', meaning: '', example: '', ipa: '', proposed: [], network: [] };
    const provider = await apiProvider(async path => response(path.endsWith('catalog') ? preview :
      { ...preview, groupId: 'a', cards: [card] }));
    return provider.cards('a');
  }
  assert.equal((await load('private-review', 'first'))[0].batch, 'first');
  await assert.rejects(load('private-review', 'other'), /mismatch/);
  await assert.rejects(load('private', 'first'), /mismatch/);
});

test('explicit private LAN review groups retain their draft fields', async () => {
  const meta = { ...catalog, collection: 'private', coverage: { review: { rows: 1 } },
    groups: [{ id: 'review-a', available: 1, batches: ['one'] }] };
  const card = { id: 'en:advanced:1', groupId: 'review-a', batch: 'one', prompt: 'fixture',
    equivalent: '', meaning: 'Test', example: '', ipa: '', proposed: ['meaning'], network: [] };
  const provider = await apiProvider(async path => response(path.endsWith('catalog') ? meta :
    { ...meta, groupId: 'review-a', cards: [card] }));
  assert.equal((await provider.cards('review-a'))[0].meaning, 'Test');
});

test('reports whether this browser is still signed in', async () => {
  for (const signedIn of [true, false]) {
    const provider = await apiProvider(async path => response(path === '/api/v1/me' ? { signedIn } : catalog));
    assert.equal(await provider.signedIn(), signedIn);
  }
});
