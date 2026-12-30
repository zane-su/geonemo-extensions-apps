import { allowed, noStore, unavailable } from "../../local";
import { candidates } from "../../ships";

export const dynamic = "force-dynamic";
export async function GET(request:Request,{params}:{params:Promise<{run:string}>}) {
  if (!allowed(request)) return unavailable(403);
  try { return Response.json(await candidates((await params).run),{headers:noStore}); }
  catch { return unavailable(); }
}
