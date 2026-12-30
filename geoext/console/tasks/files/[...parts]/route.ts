import { allowed, serve, unavailable } from "../../local";

export const dynamic = "force-dynamic";
export async function GET(request: Request, {params}: {params: Promise<{parts: string[]}>}) {
  const { parts } = await params;
  if (!allowed(request,parts)) return unavailable(403);
  try { return await serve(parts); } catch { return unavailable(); }
}
