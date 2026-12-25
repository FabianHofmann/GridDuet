import { LOADING_GRADIENT } from "../../core/colors";
import { useStore } from "../../core/store";
import "./results.css";

export function Legend() {
  const results = useStore((s) => s.results);
  const moment = useStore((s) => s.moment);
  if (!results) return null;
  return (
    <span className="legend">
      {moment ? "Loading" : "Highest loading"}: 0 % <i className="ramp" style={{ background: LOADING_GRADIENT }} /> 100 %
    </span>
  );
}
