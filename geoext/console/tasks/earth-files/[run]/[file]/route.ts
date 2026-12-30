import { allowed, noStore, unavailable } from "../../../local";


export const dynamic="force-dynamic";
export async function GET(request:Request,{params}:{params:Promise<{run:string;file:string}>}){
  if(!allowed(request)) return unavailable(403);
  const {run,file}=await params;
  if(!/^ep_[a-f0-9]{32}$/.test(run) || !/^(?:(?:source|layer|truth|sar|qa)-(?:ref|\d{1,2})\.png|data\.npz|summary\.json|finding\.md|masks\.geojson)$/.test(file)) return unavailable();
  try {
    const upstream=await fetch(new URL("/v1/earth-packs/runs/"+run+"/files/"+file,"http://127.0.0.1:18103"),{
      headers:{"X-GeoNemo-Project-ID":"default"},redirect:"error",signal:AbortSignal.timeout(30000),cache:"no-store"});
    if(!upstream.ok){await upstream.body?.cancel();return unavailable();}
    const png=file.endsWith(".png");
    return new Response(upstream.body,{headers:{...noStore,
      "Content-Type":png?"image/png":"application/octet-stream",
      "Content-Disposition":png?"inline":"attachment; filename="+run+"-"+file}});
  }catch{return unavailable(503);}
}
