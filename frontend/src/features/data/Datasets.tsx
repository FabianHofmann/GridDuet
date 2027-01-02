import { Download as DownloadIcon, ExternalLink, Table, Trash2, X } from "lucide-react";
import { useEffect, useState } from "react";
import { callAction } from "../../core/api";
import type { DataRows, DatasetInfo, Download } from "../../core/generated";
import { act, showError } from "../../core/store";
import { useTold } from "../../core/view";

type Id = DatasetInfo["id"];

export function Datasets(props: {
  datasets: DatasetInfo[];
  downloads: Record<string, Download>;
  onChange: (next: DatasetInfo[]) => void;
}) {
  const { datasets, downloads, onChange } = props;
  const [open, setOpen] = useState<Id | null>(null);
  const discard = (dataset: Id) => callAction("discard_dataset", { dataset }).then(onChange, showError);
  return (
    <ul className="datasets">
      {datasets.map((each) => {
        const { id, name, description, version, licence, licence_note, source, megabytes, is_downloaded } = each;
        const download = downloads[`data:${id}`];
        const isIncoming = download !== undefined && download.status !== "failed";
        return (
          <li key={id} aria-label={name}>
            <div className="about">
              <strong>{name}</strong>
              <p>{description}</p>
              <small className="muted">
                Version {version} · licence: {licence} · {megabytes} MB ·{" "}
                <a data-agent="list_datasets" href={source} target="_blank" rel="noreferrer">
                  Source <ExternalLink />
                </a>
              </small>
              {licence_note && <p className="warning">{licence_note}</p>}
              {download?.problem && (
                <p className="failure" role="alert">
                  {download.problem}
                </p>
              )}
              {isIncoming && <progress value={download.progress} aria-label={`Download of ${name}`} />}
            </div>
            {isIncoming ? (
              <button data-agent="discard_dataset" className="quiet" aria-label={`Cancel the download of ${name}`} onClick={() => discard(id)}>
                <X /> {Math.round(download.progress * 100)} %
              </button>
            ) : is_downloaded ? (
              <>
                <button
                  data-agent="discard_dataset"
                  className="quiet icon"
                  aria-label={`Delete the download of ${name}`}
                  title="Delete the download, to free space. Networks keep what they have."
                  onClick={() => discard(id)}
                >
                  <Trash2 />
                </button>
                <button data-agent="read_dataset.dataset" aria-pressed={open === id} aria-label={`Look at ${name}`} onClick={() => setOpen(open === id ? null : id)}>
                  <Table /> Look at it
                </button>
              </>
            ) : (
              <button data-agent="download_dataset" aria-label={`Download ${name}`} onClick={() => act("download_dataset", { dataset: id })}>
                <DownloadIcon /> Download
              </button>
            )}
            {open === id && is_downloaded && <Rows key={id} dataset={id} />}
          </li>
        );
      })}
    </ul>
  );
}

const PAGE = 25;
const cell = (value: unknown, column: string) =>
  value === null ? "" : typeof value === "number" && !column.includes("year") ? value.toLocaleString("en", { maximumFractionDigits: 3 }) : String(value);

/** A page of the table, with what one looks for. */
function Rows({ dataset }: { dataset: Id }) {
  const [search, setSearch] = useState("");
  const [country, setCountry] = useState("");
  const [year, setYear] = useState("");
  const [offset, setOffset] = useState(0);
  const [found, setFound] = useState<DataRows | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const question = {
    dataset,
    ...(search && { search }),
    ...(country && { country }),
    ...(year && { year: Number(year) }),
    offset,
  };
  const key = JSON.stringify(question);
  useTold("read_dataset", question);
  useEffect(() => {
    let isCurrent = true;
    // Not for each letter.
    const timer = setTimeout(() => {
      callAction("read_dataset", { ...question, limit: PAGE }).then(
        (next) => {
          if (isCurrent) setFound(next), setProblem(null);
        },
        // A country or year that is still being typed is no error for the whole page.
        (error) => isCurrent && setProblem(error instanceof Error ? error.message : String(error)),
      );
    }, 250);
    return () => {
      isCurrent = false;
      clearTimeout(timer);
    };
  }, [key]);
  const from = (change: (value: string) => void) => (event: { target: { value: string } }) => {
    change(event.target.value);
    setOffset(0);
  };
  const last = found ? Math.min(offset + PAGE, found.total) : 0;
  return (
    <div className="rows">
      <div className="filters">
        <input data-agent="read_dataset.search" type="search" placeholder="Search" aria-label="Search in the data" value={search} onChange={from(setSearch)} />
        {dataset !== "costs" && (
          <input data-agent="read_dataset.country" placeholder="Country, such as DE" aria-label="Country" value={country} onChange={from(setCountry)} />
        )}
        {dataset === "costs" ? (
          <select data-agent="read_dataset.year" aria-label="Year" value={year || "2030"} onChange={from(setYear)}>
            {COST_YEARS.map((each) => (
              <option key={each}>{each}</option>
            ))}
          </select>
        ) : (
          <input data-agent="read_dataset.year" type="number" placeholder="Year" aria-label="Year" value={year} onChange={from(setYear)} />
        )}
        {found && (
          <span className="muted">
            {found.total === 0 ? "No rows" : `${(offset + 1).toLocaleString("en")} to ${last.toLocaleString("en")} of ${found.total.toLocaleString("en")}`}
          </span>
        )}
        <button data-agent="read_dataset.offset" className="quiet" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>
          Back
        </button>
        <button data-agent="read_dataset.offset" className="quiet" disabled={!found || last >= found.total} onClick={() => setOffset(offset + PAGE)}>
          Next
        </button>
      </div>
      {problem && <p className="warning">{problem}</p>}
      {found && (
        <div className="scroll">
          <table>
            <thead>
              <tr>
                {found.columns.map(({ name, unit }) => (
                  <th key={name}>
                    {name.replaceAll("_", " ")}
                    {unit && ` (${unit})`}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {found.rows.map((row, i) => (
                <tr key={i}>
                  {row.map((value, j) => (
                    <td key={j}>{cell(value, found.columns[j]!.name)}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

export const COST_YEARS = [2020, 2025, 2030, 2035, 2040, 2045, 2050] as const;
