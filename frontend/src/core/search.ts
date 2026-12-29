const isLetter = (text: string | undefined) => text !== undefined && /[\p{L}\p{N}]/u.test(text);

/**
 * How well a text fits what was typed, or 0 if it does not. Each word has to be in the text,
 * in any order. The start of the text is best, then the start of a word. Among equals, a short
 * text is better.
 */
export function fit(query: string, text: string): number {
  const found = text.toLowerCase();
  const wanted = query.trim().toLowerCase();
  if (found === wanted) return 5;
  const covered = Math.min(0.9, wanted.length / found.length);
  if (found.startsWith(wanted)) return 4 + covered;
  let least = 3;
  for (const word of wanted.split(/\s+/)) {
    let at = found.indexOf(word);
    if (at < 0) return 0;
    while (at > 0 && isLetter(found[at - 1])) {
      const next = found.indexOf(word, at + 1);
      if (next < 0) break;
      at = next;
    }
    least = Math.min(least, at === 0 || !isLetter(found[at - 1]) ? 3 : 1);
  }
  return least + covered;
}

/** Whether a text has all of the words that were typed, in any order and in any part of it. */
export function hasWords(query: string, text: string): boolean {
  const found = text.toLowerCase();
  return query.trim().toLowerCase().split(/\s+/).every((word) => found.includes(word));
}

/** The entries that fit, the best ones first, and at most `limit`. */
export function search<T>(query: string, entries: T[], textOf: (entry: T) => string, limit: number) {
  const fits = entries
    .map((entry) => ({ entry, score: fit(query, textOf(entry)) }))
    .filter(({ score }) => score > 0)
    .sort((a, b) => b.score - a.score);
  return { found: fits.slice(0, limit).map(({ entry }) => entry), best: fits[0]?.score ?? 0 };
}
