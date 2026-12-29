// All learner requests are same-origin and pinned to one immutable release.
export async function apiProvider(fetcher = globalThis.fetch) {
  async function request(path) {
    for (let attempt = 0; attempt < 2; attempt++) {
      const controller = new globalThis.AbortController();
      const timeout = globalThis.setTimeout(() => controller.abort(), 8000);
      try {
        const response = await fetcher(path, { signal: controller.signal, cache: 'no-store' });
        if (!response.ok) {
          const error = new Error(response.status === 410 ? 'This vocabulary release has expired. Reload the page.' : 'Words are temporarily unavailable. Try again.');
          error.signIn = response.status === 403;
          error.permanent = response.status < 500;
          throw error;
        }
        return await response.json();
      } catch (error) {
        if (attempt || error.permanent) throw error.permanent ? error : new Error('Words are temporarily unavailable. Try again.');
      } finally {
        globalThis.clearTimeout(timeout);
      }
    }
  }
  const catalog = await request('/api/v1/catalog');
  if (catalog.schemaVersion !== 1 || !/^[a-f0-9]{64}$/.test(catalog.release) ||
      !catalog.collection || !Array.isArray(catalog.groups) || !Array.isArray(catalog.frenchGroups)) {
    throw new Error('Invalid vocabulary catalog.');
  }
  const cache = new Map();
  const groups = [...catalog.groups, ...catalog.frenchGroups];
  return {
    data: { ...catalog, english: [], french: [] },
    async signedIn() {
      return (await request('/api/v1/me')).signedIn === true;
    },
    async cards(groupId) {
      if (cache.has(groupId)) return cache.get(groupId);
      const result = await request(`/api/v1/groups/${encodeURIComponent(groupId)}/cards?release=${catalog.release}`);
      const group = groups.find(item => item.id === groupId);
      const review = Array.isArray(group?.batches) && (catalog.collection === 'private-review' ||
        (catalog.collection === 'private' && catalog.coverage?.review?.rows > 0 && group.id.startsWith('review-')));
      if (result.schemaVersion !== 1 || result.release !== catalog.release || result.collection !== catalog.collection ||
          result.groupId !== groupId || !Array.isArray(result.cards) || result.cards.some(card => !card || card.groupId !== groupId ||
            !['id', 'prompt'].every(key => typeof card[key] === 'string' && card[key]) ||
            typeof card.equivalent !== 'string' || (review
              ? !group.batches.includes(card.batch) || !Array.isArray(card.proposed) || !Array.isArray(card.network) ||
                !['meaning', 'example', 'ipa'].every(key => typeof card[key] === 'string')
              : !card.equivalent || !!card.batch)) ||
          new Set(result.cards.map(card => card.id)).size !== result.cards.length ||
          result.cards.length !== group?.available) {
        throw Object.assign(new Error('Vocabulary release mismatch. Reload the page.'), { permanent: true });
      }
      const cards = result.cards.map(({ audio, details, ...card }) => {
        if (Array.isArray(details)) {
          card.details = details.filter(item => item && typeof item.text === 'string' &&
            typeof item.source === 'string' && item.source.startsWith('https://') &&
            typeof item.attribution === 'string' && typeof item.license === 'string');
        }
        if (audio && typeof audio.path === 'string' && /^media\/[0-9a-f]{64}\.(ogg|mp3)$/.test(audio.path)) {
          card.audio = { ...audio, path: `/${audio.path}?release=${catalog.release}` };
        }
        return card;
      });
      cache.set(groupId, cards);
      return cards;
    }
  };
}
