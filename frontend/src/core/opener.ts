/** Where the cursor goes back to: to what opened something, or to the button of its menu. */
export function opener(): HTMLElement | null {
  const active = document.activeElement;
  const lasting = active?.closest(".menu")?.querySelector("button") ?? active;
  return lasting instanceof HTMLElement && lasting !== document.body ? lasting : null;
}
