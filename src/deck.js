export function createDeck(entries, random = Math.random) {
  if (!Array.isArray(entries) || !entries.length) throw new Error('No cards are available.');
  let remaining = [];
  let last;
  return {
    reset() { remaining = []; },
    next() {
      if (!remaining.length) {
        remaining = [...entries];
        for (let i = remaining.length - 1; i > 0; i--) {
          const j = Math.floor(random() * (i + 1));
          [remaining[i], remaining[j]] = [remaining[j], remaining[i]];
        }
        // A new cycle must not open with the card that closed the previous one.
        const end = remaining.length - 1;
        if (end > 0 && remaining[end] === last) [remaining[0], remaining[end]] = [remaining[end], remaining[0]];
      }
      last = remaining.pop();
      return last;
    }
  };
}
