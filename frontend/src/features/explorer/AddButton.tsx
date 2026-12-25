import { Plus } from "lucide-react";
import { CATALOGUE } from "../../core/catalogue";
import { startDraft } from "../../core/draft";
import type { ComponentType } from "../../core/generated";
import { useStore } from "../../core/store";

export function AddButton({ type }: { type: ComponentType }) {
  const draft = useStore((s) => s.draft?.type);
  if (CATALOGUE[type].outdated) return null;
  return (
    <button
      data-agent="create_components"
      className="quiet icon"
      title={`Add ${type}`}
      aria-label={`Add ${type}`}
      aria-pressed={draft === type}
      onClick={() => startDraft(type)}
    >
      <Plus />
    </button>
  );
}
