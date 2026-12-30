import { AGENT, SEA, UUID, RID, SHA, ensure, exists, names, optional, read } from "./local";
import { get } from "./services";
import type { Point, Points, Source, Task, Vessel } from "./types";

type Submission = { id:string; record?:string; source:Source; receipt?:string };
const STATE = new Set(["queued","validating","running","succeeded","failed","cancelled"]);
const base = (id:string) => "vessel-detection/runs/"+id;
const validRecord = (id:unknown):id is string => typeof id === "string" && RID.test(id);
export async function submissions() {
  const runs = new Map<string,Submission>();
  // The local controller only writes its acceptance receipt for project "default".
  for (const name of await names(SEA+"/runs/.accepted")) {
    if (!name.endsWith(".json")) continue;
    const id = name.slice(0,-5);
    if (UUID.test(id) && (await optional(SEA+"/runs/.accepted/"+name))?.id === id)
      runs.set(id,{id,source:"api"});
  }
  for (const id of await names(SEA+"/runs")) {
    if (!UUID.test(id)) continue;
    const input = await optional(SEA+"/runs/"+id+"/request.json");
    if (input?.run_id === id && input.source?.collection === "maritime-amd" && validRecord(input.source.record_id))
      runs.set(id,{id,source:"api",record:input.source.record_id});
  }
  for (const record of (await names(SEA+"/evidence")).filter(validRecord)) {
    const parent = SEA+"/evidence/"+record;
    for (const id of (await names(parent)).filter(s=>UUID.test(s))) {
      const receipt = parent+"/"+id;
      const start = await optional(receipt+"/start.json");
      if (start?.run?.id === id && start.run.source?.record_id === record &&
          start.run.source.collection === "maritime-amd" && start.tool === "sentinel_"+record[1]+"_vessel_detection_start")
        runs.set(id, {id,record,source:"pack",receipt});
    }
  }
  for (const id of (await names(AGENT+"/runs")).filter(s=>UUID.test(s))) {
    const receipt = AGENT+"/runs/"+id;
    const ticket = await optional(receipt+"/ticket.json");
    const record = ticket?.record_id;
    if (validRecord(record) && ticket?.collection === "maritime-amd" && ticket.run_id === id &&
        new RegExp("^(pi|qwen)-maritime-"+record+"-(default|[a-f0-9]{32})$").test(ticket.key))
      runs.set(id,{id,record,source:ticket.key.startsWith("pi-")?"pi":"qwen",receipt});
  }
  return runs;
}

function agrees(result:any,id:string,record:string) {
  return result?.run_id === id && result.source?.record_id === record &&
    result.source.collection === "maritime-amd" && result.sensor === "sentinel-"+record[1] &&
    result.schema_version === "vessel-detection-result/v1" && Number.isSafeInteger(result.total) && result.total >= 0;
}

