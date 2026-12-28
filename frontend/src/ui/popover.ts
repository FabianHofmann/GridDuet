/** Less room than this below a button is too little for its list. */
const LEAST = 200;

/** Put a list below its button, or above it if there is more room, aligned at the right. It scrolls if it is longer. */
export function placeBelow(button: HTMLElement, list: HTMLElement) {
  const { right, top, bottom } = button.getBoundingClientRect();
  const below = window.innerHeight - bottom;
  const isAbove = below < LEAST && top > below;
  list.style.top = isAbove ? "auto" : `${bottom + 6}px`;
  list.style.bottom = isAbove ? `${window.innerHeight - top + 6}px` : "auto";
  list.style.right = `${window.innerWidth - right}px`;
  list.style.maxHeight = `${(isAbove ? top : below) - 20}px`;
}
