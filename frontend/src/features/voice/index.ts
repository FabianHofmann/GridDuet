import { defineFeature } from "../../core/panels";
import { VoiceBar } from "./VoiceBar";

export default defineFeature({
  panels: [{ id: "voice", title: "Voice", slot: "conversation", order: 10, component: VoiceBar }],
});
