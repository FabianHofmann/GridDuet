import { Statistics } from "./AnalysisPanel";

/** The same charts for the inputs. They need no run, and follow each edit. */
export default function InputAnalysisPanel() {
  return <Statistics source="inputs" />;
}
