import { useStore } from "../../core/store";
import "./results.css";

export function Legend() {
  const results = useStore((s) => s.results);
  if (!results) return null;
  return (
    <span className="legend">
      Highest line loading: 0 % <i className="ramp" /> 100 %
      {results.outdated && " (outdated)"}
    </span>
  );
}
