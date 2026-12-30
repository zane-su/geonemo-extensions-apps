import { allowed,noStore,unavailable } from "../local";
import { get } from "../services";

export const dynamic="force-dynamic";
export async function GET(request:Request) {
  if(!allowed(request)) return unavailable(403);
  try {
    return Response.json(await get("earth-packs/catalog"),{headers:noStore});
  } catch {return unavailable(503);}
}
