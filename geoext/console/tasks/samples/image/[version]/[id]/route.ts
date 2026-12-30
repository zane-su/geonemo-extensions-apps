import { allowed,noStore,unavailable } from "../../../../local";


export const dynamic="force-dynamic";
export async function GET(request:Request,{params}:{params:Promise<{version:string;id:string}>}) {
  if(!allowed(request))return unavailable(403);
  const {version,id}=await params;
  if(!/^[a-f0-9]{64}$/.test(version)||!/^[a-z][a-z0-9-]{1,30}_[0-9]{3,7}$/.test(id))return unavailable();
  try {
    const res=await fetch(new URL("/v1/earth-packs/previews/"+version+"/"+id,"http://127.0.0.1:18103"),{
      headers:{"X-GeoNemo-Project-ID":"default"},redirect:"error",cache:"no-store",signal:AbortSignal.timeout(15000)});
    if(!res.ok || res.headers.get("content-type")!=="image/png"){await res.body?.cancel();return unavailable();}
    return new Response(res.body,{headers:{...noStore,"Content-Type":"image/png"}});
  } catch{return unavailable(503);}
}
