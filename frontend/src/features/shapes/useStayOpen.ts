import { useEffect, type RefObject } from "react";

/** Keep the dialog around a form open while it is busy: Esc would hide whether it worked. */
export function useStayOpen(form: RefObject<HTMLFormElement | null>, isBusy: boolean) {
  useEffect(() => {
    const dialog = form.current?.closest("dialog");
    if (!isBusy || !dialog) return;
    const stay = (event: Event) => event.preventDefault();
    // data-agent: caller
    dialog.addEventListener("cancel", stay);
    return () => dialog.removeEventListener("cancel", stay);
  }, [isBusy]);
}
