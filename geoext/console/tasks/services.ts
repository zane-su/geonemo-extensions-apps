/** Read-only projections of GeoNeMo v1. No SQL credentials, supplied upstream URLs or write routes. */
import { serviceBaseUrl } from "@/lib/runtime";
import { ensure, UUID } from "./local";

const ID = /^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$/;
export async function get(path: string, timeout=3500) {
  const response = await fetch(new URL("/v1/"+path, path.startsWith("earth-packs/") ? "http://127.0.0.1:18103" : serviceBaseUrl()), {
    headers: { "X-GeoNemo-Project-ID":"default" }, method:"GET",
    redirect:"error", cache:"no-store", signal:AbortSignal.timeout(timeout),
  });
  if (!response.ok) {
    await response.body?.cancel();
    throw Error("Service returned "+response.status);
  }
  return response.json();
}

export async function pool<T,R>(items: T[], worker:(item:T)=>Promise<R>, limit=4): Promise<R[]> {
  const result = new Array<R>(items.length);
  let cursor = 0;
  await Promise.all(Array.from({length:Math.min(limit,items.length)}, async () => {
    while (cursor < items.length) {
      const i = cursor++;
      result[i] = await worker(items[i]);
    }
  }));
  return result;
}

// Link only a live artifact with the exact run key. An offline draft or a similar title is not a publication.
export async function publications() {
  const found = new Map<string,string>();
  let complete = true;
  try {
    const graph = await get("gkb/projects/default/visualization");
    ensure(Array.isArray(graph.nodes));
    const ids: string[] = graph.nodes.map((n:{id:string}) => n.id);
    if (ids.length > 100 || graph.truncated === true) complete=false;
    await pool(ids.slice(0,100), async id => {
      try {
        ensure(ID.test(id));
        const item = await get("gkb/artifacts/"+id);
        ensure(item.artifact_id === id && item.metadata?.project_id === "default");
        const ship = item.metadata?.extensions?.["geonemo.ship-detection/v4"];
        if (ship?.source?.collection === "maritime-amd" && UUID.test(ship.run_id)) found.set(ship.run_id,id);
        const record = item.metadata?.run?.run_id;
        if (typeof record === "string" && record.length <= 80) found.set(record,id);
      } catch { complete = false; }
    });
  } catch { complete = false; }
  return {found, complete};
}
