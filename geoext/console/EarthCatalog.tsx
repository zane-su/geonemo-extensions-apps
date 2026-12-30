"use client";

import { useQuery } from "@tanstack/react-query";
import { useLocalGeo } from "@/components/LocalGeo";
import { loadJson } from "@/app/tasks/query";

type Item={name:string;label:string;inputSchema:Record<string,unknown>;uri?:string;skill?:string;pack?:string};

export function EarthCatalog() {
  const {tr,zh}=useLocalGeo();
  const catalog=useQuery({
    queryKey:["local-earth-catalog"],
    queryFn:({signal})=>loadJson<{scope:string;transport:string;tools:Item[]}>("/tasks/earth-catalog",signal),
    staleTime:10000,refetchOnWindowFocus:true,retry:1
  });
  if(!catalog.data) return null;
  const {scope,transport,tools}=catalog.data;
  return <section className="mb-6 space-y-2" id="local-earth">
    <h2 className="text-lg font-semibold">{tr("Local Earth packs","本地遥感 Pack")}</h2>
    <p className="text-sm text-muted-foreground">Pi Agent · {scope} · MCP {transport} · {tools.filter(t=>t.skill).length} Skills · {tools.length} {tr("tools","个工具")} · <a className="text-primary" href="/tasks/samples">{tr("Sample library","样本库")} ↗</a></p>
    <div className="grid gap-2 lg:grid-cols-2">
      {tools.map(t=><details key={t.name} data-tool={t.name} className="rounded-lg border border-border bg-card">
        <summary className="cursor-pointer p-3 text-sm font-medium">
          {zh?t.label:t.name} {zh && <code className="ml-2 text-xs text-muted-foreground">{t.name}</code>}
        </summary>
        <div className="space-y-3 border-t border-border p-3 text-sm">
          {t.uri && <code className="break-all text-xs text-primary">{t.uri}</code>}
          {t.skill && <p className="whitespace-pre-line leading-relaxed">{t.skill.split("---").slice(2).join("---").trim().replace(/^# /,"")}</p>}
          <details><summary className="cursor-pointer text-xs">{tr("Input schema","输入参数与约束")}</summary>
            <pre className="overflow-auto p-2 text-xs">{JSON.stringify(t.inputSchema,null,2)}</pre>
          </details>
          <a className="inline-block text-primary underline" href={t.name.startsWith("sample_")?"/tasks?kind=benchmark":t.pack?"/tasks?kind="+t.pack:"/tasks"}>{tr("View tasks","查看关联任务")} ↗</a>
        </div>
      </details>)}
    </div>
    <h2 className="pt-3 text-lg font-semibold">{tr("General MCP service","通用 MCP 服务")}</h2>
  </section>;
}
