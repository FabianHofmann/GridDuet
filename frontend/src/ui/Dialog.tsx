import { useEffect, useRef, type ReactNode } from "react";
import { edit } from "../core/groups";
import { useStore } from "../core/store";
import "./Dialog.css";

/** Where the focus goes after a dialog: to the line that opened it. */
function opener(): HTMLElement | null {
  const active = document.activeElement;
  return active?.closest(".row, .menu")?.querySelector("button") ?? null;
}

/** A form for a group or a composite. */
export function Dialog({ label, children }: { label: string; children: ReactNode }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const error = useStore((s) => s.error);
  useEffect(() => {
    const before = opener();
    useStore.setState({ error: null });
    dialog.current?.showModal();
    return () => before?.focus();
  }, []);
  return (
    <dialog ref={dialog} className="wide form-dialog" aria-label={label} onClose={() => edit(null)}>
      {children}
      {/* The usual place for errors is behind the dialog. */}
      {error && (
        <p className="failure" role="alert">
          {error}
        </p>
      )}
    </dialog>
  );
}
