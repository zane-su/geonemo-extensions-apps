import { allowed, noStore, unavailable } from "../../local";
import { get } from "../../services";

export const dynamic="force-dynamic";
export async function GET(request:Request) {
  if(!allowed(request))return unavailable(403);
  const key=new URL(request.url).searchParams.get("dataset");
  if(key && !/^[a-z][a-z0-9-]{1,30}$/.test(key))return unavailable();
  const params=new URL(request.url).searchParams;
  const id=params.get("id"),version=params.get("version");
  if(id && (!key || !id.startsWith(key+"_") || !/^[a-z][a-z0-9-]{1,30}_[0-9]{3,7}$/.test(id) ||
      !version || !/^[0-9a-f]{64}$/.test(version)))return unavailable();
  try {
    if(id)return Response.json(await get("earth-packs/datasets/"+key+"/"+version+"/"+id+"/series"),{headers:noStore});
    return Response.json(await get("earth-packs/datasets"+(key?"/"+key:"")),{headers:noStore});
  } catch { return unavailable(503); }
}
