import type { Ref } from "../../../core/generated";

export type Piece = string | Ref;

/** Split a sentence where it names a component, so that the name can be a link. */
export function named(text: string, refs: Ref[]): Piece[] {
  // A longer name first, because it may contain another one.
  const names = refs.filter(({ name }) => name).toSorted((a, b) => b.name.length - a.name.length);
  let pieces: Piece[] = [text];
  for (const ref of names) {
    pieces = pieces.flatMap((piece) => {
      if (typeof piece !== "string") return [piece];
      const parts = splitAt(piece, ref.name);
      return parts.flatMap((part, i) => (i === 0 ? [part] : [ref, part]));
    });
  }
  return pieces.filter((piece) => piece !== "");
}

const isWord = (letter: string | undefined) => letter !== undefined && /[\p{L}\p{N}]/u.test(letter);

/** Split at whole words only: a bus `1` is not in `1,200 MW`. */
function splitAt(text: string, name: string) {
  const parts = [];
  let start = 0;
  let from = 0;
  for (;;) {
    const at = text.indexOf(name, from);
    if (at < 0) break;
    const end = at + name.length;
    const isNumber = /^[.,]\d/.test(text.slice(end)) || /\d[.,]$/.test(text.slice(0, at));
    from = end;
    if (isWord(text[at - 1]) || isWord(text[end]) || isNumber) continue;
    parts.push(text.slice(start, at));
    start = end;
  }
  return [...parts, text.slice(start)];
}
