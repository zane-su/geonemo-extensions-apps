"use client";

import {useQuery} from "@tanstack/react-query";
import {useState} from "react";
import {useLocalGeo} from "@/components/LocalGeo";
import {loadJson} from "../query";
import {pct} from "../quality";

type Reading = {
  date:string; ndvi_median?:number|null; clear_pct?:number; vv_db?:number; vh_db?:number;
  expert_cloud_pct?:number|null; cloud_pct?:number|null; cloud_iou?:number|null;
};
type Data = {
  scene:string; selected_date:string; series:Record<string,{observations:Reading[];summary:{pooled_cloud_iou?:number|null}}>;
  views:{date:string;sample_id:string;s1a_date?:string;s1d_date?:string}[];
};
const number=(v?:number|null)=>v==null?"—":v.toFixed(3);

export function Series({dataset,version,id,go}:{dataset:string;version:string;id:string;go:(id:string)=>void}) {
  const {tr}=useLocalGeo();
  const [orbit,setOrbit]=useState("S2");
  const {data,isError}=useQuery({queryKey:["sample-series",version,id],queryFn:({signal})=>
    loadJson<Data>("/tasks/samples/catalog?dataset="+dataset+"&version="+version+"&id="+id,signal)});
  if(!data)return <p>{isError?tr("Series unavailable","时序不可用"):tr("Loading time series…","正在读取时序…")}</p>;
  const farm=!!data.series.S1A;
  const chosen=data.views.find(v=>v.sample_id===id);
  const records=data.series[orbit].observations;
  const radar=orbit!=="S2";
  const values=records.map(r=>radar?r.vv_db:farm?((r.clear_pct??0)>=90?r.ndvi_median:null):r.cloud_pct);
  const dates=records.map(r=>Date.parse(r.date));
  const active=radar?(orbit==="S1A"?chosen?.s1a_date:chosen?.s1d_date):data.selected_date;
  const lo=radar?Math.floor(Math.min(...values.map(v=>v??0))):farm?-1:0;
  const hi=radar?Math.max(lo+1,Math.ceil(Math.max(...values.map(v=>v??0)))):farm?1:100;
  const x=(i:number)=>28+292*(dates[i]-dates[0])/Math.max(1,dates[dates.length-1]-dates[0]);
  const y=(v:number)=>9+65*(hi-v)/(hi-lo);
  const caption=radar?"VV · dB":farm?tr("Median NDVI · clear ≥ 90%","NDVI 中位数 · 可见地表 ≥ 90%"):tr("Cloud cover · OCM / expert","云量 · OCM / 专家");
  return <section className="sb-series" data-series={data.scene}>
    <div className="sb-split"><b>{tr("Site","地点")} {data.scene}</b><span>{caption}</span></div>
    <div className="sb-dates">{data.views.map(v=><button type="button" key={v.sample_id} aria-pressed={v.sample_id===id}
      onClick={()=>go(v.sample_id)} title={v.sample_id}>{v.date.slice(2)}</button>)}</div>
    {farm&&<div className="sb-orbits">{[["S2","S2"],["S1A",tr("S1 ↑","S1 升轨")],["S1D",tr("S1 ↓","S1 降轨")]].map(([k,t])=>
      <button key={k} type="button" aria-pressed={orbit===k} onClick={()=>setOrbit(k)}>{t} · {data.series[k].observations.length}</button>)}</div>}
    <svg viewBox="0 0 334 94" role="img" aria-label={caption}>
      {[hi,(hi+lo)/2,lo].map(v=><g key={v}><path d={"M26 "+y(v)+" H325"} stroke="currentColor" opacity=".16"/><text x={22} y={y(v)+3} textAnchor="end">{v}</text></g>)}
      {records.map((r,i)=>{
        const v=values[i],prior=values[i-1];
        return <g key={r.date+i}>
          {r.date===active&&<path d={"M"+x(i)+" 5V76"} stroke="currentColor" opacity=".4" strokeDasharray="2 2"/>}
          {v!=null&&prior!=null&&<line x1={x(i-1)} x2={x(i)} y1={y(prior)} y2={y(v)} stroke="var(--tc-green)" opacity=".7"/>}
          {v!=null&&<circle cx={x(i)} cy={y(v)} r={r.date===active?3.7:2.2} fill="var(--tc-green)"><title>{r.date+" · "+number(v)}</title></circle>}
          {!farm&&r.expert_cloud_pct!=null&&<circle cx={x(i)} cy={y(r.expert_cloud_pct)} r={4} fill="none" stroke="#d78b33" strokeWidth="1.7"><title>{r.date+" · CM1 "+pct(r.expert_cloud_pct)}</title></circle>}
        </g>;
      })}
      <text x="27" y="91">{records[0].date}</text><text x="324" y="91" textAnchor="end">{records[records.length-1].date}</text>
    </svg>
    <p>{farm?tr("Selected date ","所选日期 ")+active+(!radar?tr(" · Gaps indicate low coverage"," · 低覆盖日期留空"):""):
      tr("● OCM · ○ CM1 · pooled IoU ","● 估算 · ○ 专家 · 五期合并 IoU ")+number(data.series.S2.summary.pooled_cloud_iou)}</p>
    <details><summary>{tr("All observations","所有观测")} · {records.length}</summary>
      <table><thead><tr>{[tr("Date","日期"),...(radar?["VV (dB)","VH (dB)"]:farm?["NDVI",tr("Clear","可见地表")]:["OCM","CM1","IoU"])].map(k=><th key={k}>{k}</th>)}</tr></thead>
      <tbody>{records.map((r,i)=><tr key={i} data-active={r.date===active}><td>{r.date}</td>
        {(radar?[number(r.vv_db),number(r.vh_db)]:farm?[number(r.ndvi_median),pct(r.clear_pct)]:[pct(r.cloud_pct),pct(r.expert_cloud_pct),number(r.cloud_iou)]).map((v,j)=><td key={j}>{v}</td>)}</tr>)}</tbody></table>
    </details>
  </section>;
}
