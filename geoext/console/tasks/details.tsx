import { useState, type ReactNode } from "react";
import { ArrowLeft, ArrowUpRight, Check, Copy, FileText, Info, Timer } from "lucide-react";
import { useLocalGeo } from "@/components/LocalGeo";
import { duration, labels, phaseNames, sources, time, title } from "./labels";
import { type Task, pending } from "./types";
import { Port } from "./port";
import { StatusTag } from "./status";
import { Earth } from "./earth";
import { Benchmark } from "./benchmark";

function Pair({label,children}:{label:string;children:ReactNode}) {
  if (children===null || children===undefined || children===false || children==="") return null;
  return <div><dt>{label}</dt><dd>{children}</dd></div>;
}

function TideChart({task}:{task:Task}) {
  const {tr}=useLocalGeo();
  const data=task.series!;
  const lo=Math.floor(Math.min(...data.flat())*2)/2;
  const hi=Math.ceil(Math.max(...data.flat())*2)/2;
  const x=(i:number)=>42+432*i/(data.length-1);
  const y=(v:number)=>154-130*(v-lo)/(hi-lo || 1);
  return <figure className="tc-water">
    <figcaption>NOAA 9410660 · {task.water!.datum} · 18:00 UTC</figcaption>
    <svg viewBox="0 0 500 190" role="img" aria-label={tr("Observed and predicted water level in metres","实测水位与预报潮位对比，单位米")}>
      {[hi,(lo+hi)/2,lo].map((v,i)=><g key={i}><path d={"M42 "+y(v)+"H474"} stroke="#39413f" strokeDasharray="4 3"/>
        <text x="32" y={y(v)+4} textAnchor="end">{v.toFixed(2)}</text></g>)}
      {["#8ed6fb","#b1ef4b"].map((color,i)=>{
        const j=1-i;
        return <g key={color}>
          <polyline fill="none" strokeWidth={2} stroke={color} points={data.map((d,k)=>x(k)+","+y(d[j])).join(" ")}/>
          {data.map((d,k)=><circle key={k} cx={x(k)} cy={y(d[j])} r={k===data.length-1?4:2.3} fill={color}>
            <title>{d[j].toFixed(3)} m</title></circle>)}
        </g>;
      })}
      {[0,10,20,data.length-1].map(i=><text key={i} x={x(i)} y="177" textAnchor="middle">
        {new Date(Date.parse(task.observation!+"T00:00:00Z")-(data.length-1-i)*86400000).toISOString().slice(5,10)}
      </text>)}
    </svg>
    <div><span className="tc-bright">● {tr("Observed","实测")} (m)</span><span style={{color:"#8ed6fb"}}>● {tr("Predicted","潮位预报")} (m)</span></div>
  </figure>;
}

function CaseResults({task}:{task:Task}) {
  const {tr}=useLocalGeo();
  const {change:c,match:m,water:w}=task;
  if (!c && !m && !w) return null;
  return <>
    {task.legacy && <div className="tc-warning">{tr("Earlier reconstruction. The synthetic TIFF checksums differ from the official example.",
      "早期复现批次。合成 TIFF 摘要与官方示例不同，实测窗口另行计算。")}</div>}
    <div className="tc-facts">
      {c && <>
        <div><small>{tr("Changed pixels","变化像素")}</small><strong>{c.changed}</strong></div>
        <div><small>{tr("Observable area","占可观测区")}</small><strong>{c.pct_of_observable}%</strong></div>
        <div><small>{tr("Area (m²)","变化面积 (m²)")}</small><strong>{c.area_m2}</strong></div>
      </>}
      {m && <>
        <div><small>{tr("Valid IoU","有效掩膜 IoU")}</small><strong>{m.valid_iou.toFixed(4)}</strong></div>
        <div><small>{tr("Common area (km²)","共同有效面积 (km²)")}</small><strong>{m.valid_common_km2.toFixed(4)}</strong></div>
        <div><small>{tr("Valid overlap","有效交集像素")}</small><strong>{m.overlap}</strong></div>
      </>}
      {w && <>
        <div><small>{tr("Observed (m)","实测水位 (m)")}</small><strong>{w.height.value_m.toFixed(3)}</strong></div>
        <div><small>{tr("Predicted (m)","潮位预报 (m)")}</small><strong>{w.predicted_m.toFixed(3)}</strong></div>
        <div><small>{tr("Level z-score","水位 z 分数")}</small><strong>{w.height.z.toFixed(4)}</strong></div>
      </>}
    </div>
    {w?<TideChart task={task}/>:
      <div className="tc-pair">
        {task.inputs.map((input,i)=><figure key={input}>
          <img src={"/tasks/files/cases/"+task.batch+"/"+task.kind+"-"+i+".png"} alt={input} width="128" height="128"/>
          <figcaption>{c?c.dates_utc[i]:i===0?"Sentinel-2 · RGB":"Sentinel-1 · VV"}</figcaption>
        </figure>)}
      </div>}
    <p className="tc-note">
      {c && tr("Brightness change on the observable grid. This does not identify the cause.","按可观测网格计算亮度变化，不能据此判断变化原因。")}
      {m && tr("The overlap measures valid coverage, not pixel-level alignment.","有效掩膜重叠反映覆盖情况，不能据此判定像素级配准精度。")}
      {w && <>{w.height.status==="within_baseline"?tr("Within baseline. ","实测水位在基线范围内。"):tr("Review the baseline comparison. ","请核对基线对照结果。")}
        {tr("Station data only. Statistical deviation is not a hazard warning.","数据来自潮位站。统计偏离不能作为灾害预警。")}</>}
    </p>
  </>;
}

