import {useState} from "react";
import {useSearchParams} from "next/navigation";
import {useLocalGeo} from "@/components/LocalGeo";
import type {Task} from "./types";
import {count,result} from "./labels";
import {CloudLegend,Conditions,pct,QualityReadout,type Quality} from "./quality";

type Frame={id:string;quality?:Quality;qa?:string;other?:string;label?:string;name?:string;index:number;source:string;layer:string;truth?:string;sar?:string;
  pixels?:number;instances?:number;reference_boxes?:number;status?:string;iou?:number;correct?:boolean;winner?:string;
  hits?:{id:string;score:number;label:string}[];scores?:number[];boxes?:number[]};

export function Benchmark({task,rows}:{task:Task;rows:Task[]}) {
  const {zh,tr}=useLocalGeo();
  const query=useSearchParams();
  const [selected,choose]=useState(()=>Math.max(0,(task.earth!.frames as unknown as Frame[]).findIndex(item=>item.id===query.get("sample"))));
  const [hit,rank]=useState(0);
  const [view,show]=useState<"source"|"sar"|"truth"|"qa">("source");
  const e=task.earth!;
  const related=rows.filter(r=>r.kind==="benchmark"&&(r.id===task.id||(task.batch && r.batch===task.batch)||
    e.parents.includes(r.id)||r.earth?.parents.includes(task.id))).reverse();
  const frames=e.frames as unknown as Frame[];
  const f=frames[selected];
  const url=(name:string)=>"/tasks/earth-files/"+task.id+"/"+name;
  const img=(id:string)=>"/tasks/samples/image/"+e.version+"/"+id;
  const source=(id:string)=>"/tasks/samples?dataset="+e.dataset+"&id="+id;
  const s=e.stats||{};
  const quality=e.operation==="sample_quality";
  const screen=e.operation==="sample_screen";
  const search=e.operation==="sample_rank";
  const water=!!f?.truth;
  const h=f?.hits?.[hit];
  const peers=related.flatMap(r=>{
    if(r.status!=="succeeded"||r.earth?.version!==e.version||!r.earth||!f)return [];
    const frame=(r.earth.frames as unknown as Frame[]).find(x=>x.id===f.id&&x.truth);
    return frame?[{r,frame}]:[];
  });
  const sameGroup=peers.filter(({r})=>r.inputs.length===task.inputs.length&&r.inputs.every((id,i)=>id===task.inputs[i]));
  const fixed=(v?:number|null)=>v==null?"—":v.toFixed(4);
  const facts=quality?[
    [tr("Considered","条件内样本"),s.examined],[tr("Eligible","质量达标"),s.eligible],[tr("Selected","实际入选"),s.selected]]:
    search?[
    [tr("Queries","查询数"),s.queries],[tr("Top-1 hits","首位同类"),s.top1_correct==null?"—":s.top1_correct+" / "+s.scored],
    ["Precision@"+s.k,s.precision_at_k==null?"—":(s.precision_at_k*100).toFixed(1)+"%"]]:
    screen?[[tr("Scenes","源场景"),s.held_out_scenes],[tr("Positive picks","筛中正片"),s.positive_chips_selected+" / "+s.held_out_scenes],
    [tr("Boxes retained","保留人工框"),s.boxes_in_selected_chips+" / "+s.boxes_total]]:
    water?[[tr("Images","影像组"),s.images],[tr("Scored","可评分"),s.scored+" / "+s.images],["Micro IoU",fixed(s.micro_iou)]]:
    [[tr("Images","图像"),s.images],[tr("Nonempty","非空预测"),s.nonempty],[tr("Predicted pixels","预测像元"),count(s.pixels??0)]];
  const summary=(row:Frame)=>quality?(row.quality?.clear_pct!=null?tr("Cloud ","云 ")+pct(row.quality.cloud_pct):tr("Clipped ","纯黑白 ")+pct(row.quality?.clipped_pct)):search?(row.hits?.[0].label||"#1"):screen?(!row.winner?tr("Tie","平局"):row.correct?tr("Hit","正片"):tr("Miss","负片")):
    water?(row.status==="scored"?fixed(row.iou):tr("Unscored","不可评分")):count(row.pixels??0)+" px";
  return <section className="ep sb-task">
    <nav className="ep-related"><a href={"/tasks/samples?dataset="+e.dataset}>{tr("Library","样本库")} ↗</a>
      {related.length>1&&related.map(r=><a key={r.id} aria-current={r.id===task.id?"page":undefined} href={"/tasks?run="+r.id+(f?"&sample="+f.id:"")}>
        {e.parents.includes(r.id)?tr("Input · ","输入 · "):""}{r.model?.split(" · ")[0]} · {result(r,zh)}</a>)}</nav>
    {f&&<>
      <div className="tc-facts">{facts.map(([k,v])=><div key={String(k)}><small>{k}</small><strong>{v}</strong></div>)}</div>
      {quality&&<Conditions args={e.args}/>}
      {water&&s.evaluable_pixels!=null&&<p className="tc-note">{tr("Evaluation pixels ","参与评测像元 ")}{count(s.evaluable_pixels)} · {tr("Nonempty predictions ","非空预测 ")}{s.nonempty}/{s.images} · {tr("Both empty ","双方均无水体 ")}{s.empty_union} · {tr("Unlabeled ","无有效标注 ")}{s.no_valid_labels}</p>}
      {quality&&s.mean_cloud_pct!=null&&<p className="tc-note">{tr("Selected · mean cloud ","入选样本平均云量 ")}{pct(s.mean_cloud_pct)} · {tr("max cloud ","最高云量 ")}{pct(s.max_cloud_pct)} · {tr("min clear ","最低可见地表 ")}{pct(s.min_clear_pct)}</p>}
      {quality&&sameGroup.length>0&&<table className="sb-comparison">
        <caption>{tr("Water extraction on this selection","同批水体分割结果")}</caption>
        <thead><tr><th>{tr("Method","方法")}</th><th>{tr("Nonempty","非空")}</th><th>{tr("Scored","可评分")}</th><th>Micro IoU</th></tr></thead>
        <tbody>{sameGroup.map(({r})=><tr key={r.id}>
          <td><a className="bench-link" href={"/tasks?run="+r.id+"&sample="+f.id}>{r.model?.split(" · ")[0]} ↗</a></td>
          <td>{r.earth?.stats?.nonempty}/{r.inputs.length}</td><td>{r.earth?.stats?.scored}/{r.inputs.length}</td>
          <td>{fixed(r.earth?.stats?.micro_iou)}</td>
        </tr>)}</tbody></table>}
      <div className="ep-title"><span>{selected+1} / {frames.length}　{f.name||f.label||f.id}</span>
        {f.quality&&frames.length>1&&<div className="sb-bar sb-switch">
          <button type="button" disabled={!selected} onClick={()=>choose(selected-1)}>{tr("← Prev","← 上一张")}</button>
          <button type="button" disabled={selected===frames.length-1} onClick={()=>choose(selected+1)}>{tr("Next →","下一张 →")}</button></div>}
        {water?<div className="sb-bar">{(["source","sar","qa","truth"] as const).map((k,i)=>f[k]&&<button key={k}
          aria-pressed={view===k} onClick={()=>show(k)}>{["RGB","SAR",tr("Cloud mask","云影图"),tr("Reference","人工标签")][i]}</button>)}</div>:<span>{e.args.prompt}</span>}</div>
      {f.quality&&<QualityReadout q={f.quality}/>}
      {(quality||view==="qa")&&f.quality?.clear_pct!=null&&<CloudLegend/>}
      <div className="tc-pair">
        <figure><img src={url(f[view]||f.source)} alt={f.id}/><figcaption>
          <a className="bench-link" href={source(f.id)}>{f.id} ↗</a> · {screen?(!f.winner?tr("Tie","平局"):tr("Selected","入选片")):search?tr("Query","查询图"):view==="truth"?tr("Reference","人工标签"):view==="sar"?"SAR VV":view==="qa"?tr("Cloud mask","云影图"):"RGB"}
          {screen&&" · "+fixed(f.scores?.[0])}</figcaption></figure>
        <figure><img src={h&&hit>0?img(h.id):url(f.layer)} alt={tr("Output","输出")}/><figcaption>
          {quality?(f.quality?.clear_pct!=null?tr("Clouds and shadows","云与云影")+" · OmniCloudMask v4":tr("Clipped pixels","纯黑白像元")):h?"#"+(hit+1)+" · "+h.id+" · "+h.label+" · "+fixed(h.score):
            screen?f.other+" · "+tr("Paired","配对片")+" · "+fixed(f.scores?.[1]):
            (water&&f.status==="scored"?"IoU "+fixed(f.iou)+" · ":"")+count(f.pixels||0)+" px"}
        </figcaption></figure>
      </div>
      {h&&<div className="ep-strip sb-hits">{f.hits?.map((item,i)=>
        <button key={item.id} aria-pressed={hit===i} onClick={()=>rank(i)}>
          <img src={img(item.id)} alt={item.id}/><span>#{i+1} · {fixed(item.score)}</span><strong>{item.label||item.id}</strong></button>)}</div>}
      <p className="tc-note">{quality?(f.quality?.clear_pct!=null?tr("Clouds and shadows are estimated over valid optical pixels. Clear coverage uses the full chip. Labels were not used for ranking.","云量和云影按有效光学区估算，可见地表按整幅计算。排序未使用参考标注。"):tr("Orange marks pure black or white pixels. No cloud estimate.","橙色标记纯黑或纯白像元。未估算云量。")):search?tr("Cosine similarity. Time series exclude the same site, other sets exclude the query.","按余弦相似度排序，时序库排除同址影像，其余库排除查询图自身。"):
        screen?tr("Held out by scene. Yellow boxes are human annotations. The score is a difference of similarities.","按源场景留一，分数为正负原型的相似度差。黄框均为人工标注。"):
        water?tr("Blue · predicted water. Orange · false positives. Yellow · missed water. Gray · invalid. Unlabeled pixels do not count.","蓝色为预测水体，橙色为误报，黄色为漏检，灰色为无效区。无标签像元不计分。"):
        tr("Teal · prediction. Yellow · reference boxes.","青绿色为预测区域，黄色为人工标注框。")}
        {f.instances!=null&&" "+tr("Instances","候选实例")+" "+f.instances}
        {water&&f.status!=="scored"&&" · "+(f.status==="empty_union"?tr("Both masks empty · IoU undefined","预测和真值均无水体，单图 IoU 未定义"):tr("No valid reference","该组没有可用标注"))}
        {water&&e.args.prompt&&" · "+e.args.prompt}</p>
      {peers.length>1&&<div className="sb-compare">
        <p>{tr("Same chip","同片对照")} · {f.id}　{tr("Blue · water, orange · false positives, yellow · missed water","蓝色为预测水体，橙色为误报，黄色为漏检")}</p>
        {peers.map(({r,frame})=><a key={r.id} href={"/tasks?run="+r.id+"&sample="+frame.id}>
          <img src={"/tasks/earth-files/"+r.id+"/"+frame.layer} alt={r.model}/><span>{r.model?.split(" · ")[0]}</span>
          <strong>IoU {fixed(frame.iou)}</strong></a>)}
      </div>}
      {frames.length>1&&<div className="ep-strip sb-frames">{frames.map((item,i)=>
        <button key={item.id} aria-pressed={selected===i} onClick={()=>{choose(i);rank(0);}}>
          <img src={url(search||screen?item.source:item.layer)} alt={item.id}/>
          <span>{item.name||item.id}</span><strong>{summary(item)}</strong>
          {water&&item.quality?.clear_pct!=null&&<span>{tr("Cloud ","云 ")}{pct(item.quality.cloud_pct)}</span>}</button>)}</div>}
      <div className="ep-files">{["summary.json","data.npz","finding.md"].map((name,i)=>
        <a href={url(name)} key={name} download>{[tr("Evidence","参数与结果"),"NPZ",tr("Draft","结论草稿")][i]} ↓</a>)}</div>
    </>}
  </section>;
}
