/** Private AMD workspace receipts. Only these three public, checksum-bound file families can be served. */
import { constants } from "node:fs";
import { open, readdir, realpath, stat } from "node:fs/promises";
import { createHash } from "node:crypto";
import { isAbsolute, join } from "node:path";
import { Readable } from "node:stream";
import { environmentIdentity, serviceBaseUrl } from "@/lib/runtime";

export const UUID = /^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/;
export const RID = /^s[12]-[0-9]{8}$/;
export const BATCH = /^\d{8}T\d{12}Z-(all|change|water|match)$/;
export const SHA = /^[0-9a-f]{64}$/;
export const CASES = "local/geo/artifacts/amd-examples-v1/task-center";
export const AGENT = "local/agent/maritime";
export const SEA = "local/geo/maritime";
export const noStore = { "Cache-Control":"private, no-store", "X-Content-Type-Options":"nosniff", "Referrer-Policy":"no-referrer" };
export function allowed(request: Request, publicFile?: string[]) {
  const host = request.headers.get("host");
  const root = process.env.GEONEMO_AMD_WORKSPACE;
  // Sandboxed HTML has an opaque origin. It may display its own signed-off images,
  // but must never receive cross-site access to a feed or a JSON endpoint.
  const sandboxImage = publicFile?.[0] === "live" && publicFile.length === 4 &&
    /^(?:overview|candidate-sheet-\d{3})\.png$/.test(publicFile[3]) &&
    request.headers.get("sec-fetch-dest") === "image" && request.headers.get("sec-fetch-mode") === "no-cors";
  const opened = !!publicFile && request.headers.get("sec-fetch-user") === "?1" &&
    request.headers.get("sec-fetch-mode") === "navigate";
  return root && isAbsolute(root) && environmentIdentity() === "isolated-development" &&
    serviceBaseUrl().origin === "http://127.0.0.1:18102" &&
    (host === "127.0.0.1:"+process.env.PORT || host === "localhost:"+process.env.PORT) &&
    (request.headers.get("sec-fetch-site") !== "cross-site" || opened || sandboxImage);
}
export function unavailable(status=404) {
  return Response.json({error: "Unavailable"}, {status, headers: noStore});
}
export function ensure(test: unknown): asserts test {
  if (!test) throw Error("Invalid public task record");
}
async function safePath(rel: string) {
  const root = (rel === SEA || rel.startsWith(SEA+"/")) ?
    process.env.GEONEMO_CPU_WORKSPACE ?? process.env.GEONEMO_AMD_WORKSPACE :
    process.env.GEONEMO_AMD_WORKSPACE;
  ensure(root && isAbsolute(root) && !isAbsolute(rel) && !rel.split("/").some(x => !x || x === "." || x === ".."));
  const path = join(root, rel);
  ensure(await realpath(path) === path);
  return path;
}
export async function names(rel: string) {
  try {
    return await readdir(await safePath(rel));
  } catch (e) {
    if ((e as NodeJS.ErrnoException).code === "ENOENT") return [];
    throw e;
  }
}
export async function exists(rel: string) {
  try { return (await stat(await safePath(rel))).isFile(); } catch { return false; }
}
export async function read(rel: string) {
  const file = await open(await safePath(rel), constants.O_RDONLY | constants.O_NOFOLLOW | constants.O_NONBLOCK);
  try {
    const info = await file.stat();
    ensure(info.isFile() && info.size <= 2_000_000);
    return JSON.parse(await file.readFile("utf8"));
  } finally { await file.close(); }
}
export const optional = (rel: string) => read(rel).catch(() => null);

// Resolve only generated, fixed paths. Never expose input manifests, receipts, logs or raw SAFE files.
async function asset(parts: string[]): Promise<[string, string]> {
  const [family, record, run, name] = parts;
  if (family === "cases" && parts.length === 3 && BATCH.test(record)) {
    const match = /^(?:(all|change|match|water)\.html|(change|match)-([01])\.png)$/.exec(run);
    ensure(match);
    const base = CASES+"/"+record;
    const receipt = await read(base+"/receipt.json");
    ensure(receipt.batch === record && receipt.status === "succeeded" && receipt.schema === 1);
    const kind = match[1] || match[2];
    const hash = match[2] ? receipt.outputs[kind].preview[Number(match[3])] :
      kind === "all" && receipt.combined ? receipt.outputs.change.report :
      !receipt.combined && receipt.outputs[kind].report;
    return [base+"/"+run, hash];
  }
  ensure(RID.test(record));
  if (family === "port" && parts.length === 3 && run === "port.webp") {
    const base = AGENT+"/previews/"+record;
    const receipt = await read(base+"/public.json");
    ensure(receipt.source.record_id === record && receipt.source.collection === "maritime-amd");
    return [base+"/"+run, receipt.files[run]];
  }
  ensure(family === "live" && parts.length === 4 && UUID.test(run) &&
    /^(report\.html|overview\.png|candidate-sheet-\d{3}\.png|report\.md)$/.test(name));
  const base = AGENT+"/live/"+record+"/"+run;
  const receipt = await read(base+"/public.json");
  ensure(receipt.run_id === run && receipt.record_id === record);
  return [base+"/report/"+name, receipt.files["report/"+name]];
}

export async function serve(parts: string[]) {
  const [path, checksum] = await asset(parts);
  ensure(SHA.test(checksum));
  const file = await open(await safePath(path), constants.O_RDONLY | constants.O_NOFOLLOW | constants.O_NONBLOCK);
  try {
    const info = await file.stat();
    ensure(info.isFile() && info.size > 0 && info.size < 2 ** 31);
    const hash = createHash("sha256");
    for await (const chunk of file.createReadStream({autoClose:false})) hash.update(chunk);
    ensure(hash.digest("hex") === checksum);
    const html = path.endsWith(".html");
    const mime = html ? "text/html; charset=utf-8" : path.endsWith(".webp") ? "image/webp" :
      path.endsWith(".png") ? "image/png" : "text/plain; charset=utf-8";
    const headers = new Headers({...noStore, "Content-Type":mime, "Content-Length":String(info.size)});
    if (html) {
      const scripts = parts[0] === "live" ? " allow-scripts; script-src 'unsafe-inline'" : "";
      headers.set("Content-Security-Policy", "sandbox allow-downloads"+scripts+
        "; default-src 'none'; img-src 'self' data:; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'; frame-ancestors 'self'");
    }
    const stream = file.createReadStream({start:0, autoClose:true});
    return new Response(Readable.toWeb(stream) as ReadableStream, {headers});
  } catch (e) {
    await file.close();
    throw e;
  }
}