export function Details({task,now,complete,back,rows}:{task:Task;now?:string;complete:boolean;back:()=>void;rows:Task[]}) {
  const {zh,tr}=useLocalGeo();
  const [copied,setCopied]=useState("");
  const {sea,change,match,water}=task;
  const age=now && task.started && pending(task.status) ? (Date.parse(now)-Date.parse(task.started))/1000:undefined;
  async function copy() {
    try {
      await navigator.clipboard.writeText(location.origin+"/tasks?run="+task.id);
      setCopied("ok");
    } catch { setCopied("error"); }
    setTimeout(()=>setCopied(""),2500);
  }
  return <article className="tc-detail" aria-label={tr("Task details","任务详情")}>
    <button type="button" className="tc-back" onClick={back}><ArrowLeft size={15}/>{tr("Back to tasks","返回任务列表")}</button>
    <div className="tc-heading">
      <div>
        <div className="tc-origin">
          <StatusTag task={task}/><span>{sources[task.source][zh?1:0]}</span>
          <span><Timer size={13}/>{duration(task.elapsed??age)}{task.batch?.endsWith("-all")?tr(" / batch"," / 批次"):""}</span>
        </div>
        <h2>{task.kind==="maritime"?labels.maritime[zh?1:0]:title(task,zh)}</h2>
        <p>{task.kind==="maritime"?title(task,zh)+" · ":""}{task.observation || "—"}{task.kind==="benchmark"?" · "+task.earth?.version?.slice(0,10):task.earth?" · Sentinel-2 · 128 × 128":" UTC"}</p>
      </div>
      <div className="tc-cta">
        {task.report && <a className="tc-primary" href={task.report} target="_blank" rel="noreferrer">
          <FileText size={15}/>{task.sea?tr("Scene report","整景报告"):tr("View report","查看报告")}<ArrowUpRight size={14}/></a>}
        <button type="button" title={tr("Copy task link","复制任务链接")} aria-label={tr("Copy task link","复制任务链接")} onClick={copy}>
          {copied==="ok"?<Check size={15}/>:<Copy size={15}/>}</button>
      </div>
    </div>
    {copied && <p role="status" className="tc-note">{copied==="ok"?tr("Link copied","已复制任务链接"):tr("Copy unavailable. Use the task ID below.","无法访问剪贴板，可复制下方任务号。")}</p>}
    {pending(task.status) && <p className="tc-live"><RadarPulse/>{phaseNames[task.phase]?.[zh?1:0] || task.phase}
      {" · "}{tr("Checking every 5 s","每 5 秒更新")}</p>}
    {task.partial && <p className="tc-warning">{tr("Some live data is unavailable. Archived details may be shown.","实时数据不完整。下方可能包含上次归档的结果。")}</p>}
    {task.error && <p className="tc-warning">{tr("Error code","失败原因")} · {task.error}</p>}
    {sea?.preview && sea.count!=null && task.status==="succeeded" ? <Port task={task}/> :
      sea?.count!=null && <div className="tc-live">{tr("Full scene candidates","整景候选")} · {sea.count}</div>}
    {task.kind!=="maritime" && <CaseResults task={task}/>}
    {task.earth && (task.kind==="benchmark"?<Benchmark task={task} rows={rows}/>:<Earth task={task} rows={rows}/>)}
    {!task.earth && !task.report && task.status==="succeeded" && <p className="tc-note">{tr("This run has no verified visual report yet.","本次任务还没有可核对的可视化报告。")}</p>}
    <div className="tc-knowledge"><Info size={15}/><b>GKB</b>
      {task.gkb?<a href={"/gkb/"+task.gkb}>{tr("Published · view finding","已发布 · 查看知识条目")} ↗</a>:
        !complete?tr("Publication not verified","发布状态待核实"):
        sea?.draft==="oversize"?tr("Unpublished · draft exceeds the size limit","未发布 · 草稿超过大小限制"):
        sea?.draft==="validated"?tr("Unpublished · draft validated","未发布 · 草稿已校验"):
        tr("No publication linked to this run","未查到关联发布记录")}
    </div>
    <h3>{tr("Run details","运行详情")}</h3>
    <dl className="tc-meta">
      <Pair label={tr("Run ID","任务号")}><code>{task.id}</code></Pair>
      {(task.earth || task.batch?.endsWith("-all")) && task.batch && <Pair label={tr("Batch","联合批次")}><code>{task.batch}</code></Pair>}
      <Pair label={tr("Submitted","提交时间")}>{time(task.created)} UTC+8</Pair>
      {task.started && task.started!==task.created && <Pair label={tr("Started","开始执行")}>{time(task.started)} UTC+8</Pair>}
      {task.completed && <Pair label={tr("Completed","结束时间")}>{time(task.completed)} UTC+8</Pair>}
      <Pair label={tr("Inputs","输入记录")}>{task.inputs.join(" / ")}</Pair>
      <Pair label={tr("Product","数据产品")}>{sea?.product}</Pair>
      <Pair label={tr("Model","模型")}>{task.model}</Pair>
      {sea && <>
        <Pair label={tr("Preprocessing","预处理")}>{sea.profile}</Pair>
        {sea.width && <Pair label={tr("Resolution","影像尺寸")}>{sea.width} × {sea.height} px</Pair>}
        {sea.threads && <Pair label={tr("Runtime","推理环境")}>CPU · {sea.dtype} · {sea.threads} {tr("threads","线程")} · PyTorch {sea.version}</Pair>}
        {sea.tile && <Pair label={tr("Tiles","分块参数")}>{sea.tile} px
          {sea.stride && " · "+tr("stride ","步长 ")+sea.stride}
          {sea.overlap && " · "+tr("overlap ","重叠 ")+sea.overlap}
          {sea.batchSize && " · "+tr("batch ","批量 ")+sea.batchSize}</Pair>}
        {task.report && <Pair label={tr("Report source","报告来源")}>{sea.hosted?"GeoNeMo Services":"Maritime Skill"}</Pair>}
      </>}
      {change && <Pair label={tr("Settings","计算参数")}>{change.grid} · {tr("threshold ","阈值 ")}{change.threshold} · {change.observable} {tr("observable pixels","个可观测像素")}</Pair>}
      {match && <><Pair label={tr("Acquired","采集时间")}>{match.times_utc.eo.slice(11,19)} / {match.times_utc.sar.slice(11,19)} UTC</Pair>
        <Pair label={tr("Selection","配对规则")}>{tr("Shortest interval after spatial filtering","空间达标后取时间差最小")} · {match.gap}</Pair></>}
      {water && <Pair label={tr("Baseline","基线")}>{water.height.samples} {tr("days at 18:00 UTC","天 · 每日 18:00 UTC")} · |z| ≥ 2</Pair>}
      <Pair label={sea||task.earth?tr("Model revision","模型版本"):tr("GeoNeMo revision","框架版本")}>{task.revision}</Pair>
      <Pair label={tr("Checkpoint","权重摘要")}>{sea?.checkpoint}</Pair>
    </dl>
    <p className="tc-credit">{water?"NOAA CO-OPS · 9410660":"Contains modified Copernicus Sentinel data (2026)"}</p>
  </article>;
}

function RadarPulse() { return <span className="tc-pulse" aria-hidden="true"/>; }
