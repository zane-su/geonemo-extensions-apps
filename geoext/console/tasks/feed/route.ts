import { caseTasks } from "../cases";
import { BATCH, CASES, allowed, names, noStore, unavailable } from "../local";
import { get, pool, publications } from "../services";
import { earthKinds } from "../types";
import { shipTask, submissions } from "../ships";
import type { Feed, Task } from "../types";

export const dynamic = "force-dynamic";

async function load():Promise<Feed> {
  let skipped = 0;
  const collect = async (read:()=>Promise<Task[]>) => {
    try { return await read(); } catch { skipped++; return []; }
  };
  const [ships,examples,gkb,earth] = await Promise.all([
    collect(async () => (await pool([...(await submissions()).values()],
      row=>collect(async()=>[await shipTask(row)]))).flat()),
    collect(async () => (await pool((await names(CASES)).filter(id=>BATCH.test(id)),
      batch=>collect(()=>caseTasks(batch)))).flat()),
    publications(),
    collect(async ()=>{
      const jobs=await get("earth-packs/runs");
      if(Number.isSafeInteger(jobs.skipped)) skipped+=jobs.skipped;
      return jobs.tasks.filter((r:Task)=>r.earth && earthKinds.some(k=>k===r.kind) && /^ep_[0-9a-f]{32}$/.test(r.id));
    }),
  ]);
  const tasks = [...ships,...examples,...earth].sort((a,b)=>(Date.parse(b.created)||0)-(Date.parse(a.created)||0)||a.id.localeCompare(b.id));
  tasks.forEach(row=>{ row.gkb=gkb.found.get(row.id); });
  return {tasks,skipped,gkbComplete:gkb.complete,at:new Date().toISOString()};
}

// Coalesce simultaneous tabs in this single-project offline Console. Never persist a state snapshot.
let flight: Promise<Feed> | undefined;
export async function GET(request: Request) {
  if (!allowed(request)) return unavailable(403);
  try {
    flight ??= load().finally(()=>{flight=undefined;});
    return Response.json(await flight,{headers:noStore});
  } catch { return unavailable(503); }
}
