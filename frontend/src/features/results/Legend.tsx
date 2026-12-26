import { useStore } from "../../core/store";
import { Ramp } from "../../ui/Ramp";
import "./results.css";

export function Legend() {
  const results = useStore((s) => s.results);
  const moment = useStore((s) => s.moment);
  if (!results) return null;
  return (
    <span className="legend" data-floats>
      {moment ? "Loading" : "Highest loading"}: 0 % <Ramp /> 100 %
    </span>
  );
}
