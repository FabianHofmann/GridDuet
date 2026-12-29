import { useEffect, useRef } from "react";
import { leaveOut, useUnsaved } from "../core/unsaved";

/** Asks what to do with a draft before something happens without it. */
export function UnsavedDialog() {
  const question = useUnsaved((s) => s.question);
  const dialog = useRef<HTMLDialogElement>(null);
  const save = useRef<HTMLButtonElement>(null);
  const before = useRef<Element | null>(null);
  useEffect(() => {
    if (!question) return dialog.current?.close();
    before.current = document.activeElement;
    dialog.current?.showModal();
    save.current?.focus();
  }, [question]);
  const close = () => {
    useUnsaved.setState({ question: null });
    if (before.current instanceof HTMLElement) before.current.focus();
  };
  const { unsaved, verb, go } = question ?? {};
  return (
    <dialog ref={dialog} aria-label="Not saved yet" onClose={close}>
      {unsaved && verb && go && (
        <>
          <h2>Not saved yet</h2>
          <p>You have changed {unsaved.what}, but not saved it. Only what is saved counts.</p>
          <div className="actions">
            <button data-agent="step" onClick={close}>
              Cancel
            </button>
            <button
              data-agent="optimize save_network"
              onClick={() => {
                leaveOut(question!);
                close();
                go();
              }}
            >
              {verb} without it
            </button>
            <button
              data-agent="set_override"
              ref={save}
              className="primary"
              onClick={async () => {
                close();
                if (await unsaved.save()) go();
              }}
            >
              Save it and {verb.toLowerCase()}
            </button>
          </div>
        </>
      )}
    </dialog>
  );
}
