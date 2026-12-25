import { edit, useEditing } from "../core/groups";

/** Says that somebody else has changed what a form started with. */
export function Outdated() {
  return (
    <p className="warning" role="status">
      This has changed meanwhile.{" "}
      <button
        data-agent="step"
        type="button"
        onClick={() => edit(useEditing.getState().editing)}
      >
        Load it again
      </button>
    </p>
  );
}
