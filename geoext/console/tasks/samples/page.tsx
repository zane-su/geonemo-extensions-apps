"use client";

import {Suspense,useState} from "react";
import {useSearchParams} from "next/navigation";
import {useQuery} from "@tanstack/react-query";
import {loadJson} from "../query";
import {QualityReadout,pct,type Quality} from "../quality";
import {useAgentUrl,useLocalGeo} from "@/components/LocalGeo";
import {Series} from "./series";
import "../tasks.css";

type Item={date?:string;quality?:Quality;sample_id:string;name:string;region?:string;label?:string;split:string;labeled:boolean;
  width:number;height:number;crs?:string;bounds?:number[];scene?:string;boxes_xyxy?:number[][]};
type Dataset={timeseries?:{sites:number};quality_summary?:{cloud_assessed:number;low_cloud:number};dataset:string;version:string;title:string;size:number;bands:string[];dimensions:string[];labeled:number;
  capabilities:Record<string,string[]>;facets:Record<string,Record<string,number>>;items:Item[]};
const image=(d:Dataset,r:Item)=>"/tasks/samples/image/"+d.version+"/"+r.sample_id;
const keys=["split","region","label"] as const;
function Gallery({name,initial}:{name:string;initial:string}) {
  const {tr}=useLocalGeo();
  const [q,search]=useState(initial);
  const params=useSearchParams();
  const [filters,filter]=useState<Record<string,string>>(params.get("quality")==="low"?{cloud:"5",clear:"90",sort:"clear"}:{});
  const [focus,select]=useState("");
  const {data:d,isError}=useQuery({queryKey:["sample-items",name],queryFn:({signal})=>
    loadJson<Dataset>("/tasks/samples/catalog?dataset="+name,signal)});
  if(!d)return <p>{isError?tr("Dataset unavailable","无法读取样本"):tr("Loading…","加载中…")}</p>;
  const labels={label:tr("Class","类别"),region:tr("Region","地区"),split:tr("Split","划分")};
  const optical=d.capabilities.sample_quality?.includes("optical");
  const rows=d.items.filter(r=>(!filters.cloud||(r.quality?.cloud_pct!=null&&r.quality.cloud_pct<=Number(filters.cloud)))&&
    (!filters.clear||(r.quality?.clear_pct!=null&&r.quality.clear_pct>=Number(filters.clear)))&&
    (!filters.labeled||r.labeled)&&keys.every(k=>!filters[k]||filters[k]===r[k])&&
    [r.sample_id,r.name,r.region,r.label,r.scene].join(" ").toLowerCase().includes(q.trim().toLowerCase()));
  if(filters.sort==="clear")rows.sort((a,b)=>(b.quality?.clear_pct??-1)-(a.quality?.clear_pct??-1)||
    (a.quality?.cloud_pct??101)-(b.quality?.cloud_pct??101)||a.sample_id.localeCompare(b.sample_id));
  const row=rows.find(r=>r.sample_id===focus)||rows[0];
  return <>
    <div className="sb-bar">
      <label className="tc-search"><input aria-label={tr("Search samples","搜索样本")} type="search" value={q}
        placeholder={tr("ID, class, filename","编号、类别、文件名")} onChange={e=>search(e.target.value)}/></label>
      {keys.map(k=>Object.keys(d.facets[k]).length>0&&<select key={k} value={filters[k]||""}
        aria-label={labels[k]} onChange={e=>filter({...filters,[k]:e.target.value})}>
        <option value="">{tr("All ","全部")}{labels[k]}</option>
        {Object.entries(d.facets[k]).map(([v,n])=><option key={v} value={v}>{v} · {n}</option>)}
      </select>)}
      <span role="status">{rows.length} / {d.size}{d.timeseries?" · "+d.timeseries.sites+tr(" sites"," 个地点"):""}</span>
      <button className="bench-link" onClick={()=>{filter({});search("");select("");}}>{tr("Clear","重置")}</button>
    </div>
    {optical&&<div className="sb-bar sb-qfilter">
      <button className="sb-preset" aria-pressed={filters.cloud==="5"&&filters.clear==="90"} onClick={()=>{filter({...filters,cloud:"5",clear:"90",sort:"clear"});select("")}}>
        {tr("Low cloud","低云样本")} · ≤ 5% / ≥ 90%</button>
      {(["cloud","clear"] as const).map(k=><label key={k}>{k==="cloud"?tr("Cloud ≤","云量 ≤"):tr("Clear ≥","可见地表 ≥")}
        <input type="number" min={0} max={100} step="any" placeholder="—" value={filters[k]||""}
          onChange={e=>filter({...filters,[k]:e.target.value})}/>%</label>)}
      <label><input type="checkbox" checked={!!filters.labeled} onChange={e=>filter({...filters,labeled:e.target.checked?"yes":""})}/> {tr("Labeled","仅有标注")}</label>
      <label><input type="checkbox" checked={filters.sort==="clear"} onChange={e=>filter({...filters,sort:e.target.checked?"clear":""})}/> {tr("Clearest first","优先可见地表")}</label>
    </div>}
    <div className="sb-work">
      <section className="sb-grid">
        {rows.map(r=><button key={r.sample_id} aria-pressed={row===r} onClick={()=>select(r.sample_id)}>
          <img src={image(d,r)} loading="lazy" alt={r.sample_id}/>
          <strong>{r.date?r.date+" · "+r.region:r.region||r.label||r.name}</strong><span>{r.sample_id} · {r.split}</span>
          {optical&&<span>{tr("Cloud ","云 ")}{pct(r.quality?.cloud_pct)} · {tr("Clear ","可见 ")}{pct(r.quality?.clear_pct)}</span>}
        </button>)}
        {!row&&<p>{tr("No matches","未找到匹配样本")}</p>}
      </section>
      {row&&<aside className="sb-focus">
        <div className="sb-bar"><strong>{row.sample_id}</strong>
          <a className="bench-link" href={"/tasks/samples?dataset="+name+"&id="+row.sample_id}>{tr("Permalink","单张链接")} ↗</a></div>
        <div className="sb-image"><img src={image(d,row)} alt={row.name}/>
          {row.boxes_xyxy&&<svg viewBox={"0 0 "+row.width+" "+row.height}>{row.boxes_xyxy.map(([x,y,u,v],i)=>
            <rect key={i} x={x} y={y} width={u-x} height={v-y} stroke="#ffce46" strokeWidth="2" fill="none"/>)}</svg>}</div>
        <p>{row.name}{row.label && row.date && " · "+row.label.replaceAll("_"," ")}</p>
        {d.timeseries&&<Series dataset={name} version={d.version} id={row.sample_id} go={id=>{
          filter({});search("");select(id);
          window.history.replaceState(null,"","/tasks/samples?dataset="+name+"&id="+id);
        }}/> }
        {row.quality&&<QualityReadout q={row.quality} detail/>}
        <p>{row.width} × {row.height} · {row.split} · {row.region||row.label} · {row.labeled?tr("Labeled","有标注"):tr("No valid labels","无有效标注")}</p>
        {row.boxes_xyxy&&<p>{tr("Reference boxes","人工标注框")} · {row.boxes_xyxy.length}</p>}
        <p>{d.bands.join(" / ")}</p><p>{row.crs||tr("Pixel coordinates","像素坐标")}</p>
        <h3>{tr("Compatible methods","可用方法")}</h3><p>{[...new Set(Object.values(d.capabilities).flat())].join(" · ")}</p>
        <p title={d.version}>{tr("Version","版本")} {d.version.slice(0,12)} · {tr("Labeled","有标注")} {d.labeled}/{d.size}</p>
      </aside>}
    </div>
  </>;
}
function Library(){
  const {tr}=useLocalGeo();
  const agent=useAgentUrl();
  const params=useSearchParams();
  const {data,isError}=useQuery({queryKey:["sample-index"],queryFn:({signal})=>loadJson<{datasets:Dataset[]}>("/tasks/samples/catalog",signal)});
  const sets=data?.datasets||[];
  const active=sets.find(d=>d.dataset===params.get("dataset"))||sets[0];
  const initial=params.get("id")||"";
  return <main className="tc-root sb-root">
    <div className="tc-header"><div><h1>{tr("Sample library","基准样本库")}</h1>
      <div className="tc-sub">{sets.length} {tr("datasets","个数据集")} · {sets.reduce((s,d)=>s+d.size,0)} {tr("samples","个样本")}</div></div>
      <div className="sb-bar"><a className="bench-link" href="/tasks?kind=benchmark">{tr("Results","基准评测")} ↗</a>
        <a className="bench-link" href={agent} target="_blank" rel="noreferrer">Pi Agent ↗</a></div></div>
    <nav className="tc-tabs">{sets.map(d=><button key={d.dataset} aria-pressed={active===d}
      onClick={()=>window.history.pushState(null,"","/tasks/samples?dataset="+d.dataset)}>{d.title}<span>{d.size}</span></button>)}</nav>
    {isError&&<p role="alert">{tr("Catalog unavailable","目录服务不可用")}</p>}
    {active&&<Gallery key={active.dataset+initial+params.get("quality")} name={active.dataset} initial={initial}/>}
  </main>;
}
export default function Samples(){return <Suspense><Library/></Suspense>;}
