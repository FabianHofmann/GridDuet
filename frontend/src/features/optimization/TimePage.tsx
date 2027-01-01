import { useEffect, useState } from "react";
import { callAction } from "../../core/api";
import type { OptimizationSettings, Profile, Profiles } from "../../core/generated";
import { showError, useStore } from "../../core/store";
import { TimeChart } from "../../ui/TimeChart";
import { useShortTime } from "../../ui/useShortTime";
import { Amount, count, Setting, useTyping } from "./fields";
import { change, TIME, useNetworkSettings } from "./network";
import "./time.css";

/** From so many hours in a group on, the capacities become too small, see the README. */
const LONG = 6;

/** Which snapshots the network is optimized with. */
export default function TimePage() {
  const network = useStore((s) => s.session!.network.id);
  const found = useNetworkSettings((s) => s.found);
  return (
    <section className="view time-page" aria-label="Time">
      {found && <TimeAxis key={network} found={found} />}
    </section>
  );
}

function TimeAxis({ found }: { found: OptimizationSettings }) {
  const { snapshots, optimized, solved, problem, changed, settings } = found;
  const periods = useStore((s) => s.session!.parts.periods.length);
  const hasProposal = useStore((s) => s.session!.proposal !== null);
  const profiles = useProfiles(found);
  const total = snapshots.count * Math.max(1, periods);
  const isGrouped = settings.grouped_hours.mode !== "off";
  return (
    <>
      <div className="settings">
        <section aria-label="Time axis">
          <h2>
            Time axis
            {TIME.some((name) => changed.includes(name)) && (
              <button
                data-agent="set_optimization_settings.reset"
                className="quiet"
                onClick={() => change({ reset: "time" })}
              >
                Reset
              </button>
            )}
          </h2>
          <p className="muted">
            What the optimization gets to see of the time series. The network keeps all of its snapshots.
            {hasProposal && " What the agent proposes to change is in the bar above."}
          </p>
          {problem && (
            <p className="warning" role="alert">
              {problem}
            </p>
          )}
          <Setting label="First snapshot">
            <Time end="first" found={found} />
          </Setting>
          <Setting
            label="Last snapshot"
            hint={
              optimized < total
                ? `Optimizes ${count(optimized)} of ${count(total)} snapshots. The results show only these.`
                : `Optimizes all ${count(total)} snapshots.`
            }
          >
            <Time end="last" found={found} />
          </Setting>
          {periods > 0 && (
            <p className="muted">
              All {periods} investment periods are optimized together, each with these snapshots.
            </p>
          )}
          <GroupedHours found={found} />
          {isGrouped && solved < optimized && profiles && profiles.mean_hours > LONG && (
            <p className="warning" role="alert">
              A group has {profiles.mean_hours.toLocaleString("en", { maximumFractionDigits: 1 })} hours on average. With more than {LONG}, new
              capacities often become too small for single hours.
            </p>
          )}
        </section>
      </div>
      {profiles && profiles.profiles.length > 0 && <Charts profiles={profiles} isGrouped={isGrouped} />}
      {profiles?.profiles.length === 0 && <p className="muted">Demand, wind and sun appear here once the network has some.</p>}
    </>
  );
}

/** They are read again with the settings, which change with each edit of the network. */
function useProfiles(found: OptimizationSettings) {
  const [profiles, setProfiles] = useState<Profiles | null>(null);
  useEffect(() => {
    let isCurrent = true;
    callAction("get_optimization_settings", { profiles: true }).then((next) => isCurrent && setProfiles(next.profiles ?? null), showError);
    return () => {
      isCurrent = false;
    };
  }, [found]);
  return profiles;
}

const percent = (value: number | null) => value === null ? "no value" : `${value.toLocaleString("en", { maximumFractionDigits: 0 })} %`;

/** A gap is drawn like nothing. */
const drawn = (values: (number | null)[]) => values.map((value) => value ?? 0);

function Charts({ profiles: { snapshots, is_part, profiles }, isGrouped }: { profiles: Profiles; isGrouped: boolean }) {
  const [hover, setHover] = useState<number | null>(null);
  const shortTime = useShortTime(snapshots);
  const ends = ({ ends_before: before, ends_after: after }: Profile, which: "lowest" | "highest") =>
    after ? `${percent(before[which])} → ${percent(after[which])}` : percent(before[which]);
  return (
    <section aria-label="Demand, wind and sun">
      <h2>{isGrouped ? "What grouping does" : "Demand, wind and sun"}</h2>
      <p className="muted">
        In % of the highest value.{is_part && ` The charts show the time around the highest ${profiles[0]!.name.split(" ")[0]!.toLowerCase()}.`}
        {isGrouped && " The line is what the optimization sees, the area is what the network has."}
      </p>
      {profiles.map((profile) => {
        const { name, color, before, after } = profile;
        return (
          <figure key={name}>
            <figcaption>
              <strong>{name}</strong>
              <span className="muted">
                {hover === null || hover >= before.length
                  ? `lowest ${ends(profile, "lowest")}, highest ${ends(profile, "highest")}`
                  : `${shortTime(snapshots[hover]!)}: ${percent(before[hover]!)}${after ? ` → ${percent(after[hover]!)}` : ""}`}
              </span>
            </figcaption>
            <TimeChart
              title={`${name}, %`}
              height={110}
              labels={snapshots}
              areas={[{ key: name, color, values: drawn(before) }]}
              line={after ? drawn(after) : undefined}
              range={[0, 100]}
              hover={hover}
              onHover={setHover}
              cursor={null}
            />
          </figure>
        );
      })}
    </section>
  );
}

function GroupedHours({ found }: { found: OptimizationSettings }) {
  const { settings, optimized, solved } = found;
  const { mode } = settings.grouped_hours;
  return (
    <>
      <Setting
        label="Group hours"
        hint={
          mode === "off"
            ? "Fewer snapshots need less memory and time."
            : `Takes ${count(optimized)} snapshots together into ${count(solved)}. The results have one value for each group.`
        }
      >
        <select
          data-agent="set_optimization_settings.grouped_hours"
          value={mode}
          onChange={(e) => void change({ grouped_hours: { mode: e.target.value as typeof mode } })}
        >
          <option value="off">No</option>
          <option value="hours">Blocks of equal length</option>
          <option value="segments">Segments of any length</option>
        </select>
      </Setting>
      {mode !== "off" && (
        <div className="part-of">
          <Setting
            label={mode === "hours" ? "Hours in each block" : "Number of segments"}
            hint={mode === "segments" ? "Short ones where demand and weather change fast." : undefined}
          >
            <Amount
              placeholder=""
              isWhole
              value={settings.grouped_hours[mode] ?? null}
              onSave={(value) => change({ grouped_hours: { mode, [mode]: value } })}
            />
          </Setting>
        </div>
      )}
    </>
  );
}

/** One end of the snapshots. An empty field means the end of all. */
function Time({ end, found }: { end: "first" | "last"; found: OptimizationSettings }) {
  const range = found.snapshots;
  // The field shows no seconds, unless there are some.
  const short = (time: string) => (range.are_times ? time.slice(0, 19).replace(/:00$/, "") : time);
  const typing = useTyping(short(found.settings.snapshots[end] ?? range[end]), (typed) =>
    change({ snapshots: { [end]: typed || null } }),
  );
  return (
    <input
      data-agent="set_optimization_settings.snapshots"
      type={range.are_times ? "datetime-local" : "text"}
      {...(range.are_times && { min: short(range.first), max: short(range.last), step: "any" })}
      {...typing}
    />
  );
}
