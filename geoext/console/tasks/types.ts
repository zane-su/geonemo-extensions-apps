export const earthKinds = ["sam","sam3","dinov3","olmoearth","tessera","benchmark"] as const;
export const kinds = ["maritime", "change", "match", "water",...earthKinds] as const;
export type Kind = typeof kinds[number];
export type Source = "pi" | "qwen" | "pack" | "cli" | "api";
export type Status = "queued" | "validating" | "running" | "succeeded" | "failed" | "cancelled" | "unknown";
export type Vessel = {
  count?: number; sensor: "sentinel-1" | "sentinel-2"; product?: string; profile?: string;
  tile?: number; stride?: number; overlap?: number; batchSize?: number; threads?: number;
  width?: number; height?: number; dtype?: string; checkpoint?: string; version?: string;
  draft?: "validated" | "oversize" | "unchecked"; preview?: string; hosted?: boolean;
  tree?: string;
};
export type Change = {
  dates_utc: string[]; threshold: number; changed: number; observable: number;
  pct_of_observable: number; area_m2: number; regions_at_least_4px: number; grid: string;
};
export type Match = {
  times_utc: {eo: string; sar: string}; valid_iou: number; valid_common_km2: number;
  gap: string; candidates: number; overlap: number; union: number; bbox_iou: number;
};
export type Water = {
  station: string; datum: string; utc: string; predicted_m: number;
  height: {value_m: number; mean_m: number; z: number; samples: number; status: string};
  observed_minus_predicted: {value_m: number; z: number};
};
export type EarthFrame = {
  site:string; date:string; lat:number; lon:number; source:string; layer:string; chip_id:string;
  pixels?:number; area_m2?:number; instances?:number; joint?:boolean;
  valid?:number; mean?:number|null; region_cells?:number; cosine?:number; box?:number[];
};
export type EarthResult = {
  dataset?:string; version?:string; operation?:string; stats?:Record<string,number|null>;
  site:string; days:string[]; parents:string[]; frames:EarthFrame[]; files?:Record<string,string>;
  args:{prompt?:string;region?:string;mode?:string;scope?:string;k?:number;date?:string;target:string};
  metric?:"mask"|"rank"|"cosine"|"benchmark"; shape?:number[]; nonempty?:number; reference?:EarthFrame;
  ref_date?:string; scale?:number[]; gallery?:number; details?:{step_m:number};
};
export type Task = {
  id: string; kind: Kind; source: Source; status: Status; phase: string;
  created: string; started?: string; completed?: string; elapsed?: number; batch?: string;
  error?: string; archived?: boolean; inputs: string[]; model?: string; revision?: string;
  observation?: string; report?: string; gkb?: string; legacy?: boolean;
  sea?: Vessel; change?: Change; match?: Match; water?: Water; series?: number[][];
  // Explicit warnings avoid treating an unverified receipt as a live job.
  partial?: boolean; earth?:EarthResult;
};
export type Feed = { tasks: Task[]; at: string; skipped: number; gkbComplete: boolean };
export type Point = { id: string; lon: number; lat: number; score: number };
export type Points = { total: number; points: Point[]; box: number[] };
export function pending(status: Status) {
  return status === "running" || status === "queued" || status === "validating";
}
