import { useStore } from "../../core/store";

export function Log() {
  const log = useStore((s) => s.session!.log);
  const networks = useStore((s) => s.session!.networks);
  const names = new Map(networks.map(({ id, name }) => [id, name]));
  const isSeveral = networks.length > 1 || new Set(log.map(({ network }) => network)).size > 1;
  return (
    <div className="panel">
      <table>
        <thead>
          <tr>
            <th>When</th>
            <th>Who</th>
            {isSeveral && <th>Network</th>}
            <th>What</th>
            <th>Outcome</th>
          </tr>
        </thead>
        <tbody>
          {[...log].reverse().map((entry) => (
            <tr key={entry.id}>
              <td>{new Date(entry.time).toLocaleTimeString()}</td>
              <td>{entry.actor === "agent" ? "Agent" : "Human"}</td>
              {isSeveral && <td>{names.get(entry.network) ?? "closed"}</td>}
              <td>{entry.summary}</td>
              <td>{entry.outcome}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {log.length === 0 && <p className="muted">No changes yet.</p>}
    </div>
  );
}
