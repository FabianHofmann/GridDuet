import { useEffect, useState } from "react";
import { callAction } from "../../core/api";
import type { DataRecipe, DatasetInfo, Prepared } from "../../core/generated";
import { attempt, inputsVersion, showError, useStore } from "../../core/store";
import { Datasets } from "./Datasets";
import { CostsForm, DemandForm, PlantsForm, type Prepare } from "./Forms";
import "./data.css";

/** Published data: what there is, and how it fills this network. */
export default function DataPage() {
  const network = useStore((s) => s.session!.network.id);
  return (
    <section className="view data-page" aria-label="Data">
      <Page key={network} />
    </section>
  );
}

function Page() {
  const version = useStore((s) => inputsVersion(s.session!));
  const downloads = useStore((s) => s.session!.downloads);
  const [datasets, setDatasets] = useState<DatasetInfo[]>([]);
  const [recipe, setRecipe] = useState<DataRecipe | null>(null);
  const [answer, setAnswer] = useState<Prepared | null>(null);
  const [isBusy, setBusy] = useState(false);
  const running = JSON.stringify(Object.entries(downloads).map(([id, { status }]) => [id, status]));

  // What is there changes when a download ends.
  useEffect(() => {
    callAction("list_datasets").then(setDatasets, showError);
  }, [running]);
  useEffect(() => {
    let isCurrent = true;
    callAction("get_data_recipe").then((next) => isCurrent && setRecipe(next), showError);
    return () => {
      isCurrent = false;
    };
  }, [version]);

  const prepare: Prepare = async (given) => {
    setBusy(true);
    setAnswer(null);
    await attempt(async () => {
      const done = await callAction("prepare_network", given);
      if ("created" in done) setAnswer(done);
    });
    setBusy(false);
  };
  const isThere = (id: DatasetInfo["id"]) => datasets.some((each) => each.id === id && each.is_downloaded);

  return (
    <>
      <h2>Published data</h2>
      <p className="muted">It is downloaded once for all networks, and never changes. Nothing of it is in this network until you add it below.</p>
      <Datasets datasets={datasets} downloads={downloads} onChange={setDatasets} />

      <h2>Fill this network</h2>
      <p className="muted">
        For a network that has buses. Each part can run again with other options, and then replaces what it has added before. The
        network keeps these options and the sources.
      </p>
      {answer && <Outcome answer={answer} />}
      {recipe && (
        <div className="recipe">
          <DemandForm key={`demand ${JSON.stringify(recipe.demand)}`} recipe={recipe} isThere={isThere("demand")} isBusy={isBusy} prepare={prepare} />
          <PlantsForm key={`plants ${JSON.stringify(recipe.power_plants)}`} recipe={recipe} isThere={isThere("power_plants")} isBusy={isBusy} prepare={prepare} />
          <CostsForm key={`costs ${JSON.stringify(recipe.costs)}`} recipe={recipe} isThere={isThere("costs")} isBusy={isBusy} prepare={prepare} />
        </div>
      )}
    </>
  );
}

/** What the last part has done, and what one should know about it. */
function Outcome({ answer: { created, changed, removed, megawatts, notes } }: { answer: Prepared }) {
  const counts = Object.entries(created).map(([type, count]) => `${count} × ${type}`);
  const texts = [
    counts.length > 0 && `Added ${counts.join(", ")}.`,
    changed > 0 && `Changed ${changed}.`,
    removed > 0 && `Removed ${removed}.`,
  ].filter(Boolean);
  const plants = Object.entries(megawatts).sort(([, a], [, b]) => b - a);
  return (
    <div className="outcome" role="status">
      <strong>{texts.join(" ") || "Done."}</strong>
      {plants.length > 0 && (
        <p>{plants.map(([carrier, value]) => `${carrier} ${Math.round(value).toLocaleString("en")} MW`).join(" · ")}</p>
      )}
      {notes.length > 0 && (
        <ul>
          {notes.map((note) => (
            <li key={note}>{note}</li>
          ))}
        </ul>
      )}
    </div>
  );
}
