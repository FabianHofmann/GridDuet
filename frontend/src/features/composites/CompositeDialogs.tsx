import { useEffect } from "react";
import { edit, useEditing, useGroups } from "../../core/groups";
import { Dialog } from "../../ui/Dialog";
import { CompositeForm, TypeForm } from "./CompositeForms";

/** The composite, or the type of composite, that is being edited. */
export function CompositeDialogs() {
  const { editing, count } = useEditing();
  const groups = useGroups();
  const about = editing?.kind === "type" ? editing.name : editing?.kind === "composite" ? editing.type : undefined;
  const type = groups?.composite_types.find(({ name }) => name === about);
  const name = editing?.kind === "composite" ? editing.name : undefined;
  // The agent, or undo, can remove what is being edited.
  const isGone =
    groups !== null &&
    about !== undefined &&
    (!type || (name !== undefined && !type.composites.some((composite) => composite.name === name)));
  useEffect(() => {
    if (isGone) edit(null);
  }, [isGone]);
  if (!editing || editing.kind === "group" || !groups || isGone) return null;
  const close = () => edit(null);
  if (editing.kind === "type")
    return (
      <Dialog label={type ? `Composite type ${type.name}` : "New composite type"}>
        <TypeForm key={count} type={type} example={groups.composite_example} close={close} />
      </Dialog>
    );
  return (
    type && (
      <Dialog label={name ?? `New ${type.name}`}>
        <CompositeForm key={count} type={type} name={name} close={close} />
      </Dialog>
    )
  );
}
