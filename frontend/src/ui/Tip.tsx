import type { ReactNode } from "react";
import { createPortal } from "react-dom";
import "./Tip.css";

/** Says what is under the pointer, which is at `x` and `y` in the window. */
export function Tip({ x, y, children }: { x: number; y: number; children: ReactNode }) {
  // On the side of the pointer that has more space.
  const side = x > window.innerWidth / 2 ? { right: window.innerWidth - x + 14 } : { left: x + 14 };
  const end = y > window.innerHeight / 2 ? { bottom: window.innerHeight - y + 10 } : { top: y + 10 };
  // Outside of the view, whose edge would cut it off.
  return createPortal(
    <div className="tip" role="tooltip" style={{ ...side, ...end }}>
      {children}
    </div>,
    document.body,
  );
}
