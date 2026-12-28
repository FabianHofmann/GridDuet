import { ChevronRight } from "lucide-react";
import { useEffect, type ReactNode } from "react";
import { useKept } from "../../core/kept";

interface Props {
  id: string;
  title: ReactNode;
  count: number;
  /** How many of them are selected. */
  chosen?: number;
  startsOpen?: boolean;
  /** Open while this is true, without changing what the user has chosen. */
  forced?: boolean | undefined;
  /** Opens it each time this changes to something else than null. */
  reveal?: string | null;
  /** What a click on the line does, too. */
  onToggle?: () => void;
  /** Buttons at the end of the row. */
  actions?: ReactNode;
  children: ReactNode;
}

/** One line for a list, which opens below it. It remembers if it was open. */
export function Fold({ id, title, count, chosen = 0, startsOpen, forced, reveal, onToggle, actions, children }: Props) {
  const [kept, setOpen] = useKept<boolean | null>(`explorer ${id}`, null);
  const isOpen = forced ?? kept ?? startsOpen ?? false;
  // Kept, too, so that a list that the user has closed stays closed when it is shown again.
  const [revealed, setRevealed] = useKept<string | null>(`explorer ${id} revealed`, null);
  useEffect(() => {
    if (reveal === undefined || reveal === revealed) return;
    setRevealed(reveal);
    if (reveal !== null) setOpen(true);
  }, [reveal]);
  return (
    <section className="fold" aria-label={id}>
      <div className="row">
        <button
          data-agent="page show_table.type"
          className="toggle"
          aria-expanded={isOpen}
          onClick={() => {
            if (forced === undefined) setOpen(!isOpen);
            onToggle?.();
          }}
        >
          <ChevronRight className="chevron" />
          {title}
          <small>
            {chosen > 0 && <b title={`${chosen} selected`}>{chosen.toLocaleString()} / </b>}
            {count.toLocaleString()}
          </small>
        </button>
        {actions}
      </div>
      {isOpen && <div className="entries">{children}</div>}
    </section>
  );
}
