import { useEffect, useState } from "react";
import { X } from "lucide-react";
import { useNotice } from "../core/notice";
import "./notice.css";

/** Long enough to read a sentence, and to reach its button. */
const STAYS = 8000;

/** Says what has just happened, without taking the cursor. */
export function NoticeBar() {
  const notice = useNotice((s) => s.notice);
  const [isHeld, setHeld] = useState(false);
  const close = () => {
    useNotice.setState({ notice: null });
    setHeld(false);
  };
  useEffect(() => {
    if (!notice || isHeld) return;
    const timer = window.setTimeout(close, STAYS);
    return () => clearTimeout(timer);
  }, [notice, isHeld]);
  return (
    // It is always there, because a screen reader only says what changes in it.
    <div
      data-agent="page"
      className="notice-bar"
      role="status"
      aria-label="What has just happened"
      onPointerEnter={() => setHeld(true)}
      onPointerLeave={() => setHeld(false)}
      onFocus={() => setHeld(true)}
      onBlur={() => setHeld(false)}
    >
      {notice && (
        <div>
          <span>{notice.text}</span>
          {notice.next && (
            <button
              data-agent="show_time_series open_panel"
              className="link"
              onClick={() => {
                notice.next!.run();
                close();
              }}
            >
              {notice.next.label}
            </button>
          )}
          <button data-agent="page" className="quiet icon" aria-label="Close this message" onClick={close}>
            <X />
          </button>
        </div>
      )}
    </div>
  );
}
