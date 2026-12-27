import { Check, ExternalLink, Trash2, X } from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";
import { callAction } from "../../core/api";
import type { PresetInfo } from "../../core/generated";
import { act, showError, useStore } from "../../core/store";

/** A download is shown as 1.5 MB or 724 MB. */
const sizeOf = (megabytes: number) => `${megabytes < 10 ? megabytes : Math.round(megabytes)} MB`;

/** An empty network, the example, or a published one. */
export function NewNetwork({ run, close }: { run: typeof act; close: () => void }) {
  const [presets, setPresets] = useState<PresetInfo[]>([]);
  const downloads = useStore((s) => s.session!.downloads);
  const error = useStore((s) => s.error);
  const running = Object.keys(downloads).join();

  // An older error is not about this.
  useEffect(() => useStore.setState({ error: null }), []);
  // What is there changes when a download ends.
  useEffect(() => {
    callAction("list_presets").then(setPresets, showError);
  }, [running]);

  const create = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    void run("new_network", { template: "empty", hours: Number(new FormData(event.currentTarget).get("hours")) });
  };
  const open = async (preset: string) => {
    useStore.setState({ error: null });
    try {
      let answer;
      // Each call waits for a while only, so that the agent can use the same action.
      do answer = await callAction("open_preset", { preset });
      while (answer.status === "downloading");
      if (answer.status === "open") close();
    } catch (error) {
      showError(error);
    }
  };
  const discard = async (preset: string) => {
    try {
      setPresets(await callAction("discard_download", { preset }));
    } catch (error) {
      showError(error);
    }
  };

  return (
    <>
      <h2>New network</h2>
      <form data-agent="new_network.hours" className="empty-network" onSubmit={create}>
        <label>
          Empty, with this many hours
          <input name="hours" type="number" min={1} max={8784} defaultValue={24} />
        </label>
        <button className="primary">Create</button>
      </form>
      <h3>Or start with a preset</h3>
      <div className="presets">
        <section aria-label="Built in">
          <ul>
            <li>
              <div>
                <strong>Six German cities</strong>
                <p>The small example with which the app starts.</p>
              </div>
              <button data-agent="new_network.template" aria-label="Open Six German cities" onClick={() => run("new_network", { template: "example" })}>
                Open
              </button>
            </li>
          </ul>
        </section>
        {[...new Set(presets.map(({ kind }) => kind))].map((kind) => (
          <section key={kind} aria-label={kind}>
            <h4>{kind}</h4>
            <ul>
              {presets.filter((each) => each.kind === kind).map((each) => (
                <Row key={each.id} preset={each} progress={downloads[each.id]?.progress} open={open} discard={discard} />
              ))}
            </ul>
          </section>
        ))}
      </div>
      {/* The usual place for errors is behind the dialog. */}
      {error && (
        <p className="failure" role="alert">
          {error}
        </p>
      )}
    </>
  );
}

function Row(props: {
  preset: PresetInfo;
  /** Of its download, if there is one now. */
  progress: number | undefined;
  open: (preset: string) => Promise<void>;
  discard: (preset: string) => Promise<void>;
}) {
  const { preset, progress, open, discard } = props;
  const { id, name, description, megabytes, source, has_results, is_downloaded } = preset;
  const [isOpening, setIsOpening] = useState(false);
  const isIncoming = progress !== undefined;
  return (
    <li>
      <div>
        <strong>{name}</strong>
        <p>{description}</p>
        <small className="muted">
          {has_results ? "With results" : "Not optimized yet"} · {sizeOf(megabytes)}
          {is_downloaded && (
            <>
              {" "}
              · <Check /> downloaded
            </>
          )}{" "}
          ·{" "}
          <a data-agent="list_presets" href={source} target="_blank" rel="noreferrer">
            Source <ExternalLink />
          </a>
        </small>
        {isIncoming && <progress value={progress} aria-label={`Download of ${name}`} />}
      </div>
      {isIncoming ? (
        <button data-agent="discard_download" className="quiet" aria-label={`Cancel the download of ${name}`} onClick={() => discard(id)}>
          <X /> {Math.round(progress * 100)} %
        </button>
      ) : (
        <>
          {is_downloaded && (
            <button
              data-agent="discard_download"
              className="quiet icon"
              aria-label={`Delete the download of ${name}`}
              title="Delete the download, to free space"
              onClick={() => discard(id)}
            >
              <Trash2 />
            </button>
          )}
          <button
            data-agent="open_preset"
            aria-label={`Open ${name}`}
            disabled={isOpening}
            onClick={() => {
              setIsOpening(true);
              void open(id).finally(() => setIsOpening(false));
            }}
          >
            {isOpening ? "Opening …" : "Open"}
          </button>
        </>
      )}
    </li>
  );
}
