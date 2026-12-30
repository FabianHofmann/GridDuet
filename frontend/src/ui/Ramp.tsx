import { palette } from "../core/colors";
import "./Ramp.css";

/** The colours of the loading, or of other values, from the lowest to the highest. */
export const Ramp = ({ gradient = palette().gradients.loading }: { gradient?: string }) => (
  <i className="ramp" style={{ background: gradient }} />
);
