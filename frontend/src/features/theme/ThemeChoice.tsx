import { Check, Monitor, Moon, Sun } from "lucide-react";
import { useRef } from "react";
import { useCommands, type Command } from "../../core/commands";
import { setTheme, useTheme, type Theme } from "../../core/theme";
import { placeBelow } from "../../ui/popover";
import "./theme.css";

const CHOICES: { theme: Theme; label: string; Icon: typeof Sun; command: string }[] = [
  { theme: "light", label: "Light", Icon: Sun, command: "Light theme" },
  { theme: "dark", label: "Dark", Icon: Moon, command: "Dark theme" },
  { theme: "system", label: "Like the system", Icon: Monitor, command: "Theme of the system" },
];

/** Chooses if the page is light or dark. */
export function ThemeChoice() {
  const { theme } = useTheme();
  const list = useRef<HTMLDivElement>(null);
  const { label, Icon } = CHOICES.find((choice) => choice.theme === theme)!;
  // data-agent: set_theme.theme
  useCommands(
    CHOICES.map(({ theme: other, command }): Command => ({
      title: command,
      section: "View",
      words: "mode colours colors appearance night light dark",
      isDisabled: other === theme,
      run: () => setTheme(other),
    })),
  );
  return (
    <>
      <button
        data-agent="step"
        className="quiet icon"
        popoverTarget="themes"
        aria-label={`Theme: ${label}`}
        title={`Theme: ${label}`}
        onClick={(e) => placeBelow(e.currentTarget, list.current!)}
      >
        <Icon />
      </button>
      <div id="themes" ref={list} popover="auto" className="themes" role="group" aria-label="Theme">
        {CHOICES.map(({ theme: other, label, Icon }) => (
          <button
            data-agent="set_theme.theme"
            key={other}
            className="quiet"
            aria-pressed={other === theme}
            onClick={() => {
              setTheme(other);
              list.current?.hidePopover();
            }}
          >
            <Icon /> <span>{label}</span> {other === theme && <Check />}
          </button>
        ))}
      </div>
    </>
  );
}
