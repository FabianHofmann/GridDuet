/** Less room than this below a button is too little for its list. */
const LEAST = 200;

/** Keep a list at its button, which moves when something above it grows. Returns how to stop. */
export function stayBelow(button: HTMLElement, list: HTMLElement): () => void {
  let last = "";
  let frame = 0;
  const follow = () => {
    const { right, top } = button.getBoundingClientRect();
    const place = [right, top, window.innerWidth, window.innerHeight].join();
    if (place !== last) placeBelow(button, list);
    last = place;
    frame = requestAnimationFrame(follow);
  };
  follow();
  return () => cancelAnimationFrame(frame);
}

/** Put a list below its button, or above it if there is more room, aligned at the right. It scrolls if it is longer. */
export function placeBelow(button: HTMLElement, list: HTMLElement) {
  const place = button.getBoundingClientRect();
  // The button can be outside of the window for a moment, but the list is not.
  const inWindow = (y: number) => Math.min(Math.max(y, 0), window.innerHeight);
  const [top, bottom] = [inWindow(place.top), inWindow(place.bottom)];
  const below = window.innerHeight - bottom;
  const isAbove = below < LEAST && top > below;
  list.style.top = isAbove ? "auto" : `${bottom + 6}px`;
  list.style.bottom = isAbove ? `${window.innerHeight - top + 6}px` : "auto";
  list.style.right = `${window.innerWidth - place.right}px`;
  list.style.maxHeight = `${(isAbove ? top : below) - 20}px`;
}
