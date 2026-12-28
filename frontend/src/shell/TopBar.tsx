import { useStore } from "../core/store";
import { PaletteButton } from "./CommandPalette";
import { Slot } from "./Slot";

export function TopBar() {
  const network = useStore((s) => s.session!.network);
  return (
    <header>
      <img className="logo" src="/icon.svg" alt="" />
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
