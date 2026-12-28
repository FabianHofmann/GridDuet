import { Plus } from "lucide-react";
import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { placeBelow } from "./popover";
import "./Menu.css";

/** A plus that opens a list of what can be added. A click on one of them closes it. */
export function Menu({ label, children }: { label: string; children: ReactNode }) {
  const [isOpen, setOpen] = useState(false);
  const area = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const list = useRef<HTMLDivElement>(null);
  // It is on top of the page, because the panel around it would cut it off.
  useLayoutEffect(() => {
    if (isOpen) placeBelow(button.current!, list.current!);
  }, [isOpen]);
  useEffect(() => {
    if (!isOpen) return;
    const leave = (event: Event) => {
      if (!area.current?.contains(event.target as Node)) setOpen(false);
    };
    // data-agent: step
    document.addEventListener("pointerdown", leave);
    // data-agent: step
    document.addEventListener("focusin", leave);
    // The button would move away from it, unless something else scrolls.
    const scroll = (event: Event) => {
      if ((event.target as Node).contains(button.current)) setOpen(false);
    };
    // data-agent: step
    document.addEventListener("scroll", scroll, true);
    return () => {
      document.removeEventListener("pointerdown", leave);
      document.removeEventListener("focusin", leave);
      document.removeEventListener("scroll", scroll, true);
    };
  }, [isOpen]);
  return (
    <div
      className="menu"
      ref={area}
      data-agent="step"
      onKeyDown={(e) => {
        if (e.key !== "Escape" || !isOpen) return;
        e.stopPropagation();
        setOpen(false);
      }}
    >
      <button
        ref={button}
        data-agent="step"
        className="quiet icon"
        aria-label={label}
        title={label}
        aria-expanded={isOpen}
        onClick={() => setOpen(!isOpen)}
      >
        <Plus />
      </button>
      {isOpen && (
        <div ref={list} className="menu-list" data-agent="step" onClick={() => setOpen(false)}>
          {children}
        </div>
      )}
    </div>
  );
}
