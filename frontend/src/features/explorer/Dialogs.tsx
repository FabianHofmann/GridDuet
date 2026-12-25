import { useEffect, useRef, type ReactNode } from "react";
import type { Groups } from "../../core/generated";
import { useStore } from "../../core/store";
import { CompositeForm, TypeForm } from "./CompositeForms";
import { GroupForm } from "./GroupForm";
import { edit, useEditing } from "./groups";

/** Whatever of the explorer is being edited. */
export function Dialogs({ groups }: { groups: Groups | null }) {
  const editing = useEditing((s) => s.editing);
  useEffect(() => () => edit(null), []);
  if (!editing || !groups) return null;
  const close = () => edit(null);
  if (editing.kind === "group") {
    const group = groups.groups.find(({ name, type }) => type === null && name === editing.name);
    return (
      <Dialog label={group ? `Group ${group.name}` : "New group"}>
        <GroupForm group={group} groups={groups} close={close} />
      </Dialog>
    );
  }
  const name = editing.kind === "type" ? editing.name : editing.type;
  const type = groups.composite_types.find((known) => known.name === name);
  if (editing.kind === "type")
    return (
      <Dialog label={type ? `Composite type ${type.name}` : "New composite type"}>
        <TypeForm type={type} close={close} />
      </Dialog>
    );
  return (
    type && (
      <Dialog label={editing.name ?? `New ${type.name}`}>
        <CompositeForm type={type} name={editing.name} close={close} />
      </Dialog>
    )
  );
}

function Dialog({ label, children }: { label: string; children: ReactNode }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const error = useStore((s) => s.error);
  useEffect(() => {
    useStore.setState({ error: null });
    dialog.current?.showModal();
  }, []);
  return (
    <dialog ref={dialog} className="wide explorer-dialog" aria-label={label} onClose={() => edit(null)}>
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
