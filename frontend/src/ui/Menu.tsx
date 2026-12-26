import { Plus } from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import "./Menu.css";

/** A plus that opens a list of what can be added. A click on one of them closes it. */
export function Menu({ label, children }: { label: string; children: ReactNode }) {
  const [isOpen, setOpen] = useState(false);
  const area = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!isOpen) return;
    const leave = (event: Event) => {
      if (!area.current?.contains(event.target as Node)) setOpen(false);
    };
    // data-agent: step
    document.addEventListener("pointerdown", leave);
    // data-agent: step
    document.addEventListener("focusin", leave);
    return () => {
      document.removeEventListener("pointerdown", leave);
      document.removeEventListener("focusin", leave);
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
        <div className="menu-list" data-agent="step" onClick={() => setOpen(false)}>
          {children}
        </div>
      )}
    </div>
  );
}
