import { useStore } from "../../core/store";

export function Log() {
  const log = useStore((s) => s.session!.log);
  return (
    <div className="panel">
      <table>
        <thead>
          <tr>
            <th>When</th>
            <th>Who</th>
            <th>What</th>
            <th>Outcome</th>
          </tr>
        </thead>
        <tbody>
          {[...log].reverse().map((entry) => (
            <tr key={entry.id}>
              <td>{new Date(entry.time).toLocaleTimeString()}</td>
              <td>{entry.actor === "agent" ? "Agent" : "Human"}</td>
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
