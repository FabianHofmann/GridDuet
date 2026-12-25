import { useEffect, useRef, type ReactNode } from "react";
import type { Groups } from "../../core/generated";
import { useStore } from "../../core/store";
import { CompositeForm, TypeForm } from "./CompositeForms";
import { GroupForm } from "./GroupForm";
import { edit, useEditing, type Editing } from "./groups";

/** Whatever of the explorer is being edited. */
export function Dialogs({ groups }: { groups: Groups | null }) {
  const { editing, count } = useEditing();
  useEffect(() => () => edit(null), []);
  const isGone = editing !== null && groups !== null && !exists(editing, groups);
  useEffect(() => {
    if (isGone) edit(null);
  }, [isGone]);
  if (!editing || !groups || isGone) return null;
  const close = () => edit(null);
  if (editing.kind === "group") {
    const group = groups.groups.find(({ name, type }) => type === null && name === editing.name);
    return (
      <Dialog label={group ? `Group ${group.name}` : "New group"}>
        <GroupForm key={count} group={group} groups={groups} close={close} />
      </Dialog>
    );
  }
  const name = editing.kind === "type" ? editing.name : editing.type;
  const type = groups.composite_types.find((known) => known.name === name);
  if (editing.kind === "type")
    return (
      <Dialog label={type ? `Composite type ${type.name}` : "New composite type"}>
        <TypeForm key={count} type={type} close={close} />
      </Dialog>
    );
  return (
    type && (
      <Dialog label={editing.name ?? `New ${type.name}`}>
        <CompositeForm key={count} type={type} name={editing.name} close={close} />
      </Dialog>
    )
  );
}

/** The agent, or undo, can remove what is being edited. */
function exists(editing: Editing, groups: Groups): boolean {
  if (editing.kind === "group")
    return editing.name === undefined || groups.groups.some(({ name }) => name === editing.name);
  const wanted = editing.kind === "type" ? editing.name : editing.type;
  const type = groups.composite_types.find(({ name }) => name === wanted);
  if (editing.kind === "type") return wanted === undefined || type !== undefined;
  return (
    type !== undefined &&
    (editing.name === undefined || type.composites.some(({ name }) => name === editing.name))
  );
}

/** Where the focus goes after a dialog: to the line that opened it. */
function opener(): HTMLElement | null {
  const active = document.activeElement;
  return active?.closest(".row, .menu")?.querySelector("button") ?? null;
}

function Dialog({ label, children }: { label: string; children: ReactNode }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const error = useStore((s) => s.error);
  useEffect(() => {
    const before = opener();
    useStore.setState({ error: null });
    dialog.current?.showModal();
    return () => before?.focus();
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
