import { Boxes } from "lucide-react";
import { useState } from "react";
import { isOpen, openComposite, useOpenComposites } from "../../core/drawn";
import { onlyGroup, selectGroup, useGroups } from "../../core/groups";
import { openPanel } from "../../core/opened";
import { sameRef, useStore } from "../../core/store";
import { CompositeForm } from "./CompositeForms";
import "./composites.css";

/** Above the properties: the composite that is selected, or that a component is part of. */
export function SelectedComposite() {
  const groups = useGroups();
  const chosen = useStore((s) => onlyGroup(s.session!));
  const selection = useStore((s) => s.session!.selection);
  const scenario = useStore((s) => s.session!.parts.scenario);
  const isDrafting = useStore((s) => s.draft !== null);
  const opened = useOpenComposites();
  const [count, setCount] = useState(0);
  if (!groups || isDrafting) return null;
  const all = groups.composite_types.flatMap((type) =>
    type.composites.map((composite) => ({ type, composite })),
  );

  if (chosen?.group === "composite") {
    const found = all.find(({ composite }) => composite.name === chosen.label);
    if (!found) return null;
    const { type, composite } = found;
    const isShown = isOpen(opened, composite.name);
    return (
      <section className="selected-composite" aria-label="Composite">
        <h2>{composite.name}</h2>
        <button
          data-agent="look_at.open_composites"
          className="fold"
          title={isShown ? "The map and the schematic draw it as one element" : "The map and the schematic draw all of its parts"}
          onClick={() => openComposite(composite.name, !isShown)}
        >
          {isShown ? "Show as one element" : "Show the parts"}
        </button>
        <p className="muted">
          <button data-agent="open_panel.panel" className="link" onClick={() => openPanel("composites")}>
            <Boxes /> {type.name}
          </button>
          {type.description && `: ${type.description}`}
        </p>
        <CompositeForm
          // What is typed belongs to one scenario.
          key={`${scenario} ${composite.name} ${count}`}
          type={type}
          name={composite.name}
          isInline
          close={() => setCount(count + 1)}
        />
      </section>
    );
  }

  const only = selection.length === 1 ? selection[0]! : null;
  const owner = only && all.find(({ composite }) => composite.members.some((member) => sameRef(member, only)));
  if (!owner) return null;
  const { name, members } = owner.composite;
  return (
    <p className="part-of">
      The {members.find((member) => sameRef(member, only))!.part} of{" "}
      <button
        data-agent="select.groups"
        className="link"
        title={`Select all ${members.length} parts`}
        onClick={() => selectGroup("composite", name)}
      >
        <Boxes /> {name}
      </button>
    </p>
  );
}
