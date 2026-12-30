"use client";

import { Suspense, useState } from "react";
import { useSearchParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { ChevronRight, Layers2, ListFilter, ListChecks, LoaderCircle,
  RefreshCw, ScanLine, Search, Ship, Waves, X } from "lucide-react";
import { useLocalGeo } from "@/components/LocalGeo";
import { kinds, pending, type Feed, type Kind, type Source, type Status } from "./types";
import { labels, result, sources, statuses, time, title } from "./labels";
import { loadJson } from "./query";
import { StatusTag } from "./status";
import { Details } from "./details";
import "./tasks.css";

const symbols = {all:ListChecks, benchmark:Layers2, maritime:Ship, change:ScanLine, match:Layers2, water:Waves,
  sam:ScanLine,sam3:ScanLine,dinov3:Search,olmoearth:Layers2,tessera:Layers2};
const tabs = ["all",...kinds] as const;

function Workspace() {
  const {zh,tr} = useLocalGeo();
  const lang = zh ? 1:0;
  const params = useSearchParams();
  const kind = tabs.find(x=>x===params.get("kind")) || "all";
  const run = params.get("run");
  const [query,setQuery]=useState("");
  const [source,setSource]=useState("");
  const [state,setState]=useState("");
  const feed = useQuery({
    queryKey:["amd-task-center"],
    queryFn:({signal})=>loadJson<Feed>("/tasks/feed",signal),
    refetchInterval:poll=>poll.state.data?.tasks.some(t=>pending(t.status)) ? 5000:30000,
    refetchOnWindowFocus:true, staleTime:2500, retry:1,
  });
  const rows = feed.data?.tasks || [];
  const active = rows.filter(t=>pending(t.status)).length;
  const attention = rows.filter(t=>t.status==="failed" || t.status==="unknown" || t.partial).length;
  const filter = query.trim().toLowerCase();
  const visible = rows.filter(t=>(kind==="all" || t.kind===kind) && (!source || source===t.source)
    && (!state || (state==="active" ? pending(t.status) : t.status===state))
    && (!filter || [t.id,t.observation,t.batch,...(t.earth?.days||[]),...t.inputs,t.model,t.sea?.product,...labels[t.kind],...sources[t.source],
      title(t,true),title(t,false)].join(" ").toLowerCase().includes(filter)));
  const chosen = run ? visible.find(t=>t.id===run) : visible[0];
  const part = rows.filter(t=>t.partial).length;
  function go(tab:Kind|"all",id?:string,replace=false) {
    const next = new URLSearchParams();
    if(tab!=="all") next.set("kind",tab);
    if(id) next.set("run",id);
    const url="/tasks"+(next.size?"?"+next.toString():"");
    if(replace) window.history.replaceState(null,"",url);
    else window.history.pushState(null,"",url);
  }
  function reset(tab:Kind|"all"="all") {
    setQuery(""); setState(""); setSource(""); go(tab);
  }
  const reroute=()=>{ if(run) go(kind,undefined,true); };
  return <div className="tc-root" data-open={!!run && !!chosen} lang={zh?"zh-CN":"en"}>
    <header className="tc-header">
      <div>
        <h1>{tr("Task center","任务中心")}</h1>
        <div className="tc-sub">{feed.data && <>
          <span>{tr("Completed","已完成")} <b>{rows.filter(x=>x.status==="succeeded").length}</b></span>
          <span>{tr("In progress","进行中")} <b>{active}</b></span>
          <span>{tr("Needs attention","需关注")} <b>{attention}</b></span>
        </>}</div>
      </div>
      <div className="tc-refresh">
        <a className="bench-link" href="/tasks/samples">{tr("Sample library","样本库")} ↗</a>
        <span>{feed.data && tr("Updated ","更新于 ")+time(feed.data.at).slice(11)+" · UTC+8"}</span>
        <button type="button" onClick={()=>void feed.refetch()} disabled={feed.isFetching}>
          <RefreshCw className={feed.isFetching?"animate-spin":""} size={14}/>{tr("Refresh","刷新")}
        </button>
      </div>
    </header>
    <nav className="tc-tabs" aria-label={tr("Task types","任务类型")}>
      {tabs.map(key=>{
        const Icon=symbols[key];
        return <button type="button" key={key} aria-pressed={kind===key} onClick={()=>reset(key)}>
          <Icon size={16}/>{labels[key][lang]}<span>{key==="all" ? rows.length:rows.filter(x=>x.kind===key).length}</span>
        </button>;
      })}
    </nav>
    {feed.isError && <div role="alert" className="tc-warning">{tr("Refresh failed. Check the local services. Previous results may be stale.","刷新失败，请检查本机服务。当前保留上一次查询结果。")}</div>}
    {feed.data && !!(part || feed.data.skipped) && <div role="status" className="tc-warning">
      {tr("Incomplete task records","任务信息不完整")} {part} · {tr("Unreadable records","未能读取的记录")} {feed.data.skipped}
    </div>}
    {feed.isPending ? <div className="tc-blank"><LoaderCircle className="animate-spin"/>{tr("Checking task records…","正在核对任务记录…")}</div> :
      <div className="tc-work">
        <section className="tc-left" aria-label={tr("Task history","任务历史")}>
          <div className="tc-tools">
            <label className="tc-search"><Search size={16}/><input type="search" value={query}
              placeholder={tr("Search ID, image, date or model","搜索任务号、影像、日期或模型")} aria-label={tr("Search tasks","搜索任务")}
              onChange={e=>{setQuery(e.target.value);reroute();}}/></label>
            <div className="tc-selects">
              <ListFilter size={15}/>
              <select aria-label={tr("Status","任务状态")} value={state} onChange={e=>{setState(e.target.value);reroute();}}>
                <option value="">{tr("All statuses","全部状态")}</option>
                <option value="active">{tr("In progress","进行中")}</option>
                {(["succeeded","failed","cancelled","unknown"] as Status[]).map(k=><option key={k} value={k}>{statuses[k][lang]}</option>)}
              </select>
              <select aria-label={tr("Submitted by","提交来源")} value={source} onChange={e=>{setSource(e.target.value);reroute();}}>
                <option value="">{tr("All sources","全部来源")}</option>
                {(Object.keys(sources) as Source[]).map(k=><option key={k} value={k}>{sources[k][lang]}</option>)}
              </select>
              {!!(query||source||state) && <button type="button" title={tr("Clear filters","清除筛选")} aria-label={tr("Clear filters","清除筛选")} onClick={()=>reset(kind)}><X size={15}/></button>}
            </div>
          </div>
          <div className="tc-list-meta"><span role="status">{visible.length} {tr("tasks","项任务")}</span><span>{tr("Newest first · UTC+8","按提交时间倒序 · UTC+8")}</span></div>
          <div className="tc-list" key={kind+query+source+state}>
            {visible.map(task=>{
              const Icon=symbols[task.kind];
              return <button key={task.id} type="button" className="tc-row" aria-current={chosen===task ? "true":undefined}
                onClick={()=>go(kind,task.id)} data-run={task.id}>
                <span className="tc-row-icon"><Icon size={18}/></span>
                <span className="tc-row-text">
                  <span className="tc-line"><strong>{title(task,zh)}</strong><StatusTag task={task}/></span>
                  <span className="tc-line tc-row-result"><span>{task.kind==="maritime"?task.inputs[0]:task.observation||task.id.slice(0,8)}</span>
                    <span>{result(task,zh)}</span></span>
                  <span className="tc-line tc-row-foot"><span>{sources[task.source][lang]}</span>
                    <span>{time(task.created,true)}</span></span>
                </span>
                <ChevronRight size={15}/>
              </button>;
            })}
            {!visible.length && <div className="tc-blank">{tr("No matching tasks","没有符合条件的任务")}
              <button onClick={()=>reset()}>{tr("View all","查看全部")}</button></div>}
          </div>
        </section>
        {chosen ? <Details key={chosen.id} task={chosen} rows={rows} now={feed.data?.at}
          complete={feed.data?.gkbComplete===true} back={()=>go(kind,undefined,true)}/> :
          <div className="tc-blank">{run?tr("Task not found in this view","当前视图中未找到该任务"):tr("Select a task to view results","选择任务查看结果")}
          {run && <button onClick={()=>reset()}>{tr("View all tasks","查看全部任务")}</button>}</div>}
      </div>}
  </div>;
}

export default function TasksPage() {
  return <Suspense fallback={<div className="tc-blank">GeoNeMo…</div>}><Workspace/></Suspense>;
}
