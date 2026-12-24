export const TYPES = ["Bus", "Line", "Generator", "Load", "Store"] as const;
export type ComponentType = (typeof TYPES)[number];
export type Value = string | number | boolean | null;

export interface Ref {
  type: ComponentType;
  name: string;
}

export interface Item extends Ref {
  values: Record<string, Value>;
  series?: Record<string, Value[]>;
  series_attributes?: string[];
}

export interface Attribute {
  name: string;
  kind: "number" | "integer" | "boolean" | "text";
  unit: string | null;
  default: Value;
  required: boolean;
  time_series: boolean;
  description: string;
}

export interface LogEntry {
  id: number;
  time: string;
  actor: "human" | "agent";
  action: string;
  outcome: "done" | "waiting" | "denied" | "failed";
  summary: string;
}

export interface Pending {
  id: string;
  time: string;
  actor: "human" | "agent";
  action: string;
  reason: string;
}

export interface SessionState {
  state_id: number;
  network: {
    name: string;
    path: string | null;
    unsaved_changes: boolean;
    counts: Record<ComponentType, number>;
    other_components: Record<string, number>;
    snapshots: { count: number; first: string; last: string };
  };
  workspace: string;
  selection: Ref[];
  optimization: {
    id: number;
    status: "running" | "solved" | "failed";
    message: string;
  } | null;
  results: { objective: number; outdated: boolean } | null;
  waiting_for_confirmation: Pending[];
  next_undo: string | null;
  log: LogEntry[];
}

export interface Results {
  objective: number;
  outdated: boolean;
  generators: { name: string; bus: string; energy_mwh: number; capacity_mw: number }[];
  lines: { name: string; max_loading: number | null; capacity_mva: number }[];
  stores: { name: string; max_energy_mwh: number; capacity_mwh: number }[];
  buses: { name: string; mean_price: number }[];
}

export interface ResultSeries {
  outdated: boolean;
  snapshots: string[];
  series: Record<string, { unit: string | null; values: number[] }>;
}
