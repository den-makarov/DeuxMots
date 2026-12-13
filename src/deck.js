export function validateVocabulary(entries) {
  if (!Array.isArray(entries) || entries.length === 0) throw new Error('The vocabulary is empty or unavailable.');
  const ids = new Set();
  const pairs = new Set();
  for (const entry of entries) {
    if (!entry || ['id', 'en', 'enIpa', 'fr', 'frIpa'].some(key => typeof entry[key] !== 'string' || !entry[key].trim())) throw new Error('The vocabulary contains an incomplete entry.');
    const pair = `${entry.en.trim().toLocaleLowerCase()}\u0000${entry.fr.trim().toLocaleLowerCase()}`;
    const id = entry.id.trim();
    if (ids.has(id) || pairs.has(pair)) throw new Error('The vocabulary contains duplicate entries.');
    ids.add(id); pairs.add(pair);
  }
  return entries;
}

export function createDeck(entries, random = Math.random) {
  let remaining = [];
  return {
    reset() { remaining = []; },
    next() {
      if (!remaining.length) {
        remaining = [...entries];
        for (let i = remaining.length - 1; i > 0; i--) {
          const j = Math.floor(random() * (i + 1));
          [remaining[i], remaining[j]] = [remaining[j], remaining[i]];
        }
      }
      return remaining.pop();
    }
  };
}
