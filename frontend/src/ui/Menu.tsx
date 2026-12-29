import { Plus } from "lucide-react";
import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { stayBelow } from "./popover";
import "./Menu.css";

/** A plus that opens a list of what can be added. A click on one of them closes it. */
export function Menu({ label, children }: { label: string; children: ReactNode }) {
  const [isOpen, setOpen] = useState(false);
  const area = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const list = useRef<HTMLDivElement>(null);
  // It is on top of the page, because the panel around it would cut it off.
  useLayoutEffect(() => {
    if (!isOpen) return;
    const stop = stayBelow(button.current!, list.current!);
    list.current!.querySelector<HTMLElement>("button:enabled")?.focus({ preventScroll: true });
    return stop;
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
  /** The entries go away, so the cursor moves to the button. */
  const close = () => {
    setOpen(false);
    button.current?.focus({ preventScroll: true });
  };
  return (
    <div
      className="menu"
      ref={area}
      data-agent="step"
      onKeyDown={(e) => {
        const step = { ArrowDown: 1, ArrowUp: -1 }[e.key];
        if (!isOpen || (e.key !== "Escape" && !step)) return;
        e.stopPropagation();
        e.preventDefault();
        if (!step) return close();
        const entries = [...list.current!.querySelectorAll<HTMLElement>("button:enabled")];
        const at = entries.indexOf(document.activeElement as HTMLElement);
        entries.at((at + step) % entries.length)?.focus();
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
        <div ref={list} className="menu-list" data-agent="step" onClick={close}>
          {children}
        </div>
      )}
    </div>
  );
}
