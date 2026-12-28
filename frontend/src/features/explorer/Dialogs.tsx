import { useEffect } from "react";
import { createPortal } from "react-dom";
import { edit, useEditing } from "../../core/groups";
import type { Groups } from "../../core/generated";
import { Dialog } from "../../ui/Dialog";
import { GroupForm } from "./GroupForm";

/** The group that is being edited. */
export function Dialogs({ groups }: { groups: Groups | null }) {
  const { editing, count } = useEditing();
  useEffect(() => () => edit(null), []);
  const name = editing?.kind === "group" ? editing.name : undefined;
  const group = groups?.groups.find((known) => known.type === null && known.name === name);
  // The agent, or undo, can remove what is being edited.
  const isGone = name !== undefined && groups !== null && !group;
  useEffect(() => {
    if (isGone) edit(null);
  }, [isGone]);
  if (editing?.kind !== "group" || !groups || isGone) return null;
  // The panel around it can be folded.
  return createPortal(
    <Dialog label={group ? `Group ${group.name}` : "New group"}>
      <GroupForm key={count} group={group} groups={groups} close={() => edit(null)} />
    </Dialog>,
    document.body,
  );
}
