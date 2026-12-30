export async function loadJson<T>(url:string, signal:AbortSignal):Promise<T> {
  const resp = await fetch(url,{signal:AbortSignal.any([signal,AbortSignal.timeout(30000)]),cache:"no-store"});
  if (!resp.ok || !resp.headers.get("content-type")?.includes("application/json")) throw Error("Task data unavailable");
  return resp.json();
}
