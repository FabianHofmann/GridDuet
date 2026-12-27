import { defineFeature } from "../../core/panels";
import { VoiceBar } from "./VoiceBar";

export default defineFeature({
  panels: [{ id: "voice", title: "Voice", slot: "right", order: 10, component: VoiceBar }],
});
