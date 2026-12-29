import { useEffect, useRef, type ReactNode } from "react";
import { edit } from "../core/groups";
import { opener } from "../core/opener";
import { useStore } from "../core/store";
import "./Dialog.css";

/** A form for a group or a composite. */
export function Dialog({ label, children }: { label: string; children: ReactNode }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const error = useStore((s) => s.error);
  useEffect(() => {
    // In the lists, that is the line itself, and not a button that shows up beside it.
    const before = document.activeElement?.closest(".row")?.querySelector("button") ?? opener();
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
