/** Put a list that opens below its button, aligned at the right, with room to scroll. */
export function placeBelow(button: HTMLElement, list: HTMLElement) {
  const { right, bottom } = button.getBoundingClientRect();
  list.style.top = `${bottom + 6}px`;
  list.style.right = `${window.innerWidth - right}px`;
  list.style.maxHeight = `${Math.max(160, window.innerHeight - bottom - 20)}px`;
}
