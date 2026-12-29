import { useStore } from "../core/store";
import { PaletteButton } from "./CommandPalette";
import { Logo } from "./Logo";
import { Slot } from "./Slot";

export function TopBar() {
  const network = useStore((s) => s.session!.network);
  return (
    <header>
      <Logo key={network.id} />
      <strong>{network.name || "Unnamed network"}</strong>
      <span className="muted">
        {network.path ?? "no file"}
        {network.saving ? " · saving …" : network.unsaved_changes && " · unsaved changes"}
      </span>
      <span className="spacer" />
      <PaletteButton />
      <Slot name="toolbar" />
    </header>
  );
}