export async function shipTask(submission:Submission):Promise<Task> {
  const { id, source, receipt } = submission;
  ensure(UUID.test(id));
  let run = await get(base(id)).catch(()=>null);
  const offline = !run;
  if (offline && receipt) run = await optional(receipt+"/status.json");
  if (!run && submission.record) return {id,kind:"maritime",source,status:"unknown",phase:"unknown",
    inputs:[submission.record],created:"",partial:true};
  ensure(run?.schema_version === "vessel-detection-run/v1" && run.id === id && STATE.has(run.status) &&
    run.source?.collection === "maritime-amd" && validRecord(run.source.record_id) &&
    (!submission.record || run.source.record_id === submission.record) &&
    run.sensor === "sentinel-"+run.source.record_id[1] && Number.isFinite(Date.parse(run.created_at)));
  const record = run.source.record_id as string;
  const sea: Vessel = {sensor:run.sensor};
  const task: Task = {
    id, kind:"maritime", source, inputs:[record], sea,
    observation:record.slice(3,7)+"-"+record.slice(7,9)+"-"+record.slice(9),
    status:offline ? "unknown":run.status, phase:offline ? "unknown" : run.cancel_requested && !run.completed_at ? "cancelling" : run.phase,
    created:run.created_at, started:run.started_at || undefined, completed:run.completed_at || undefined,
    archived:offline, partial:offline,
  };
  if (task.started && task.completed) task.elapsed = (Date.parse(task.completed)-Date.parse(task.started))/1000;
  if (run.error && /^[A-Z][A-Z0-9_]{1,63}$/.test(run.error.code)) task.error=run.error.code;
  if (run.status !== "succeeded" || !run.result_available) return task;
  const live = AGENT+"/live/"+record+"/"+id;
  const [head, metrics, local, draft, image] = await Promise.all([
    offline ? null : get(base(id)+"/result?limit=1").catch(()=>null),
    optional(SEA+"/runs/"+id+"/metrics.json"),
    optional(live+"/public.json"),
    optional(SEA+"/evidence/"+record+"/"+id+"/ship-validation.json"),
    optional(AGENT+"/previews/"+record+"/public.json"),
  ]);
  const result = head || (receipt && (await optional(receipt+"/pages.json"))?.[0]);
  if (!agrees(result,id,record)) { task.partial=true; return task; }
  if (!head) task.partial=true;
  sea.count=result.total;
  sea.product=result.source.canonical_product_name;
  sea.tree=result.source.tree_sha256;
  const model = result.provenance;
  task.model=model?.model;
  task.revision=model?.model_revision;
  sea.checkpoint=model?.checkpoint_sha256;
  sea.profile=model?.preprocessing_profile;
  if (metrics?.run_id===id && metrics.source===record && metrics.candidates===sea.count && metrics.checkpoint===sea.checkpoint) {
    Object.assign(sea, {tile:metrics.tile_size || metrics.crop_size, stride:metrics.step, overlap:metrics.overlap,
      batchSize:metrics.batch_size, threads:metrics.threads, width:metrics.width,height:metrics.height,dtype:metrics.dtype,
      version:metrics.pytorch});
  }
  if (draft?.run_id===id && draft.total===sea.count && draft.bundle_validated)
    sea.draft=draft.draft_validated ? "validated" : draft.reason?.includes("size limit") ? "oversize" : "unchecked";
  if (image?.source?.record_id===record && image.source.tree_sha256===sea.tree && SHA.test(image.files?.["port.webp"]))
    sea.preview="/tasks/files/port/"+record+"/port.webp";
  if (local?.run_id===id && local.record_id===record && local.count===sea.count &&
      SHA.test(local.files?.["report/report.html"]) && SHA.test(local.files?.["report/overview.png"]) &&
      await exists(live+"/report/report.html") && await exists(live+"/report/overview.png")) {
    task.report="/tasks/files/live/"+record+"/"+id+"/report.html";
  } else if (!offline) {
    const manifest = await get(base(id)+"/visual-report/artifacts/manifest.json",5500).catch(()=>null);
    if (manifest?.run_id===id && manifest.source?.record_id===record && manifest.source.tree_sha256===sea.tree) {
      task.report="/vessel-reports/default/"+id+"/report.html";
      sea.hosted=true;
    }
  }
  return task;
}

// Use complete server pages, never first-page counts or another run's exported detections.
export async function candidates(id:string):Promise<Points> {
  ensure(UUID.test(id) && (await submissions()).has(id));
  const run = await get(base(id));
  ensure(run.id === id && run.status === "succeeded" && run.result_available &&
    run.source?.collection === "maritime-amd" && validRecord(run.source.record_id));
  const record = run.source.record_id as string;
  const [image,summary] = await Promise.all([
    read(AGENT+"/previews/"+record+"/public.json"),read("output/maritime/summary.json"),
  ]);
  const scene = summary.scenes.find((row:{run_id:string})=>row.run_id===image.archive_run);
  const box = scene?.port_box;
  ensure(scene?.record_id===record && image.source?.record_id===record && SHA.test(image.source.tree_sha256) &&
    Array.isArray(box) && box.length===4 && box.every(Number.isFinite) && box[0]<box[2] && box[1]<box[3] &&
    JSON.stringify(box)===JSON.stringify(summary.box));
  const points:Point[] = [];
  const ids = new Set<string>(), cursors = new Set<string>();
  let cursor:string|null=null, total:number|undefined, model:string|undefined;
  do {
    const page = await get(base(id)+"/result?limit=1000"+(cursor ? "&cursor="+encodeURIComponent(cursor) : ""),10000);
    ensure(agrees(page,id,record) && page.source.tree_sha256===image.source.tree_sha256 &&
      page.source.canonical_product_name===scene.product && Array.isArray(page.detections));
    total ??= page.total;
    model ??= page.provenance.model_revision;
    ensure(total===page.total && model===page.provenance.model_revision && page.total<=50_000);
    for (const row of page.detections) {
      const [lon,lat]=row.geometry.coordinates;
      ensure(row.geometry.type==="Point" && Number.isFinite(lon) && Math.abs(lon)<=180 && Number.isFinite(lat) && Math.abs(lat)<=90 &&
        Number.isFinite(row.confidence) && row.confidence>=0 && row.confidence<=1 &&
        /^candidate-\d+$/.test(row.id) && !ids.has(row.id));
      ids.add(row.id);
      points.push({id:row.id,lon,lat,score:row.confidence});
    }
    cursor=page.next_cursor;
    if (cursor!==null) {
      ensure(typeof cursor==="string" && cursor.length>0 && !cursors.has(cursor) && cursors.size<250 && page.detections.length>0);
      cursors.add(cursor);
    }
  } while (cursor);
  ensure(total===points.length);
  return {total,points,box};
}
