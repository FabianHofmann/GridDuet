import { defineFeature } from "../../core/panels";
import { ProposalBar } from "./ProposalBar";

export default defineFeature({
  panels: [
    { id: "proposal", title: "Proposal", slot: "main-footer", order: 10, component: ProposalBar },
  ],
});
