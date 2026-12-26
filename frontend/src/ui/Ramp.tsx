import { LOADING_GRADIENT } from "../core/colors";
import "./Ramp.css";

/** The colours of the loading, or of other values, from the lowest to the highest. */
export const Ramp = ({ gradient = LOADING_GRADIENT }: { gradient?: string }) => (
  <i className="ramp" style={{ background: gradient }} />
);
