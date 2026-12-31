import { ChevronsRight, Moon, Pause, Play, Sun } from "lucide-react";
import { useEffect, useState } from "react";
import { useArea } from "../../core/area";
import { useIsDrawing } from "../../core/changes";
import { moveFlows, useMotion } from "../../core/motion";
import { momentShown, setPlaying, showMoment, usePlaying } from "../../core/moment";
import { useResultSnapshots } from "../../core/parts";
import { useShortTime } from "../../ui/useShortTime";
import { useRequest } from "../../core/opened";
import { useResultsReady, useStore } from "../../core/store";
import { useTold } from "../../core/view";
import { dayOrNight } from "../../ui/scale";
import "./results.css";

/** Milliseconds that each snapshot stays when it plays. */
const PACE = 250;

/** Moves the drawing of the network and the charts through time. */
export function TimeBar({ hasMap = false }: { hasMap?: boolean }) {
  const results = useStore((s) => s.results);
  const snapshots = useResultSnapshots();
  const shortTime = useShortTime();
  const { count } = snapshots;
  const moment = useStore((s) => s.moment);
  const { playing } = usePlaying();
  const { isMoving } = useMotion();
  // Only the map has them, and not while its colours compare two cases.
  const isMap = useArea((s) => s.drawing === "map");
  const isChange = useIsDrawing();
  const hasArrows = hasMap && isMap && !isChange && moment !== null;
  /** Where the slider is, while the server still reads that snapshot. */
  const [wanted, setWanted] = useState<number | null>(null);
  const index = wanted ?? moment?.index ?? 0;

  useEffect(() => setWanted(null), [moment, results]);
  useEffect(() => setPlaying(false), [results]);
  useEffect(() => () => setPlaying(false), []);
  useRequest(
    "play_results",
    async ({ playing }) => {
      await momentShown();
      setPlaying(playing ?? false);
    },
    { ready: useResultsReady() },
  );
  useTold("time", { snapshot: moment?.index ?? null, playing, moving_arrows: isMoving });
  useEffect(() => {
    if (!playing) return;
    let current = true;
    void (async () => {
      let next = (moment?.index ?? -1) + 1;
      while (current) {
        const pause = new Promise((resolve) => setTimeout(resolve, PACE));
        if (!(await showMoment(next % count))) return setPlaying(false);
        await pause;
        next = (useStore.getState().moment?.index ?? next) + 1;
      }
    })();
    return () => {
      current = false;
    };
  }, [playing]);

  const light = moment && dayOrNight(moment.snapshot, snapshots);
  if (!results || count < 2) return null; // One snapshot is the whole period.
  return (
    <div className="time-bar">
      <button
        data-agent="play_results.playing"
        className="quiet icon"
        aria-label={playing ? "Pause" : "Play"}
        title={playing ? "Pause" : "Play"}
        onClick={() => setPlaying(!playing)}
      >
        {playing ? <Pause /> : <Play />}
      </button>
      <input
        data-agent="show_overview.snapshot"
        type="range"
        aria-label="Snapshot"
        aria-valuetext={moment ? shortTime(moment.snapshot) : "Whole period"}
        min={0}
        max={count - 1}
        value={index}
        onChange={(e) => {
          const next = Number(e.target.value);
          setPlaying(false);
          setWanted(next);
          void showMoment(next);
        }}
      />
      {light && (
        <span className="light" data-light={light} key={light} aria-hidden="true">
          {light === "day" ? <Sun /> : <Moon />}
        </span>
      )}
      <span className="time">{moment ? shortTime(moment.snapshot) : "Whole period"}</span>
      {hasArrows && (
        <button
          data-agent="play_results.moving_arrows"
          className="quiet icon"
          aria-label="Moving arrows"
          aria-pressed={isMoving}
          title={isMoving ? "Stop the arrows on the map" : "Let the arrows on the map move with the flow"}
          onClick={() => moveFlows(!isMoving)}
        >
          <ChevronsRight />
        </button>
      )}
      {moment && (
        <button
          data-agent="show_overview.snapshot"
          onClick={() => {
            setPlaying(false);
            void showMoment(null);
          }}
        >
          Show whole period
        </button>
      )}
    </div>
  );
}
