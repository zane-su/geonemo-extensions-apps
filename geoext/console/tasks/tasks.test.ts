import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createHash } from "node:crypto";
import { mkdir, mkdtemp, rm, symlink, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { caseTasks } from "./cases";
import { AGENT, CASES, SEA, allowed, serve } from "./local";
import { candidates, shipTask, submissions } from "./ships";
import { publications } from "./services";
import { GET } from "./feed/route";
import { exportPoints } from "./export";
import type { Task } from "./types";

const id = "aabbccdd-0000-1111-2222-aaaabbbbcccc", record = "s2-20261019";
const batch="20261213T122254519955Z-water", tree="a".repeat(64);
const source = {collection:"maritime-amd",record_id:record};
const receipt = {schema:1,batch,case:"water",created:"2026-12-13T12:22:54.519955+00:00",source:"cli"};
const status = {schema_version:"vessel-detection-run/v1", created_at:"2026-10-19T00:00:00Z",id,source,sensor:"sentinel-2"};
const success = {...status,status:"succeeded",phase:"complete",result_available:true};
const detection = {id:"candidate-000001",confidence:.9,geometry:{type:"Point",coordinates:[-118,33.71]}};
const result = {schema_version:"vessel-detection-result/v1",run_id:id,sensor:"sentinel-2",total:2,
  source:{...source,tree_sha256:tree,canonical_product_name:"sample.SAFE"},provenance:{model_revision:"test-model"},
  detections:[detection],next_cursor:"page2"};
let root:string;
async function put(name:string, data:unknown) {
  const path=join(root,name);
  await mkdir(dirname(path),{recursive:true});
  await writeFile(path,typeof data==="string"?data:JSON.stringify(data));
}
function mockAPI(handle:(path:string)=>unknown) {
  vi.stubGlobal("fetch",vi.fn(async (url:URL, options:RequestInit)=>{
    expect(options.method).toEqual("GET");
    expect(url.origin).toBe(url.pathname.startsWith("/v1/earth-packs/") ? "http://127.0.0.1:18103" : "http://127.0.0.1:18102");
    if(url.pathname==="/v1/earth-packs/runs") return Response.json({tasks:[],skipped:0});
    return Response.json(handle(url.pathname+url.search));
  }));
}
beforeEach(async()=>{
  root=await mkdtemp(join(tmpdir(),"geo-tasks-test-"));
  vi.stubEnv("GEONEMO_AMD_WORKSPACE",root);
  vi.stubEnv("GEONEMO_CONSOLE_ENVIRONMENT","isolated-development");
  vi.stubEnv("GEONEMO_SERVICES_API_URL","http://127.0.0.1:18102");
  vi.stubEnv("PORT","13102");
});
afterEach(async()=>{
  vi.restoreAllMocks();vi.unstubAllGlobals();vi.unstubAllEnvs();
  await rm(root,{recursive:true,force:true});
});

describe("Console task records",()=>{
  it("requires the fixed local host and profile",()=>{
    const req=(host:string)=>new Request("http://localhost/tasks/feed",{headers:{host}});
    expect(allowed(req("127.0.0.1:13102"))).toBe(true);
    expect(allowed(req("other.invalid:13102"))).toBe(false);
    vi.stubEnv("GEONEMO_CONSOLE_ENVIRONMENT","production");
    expect(allowed(req("localhost:13102"))).toBe(false);
  });
  it("allows the sandboxed report to request its image but never the task API",()=>{
    const request=new Request("http://127.0.0.1:13102/",{headers:{
      host:"127.0.0.1:13102","sec-fetch-site":"cross-site","sec-fetch-dest":"image","sec-fetch-mode":"no-cors",
    }});
    expect(allowed(request,["live",record,id,"overview.png"])).toBe(true);
    expect(allowed(request)).toBeFalsy();
    expect(allowed(request,["live",record,id,"report.html"])).toBeFalsy();
  });
  it("records a queued project task before input staging, then deduplicates receipts",async()=>{
    await put(SEA+"/runs/.accepted/"+id+".json",{id});
    const jobs=await submissions();
    expect(jobs.get(id)?.source).toBe("api");
    mockAPI(()=>({...status,status:"queued",phase:"queued"}));
    expect((await shipTask(jobs.get(id)!)).status).toBe("queued");
    await put(SEA+"/runs/"+id+"/request.json",{run_id:id,source});
    await put(AGENT+"/runs/"+id+"/ticket.json",{...source,run_id:id,key:"qwen-maritime-"+record+"-default"});
    await put(SEA+"/runs/offline-test/request.json",{run_id:"offline-test",source});
    expect([...(await submissions()).values()]).toEqual([expect.objectContaining({id,source:"qwen"})]);
  });
  it("preserves failure codes without exposing service messages",async()=>{
    mockAPI(()=>({...status,status:"failed",error:{code:"SOURCE_ERROR",message:"private-path"}}));
    const recordData=await shipTask({id,record,source:"pack"});
    expect(recordData.error).toBe("SOURCE_ERROR");
    expect(JSON.stringify(recordData)).not.toContain("private-path");
  });
  it("does not claim a stale success or join a run from another collection",async()=>{
    mockAPI(()=>{throw Error("Offline")});
    await put("old/status.json",success);
    expect((await shipTask({id,record,source:"pack",receipt:"old"})).status).toBe("unknown");
    mockAPI(()=>({...success,source:{...source,collection:"different"}}));
    await expect(shipTask({id,record,source:"pack"})).rejects.toThrow();
  });
  it("reports a failed, interrupted and active local run separately",async()=>{
    for (const [s,pid,want] of [["failed",0,"failed"],["running",-10,"unknown"],["running",process.pid,"running"]]) {
      await put(CASES+"/"+batch+"/receipt.json",{...receipt,created:new Date().toISOString(),status:s,pid});
      expect((await caseTasks(batch))[0].status).toBe(want);
    }
  });
  it("keeps valid tasks if one archive is malformed",async()=>{
    await put(CASES+"/"+batch+"/receipt.json","bad record");
    await put(SEA+"/runs/.accepted/"+id+".json",{id});
    mockAPI(path=>path.includes("gkb/")?{nodes:[]}:{...status,status:"running",phase:"inference"});
    const resp=await GET(new Request("http://localhost:13102/tasks/feed",{headers:{host:"localhost:13102"}}));
    const body=await resp.json();
    expect(body.skipped).toBe(1);
    expect(body.tasks.map((t:Task)=>t.id)).toEqual([id]);
  });
  it("does not publish based on an artifact title alone",async()=>{
    mockAPI(path=>path.endsWith("visualization")?{nodes:[{id:"gkb_a",label:id},{id:"gkb_b"}]}:
      path.endsWith("gkb_a")?{artifact_id:"gkb_a",metadata:{project_id:"default",title:id}}:
      {artifact_id:"gkb_b",metadata:{project_id:"default",extensions:{"geonemo.ship-detection/v4":{run_id:id,source}}}});
    const gkb=await publications();
    expect([...gkb.found.entries()]).toEqual([[id,"gkb_b"]]);
    expect(gkb.complete).toBe(true);
  });
});

describe("Run-bound visual output",()=>{
  it("rejects duplicate candidate IDs even when the advertised total is reached",async()=>{
    await put(SEA+"/runs/"+id+"/request.json",{run_id:id,source});
    await put(AGENT+"/previews/"+record+"/public.json",{archive_run:id,source:result.source});
    const box=[-119,33,-117,34];
    await put("output/maritime/summary.json",{box,scenes:[{record_id:record,run_id:id,port_box:box,product:"sample.SAFE"}]});
    let repeat=true;
    mockAPI(path=>path.endsWith(id)?success:path.includes("cursor=")?
      {...result,detections:[{...detection,id:repeat ? detection.id : "candidate-000002"}],next_cursor:null}:result);
    await expect(candidates(id)).rejects.toThrow();
    repeat=false;
    expect((await candidates(id)).points.map(p=>p.id)).toEqual(["candidate-000001","candidate-000002"]);
  });
  it("verifies each hash and disallows non-exported names and symlinks",async()=>{
    const content="<section>water</section>", hash=createHash("sha256").update(content).digest("hex");
    const folder=CASES+"/"+batch+"/";
    await put(folder+"receipt.json",{...receipt,status:"succeeded",outputs:{water:{report:hash}}});
    await put(folder+"water.html",content);
    const parts=["cases",batch,"water.html"];
    const response=await serve(parts);
    expect(response.headers.get("Content-Security-Policy")).toContain("sandbox");
    expect(await response.text()).toBe(content);
    await put(folder+"water.html","changed");
    await expect(serve(parts)).rejects.toThrow();
    await expect(serve(["cases",batch,"receipt.json"])).rejects.toThrow();
    await symlink(join(root,folder+"water.html"),join(root,folder+"match.html"));
    await expect(serve(["cases",batch,"match.html"])).rejects.toThrow();
  });
  it("exports the entire filtered set to CSV and GeoJSON with provenance",async()=>{
    const blobs:Blob[]=[];
    const original=URL;
    class TestURL extends original {
      static createObjectURL(body:Blob) {blobs.push(body);return "blob:test";}
      static revokeObjectURL() {}
    }
    vi.stubGlobal("URL",TestURL);
    vi.spyOn(HTMLAnchorElement.prototype,"click").mockImplementation(()=>{});
    const t={id,inputs:[record],sea:{sensor:"sentinel-2"}} as Task;
    const rows=Array.from({length:51},(_,i)=>({id:"candidate-"+i,lon:-118.25,lat:33.71,score:.9}));
    for (const type of ["csv","geojson"] as const) exportPoints(t,rows,true,.9,type);
    const readBlob=(b:Blob)=>new Promise<string>(resolve=>{
      const r=new FileReader();r.onload=()=>resolve(String(r.result));r.readAsText(b);
    });
    expect((await readBlob(blobs[0])).trim().split("\n")).toHaveLength(52);
    const geo=JSON.parse(await readBlob(blobs[1]));
    expect(geo.filters).toEqual({min_score:.9,scope:"port"});
    expect(geo.features).toHaveLength(51);
    expect(geo.features[50].properties.run_id).toBe(id);
    expect(geo.features[0].geometry.coordinates).toEqual([-118.25,33.71]);
  });
});
