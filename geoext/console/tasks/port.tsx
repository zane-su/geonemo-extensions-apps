import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Download, Eye, EyeOff, LoaderCircle, MapPin } from "lucide-react";
import { useLocalGeo } from "@/components/LocalGeo";
import { loadJson } from "./query";
import { count } from "./labels";
import { exportPoints } from "./export";
import type { Points, Task } from "./types";

export function Port({task}:{task:Task}) {
  const {tr}=useLocalGeo();
  const [score,setScore]=useState(0);
  const [id,setId]=useState("");
  const [show,setShow]=useState(true);
  const [failed,setFailed]=useState(false);
  const [scope,setScope]=useState("port");
  const request=useQuery({
    queryKey:["amd-vessel-candidates",task.id,task.sea?.tree],
    queryFn:({signal})=>loadJson<Points>("/tasks/points/"+task.id,signal),
    staleTime:300000, retry:1,
  });
  const {data}=request;
  const [west,south,east,north]=data?.box || [];
  const port=useMemo(()=> (data?.points||[]).filter(p=>p.lon>=west && p.lon<=east && p.lat>=south && p.lat<=north)
    .sort((a,b)=>b.score-a.score),[data,west,south,east,north]);
  const list=port.filter(p=>p.score>=score);
  const selected=list.find(p=>p.id===id) || list[0];
  const fileRows=scope==="port" ? list : (data?.points||[]).filter(p=>p.score>=score);
  if(request.isPending) return <div className="tc-blank"><LoaderCircle className="animate-spin"/>{tr("Checking all pages…","正在核对全部候选页…")}</div>;
  if(!data || data.total!==task.sea?.count || failed) return <div className="tc-warning">
    {tr("Could not verify this run’s port preview or candidates.","无法核对本次港区预览或候选数据。")}
    <button onClick={()=>{setFailed(false);void request.refetch();}}>{tr("Retry","重试")}</button></div>;
  return <div className="tc-port">
    <div className="tc-facts">
      <div><small>{tr("Full scene","整景候选")}</small><strong>{count(data.total)}</strong></div>
      <div><small>{tr("Port area","港区候选")}</small><strong>{count(port.length)}</strong></div>
      <div><small>{tr("Port · selected","港区 · 筛选后")}</small><strong className="tc-bright" aria-live="polite">{count(list.length)}</strong></div>
    </div>
    <div className="tc-map-tools">
      <span><MapPin size={14}/>{tr("Los Angeles · Long Beach","洛杉矶 · 长滩港区")}</span>
      <div role="group" aria-label={tr("Minimum score","最低得分")}>
        {[0,0.5,0.9].map(v=><button type="button" key={v} aria-pressed={v===score}
          onClick={()=>{setScore(v);setId("");}}>{v===0 ? tr("All","全部"):"≥ "+v}</button>)}
      </div>
    </div>
    <div className="tc-map">
      <div className="tc-plane">
        <img src={task.sea!.preview} width="880" height="832" alt={tr("North-up port scene","港区影像，北向上")} onError={()=>setFailed(true)}/>
        {show && <svg viewBox="0 0 880 832" aria-hidden="true">
          {list.map(p=><circle key={p.id} cx={880*(p.lon-west)/(east-west)} cy={832*(north-p.lat)/(north-south)}
            r={p===selected?14:8} className={p===selected?"picked":""}
            onClick={()=>setId(p.id)}><title>{p.id+" · "+p.score.toFixed(4)}</title></circle>)}
        </svg>}
      </div>
      <button type="button" className="tc-eye" aria-pressed={show} onClick={()=>setShow(!show)}>
        {show?<Eye size={14}/>:<EyeOff size={14}/>}{show?tr("Hide points","隐藏标注"):tr("Show points","显示标注")}
      </button>
      <span className="tc-north" aria-label={tr("North","北")}>↑ N</span>
    </div>
    <div className="tc-map-legend">
      {selected ? <>
        <select value={selected.id} onChange={e=>{setId(e.target.value);setShow(true);}} aria-label={tr("Port candidate by score","按得分选择港区候选")}>
          {list.map(p=><option key={p.id} value={p.id}>{"#"+p.id.split("-").pop()+" · "+p.score.toFixed(4)}</option>)}
        </select>
        <span>{selected.lon.toFixed(5)}°, {selected.lat.toFixed(5)}°</span>
      </> : <span>{tr("No port candidates match this score.","当前阈值下没有港区候选。")}</span>}
    </div>
    <div className="tc-download">
      <select aria-label={tr("Download area","导出范围")} value={scope} onChange={e=>setScope(e.target.value)}>
        <option value="port">{tr("Port","港区")}</option><option value="full">{tr("Full scene","整景")}</option>
      </select>
      <span>{tr("Export ","导出 ")}{count(fileRows.length)}{tr(" rows"," 条")}</span>
      {(["csv","geojson"] as const).map(fmt=><button key={fmt} disabled={!fileRows.length}
        onClick={()=>exportPoints(task,fileRows,scope==="port",score,fmt)}>
        <Download size={13}/>{fmt==="csv"?"CSV":"GeoJSON"}</button>)}
    </div>
    <p className="tc-note">{tr("Scores are uncalibrated. Detections may repeat across scenes.",
      "得分未经概率校准。候选可能重复，不能直接用来统计独立船只。")}
      {task.sea!.sensor==="sentinel-1" && tr(" SAR positions use the native grid without terrain correction.",
        "SAR 使用原始网格定位，未做地形校正。")}</p>
  </div>;
}
