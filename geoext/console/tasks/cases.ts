import { BATCH, CASES, SHA, ensure, exists, read } from "./local";
import { type Task } from "./types";

export async function caseTasks(batch: string): Promise<Task[]> {
  ensure(BATCH.test(batch));
  const entry = await read(CASES+"/"+batch+"/receipt.json");
  ensure(entry.batch === batch && entry.schema === 1 && (entry.source === "cli" || entry.source === "qwen" || entry.source === "pi") &&
    batch.endsWith("-"+entry.case) && Number.isFinite(Date.parse(entry.created)) &&
    ["succeeded","failed","running"].includes(entry.status));
  let status = entry.status;
  if (status === "running") {
    // A killed subprocess cannot update its receipt. Never leave a dead worker "running".
    if (!Number.isInteger(entry.pid) || entry.pid < 1 || Date.now()-Date.parse(entry.created) > 3600_000) status = "unknown";
    else try { process.kill(entry.pid, 0); } catch { status = "unknown"; }
  }
  const kinds = (["change","match","water"] as const).filter(key => entry.case === "all" || key === entry.case);
  return Promise.all(kinds.map(async kind => {
    const task: Task = {
      id: batch+"_"+kind, kind, batch, source:entry.source, created:entry.created,
      started:entry.created, completed:entry.completed || undefined, elapsed:entry.elapsed,
      status, phase:status === "succeeded" ? "complete" : status, inputs:[],
      archived:status === "succeeded", revision:entry.revision,
    };
    if (entry.error && /^[A-Za-z]{1,48}$/.test(entry.error)) task.error = entry.error;
    if (status !== "succeeded") return task;
    const output = entry.outputs[kind];
    ensure(output && SHA.test(output.report) && Array.isArray(output.inputs) &&
      output.inputs.every((v:unknown) => typeof v === "string" && /^(NOAA 9410660|s[12]-[a-z0-9-]{1,48})$/.test(v)));
    const file = (entry.combined ? "all" : kind)+".html";
    if (await exists(CASES+"/"+batch+"/"+file)) task.report = "/tasks/files/cases/"+batch+"/"+file+"#"+kind;
    else task.partial = true;
    task.inputs = output.inputs;
    const metrics = output.metrics;
    if (kind === "change") {
      task.model = output.vision || undefined;
      task.change = metrics.real_sentinel2;
      ensure(Number.isFinite(task.change?.changed) && Number.isFinite(task.change?.pct_of_observable));
      task.observation = task.change!.dates_utc.join(" → ");
      task.legacy = metrics.official_synthetic.tiff_sha256_match !== true;
    }
    if (kind === "match") {
      task.match = metrics.real_pair;
      ensure(Number.isFinite(task.match?.valid_iou));
      task.observation = task.match!.times_utc.eo.slice(0,10);
      task.legacy = metrics.separate_reconstructed_mask_example.tiff_sha256_match !== true;
    }
    if (kind === "water") {
      task.water = metrics.real_NOAA_9410660;
      task.series = output.series;
      ensure(Number.isFinite(task.water?.height.z) && Array.isArray(task.series) && task.series.length > 1 &&
        task.series.every(row => Array.isArray(row) && row.length===2 && row.every(Number.isFinite)));
      task.observation = task.water!.utc.slice(0,10);
    }
    return task;
  }));
}
