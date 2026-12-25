import { useEffect, useRef } from "react";
import { decide } from "../../core/api";
import { showError, useStore } from "../../core/store";

export function Confirmation() {
  const waiting = useStore((s) => s.session!.waiting_for_confirmation);
  const request = waiting[0];
  const dialog = useRef<HTMLDialogElement>(null);
  const deny = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!request) return dialog.current?.close();
    if (!dialog.current?.open) dialog.current?.showModal();
    deny.current?.focus();
  }, [request?.id]);

  const answer = (approve: boolean) => {
    if (request) decide(request.id, approve).catch(showError);
  };

  return (
    <dialog ref={dialog} aria-label="Confirmation" onCancel={(e) => e.preventDefault()}>
      {request && (
        <>
          <h2>{request.actor === "agent" ? "The agent asks" : "Please confirm"}</h2>
          <p>{request.reason}</p>
          {waiting.length > 1 && <p className="muted">{waiting.length - 1} more waiting</p>}
          <div className="actions">
            <button data-agent="decision" ref={deny} onClick={() => answer(false)}>
              Deny
            </button>
            <button data-agent="decision" className="danger" onClick={() => answer(true)}>
              Confirm
            </button>
          </div>
        </>
      )}
    </dialog>
  );
}
